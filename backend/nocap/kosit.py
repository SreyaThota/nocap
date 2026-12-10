"""KoSIT validator: run it in Docker and turn its XML report into structured findings.

KoSIT is the only judge of validity. This module never decides validity itself: `assessment`
is copied from the report, and `outcome` / `invalid_reason` are derived from it with the rules
written down in contracts (tests/test_contract_examples.py on be/P0-10).

Two ways to ask the same pinned validator:
- run_kosit: one upload, one container (`docker run`). The CLI and the tests use it; it needs
  Docker on the machine that runs it.
- run_kosit_http: the API worker's way. The same image runs as a long-lived service, the KoSIT
  runner (validator/runner), and the worker posts each file to it over HTTP. The runner starts the
  same KoSIT command line for every file, so the worker needs no Docker access and the reports stay
  the same. Not KoSIT's own server mode: docs/DECISIONS.md, 2026-12-09.
run_kosit_many exists for tests and batch checks only: same docker command, many files in one container.
"""

from __future__ import annotations

import base64
import json
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

IMAGE = "nocap-validator:1.6.3-xr3.0.2-2026-08-31"
CONFIGURATION = "XRechnung 3.0.2 (validator-configuration-xrechnung 2026-08-31)"
NS = {"rep": "http://www.xoev.de/de/validator/varl/1", "s": "http://www.xoev.de/de/validator/framework/1/scenarios"}

# PROBLEM.md fact that says a format error means "not an e-invoice".
FORMAT_ERROR_SOURCE = "L-12"

Severity = Literal["error", "warning", "information"]
Step = Literal["xml", "schema", "business_rules"]
Category = Literal["format", "vat_relevant", "other_business_rule", "unclassified"]
Assessment = Literal["accept", "reject"]
Outcome = Literal["valid", "valid_with_notes", "invalid"]
InvalidReason = Literal[
    "format_error",
    "vat_relevant_rule_error",
    "other_rule_error_only",
    "unclassified_rule_error",
    "unknown_document_type",
]

_BUSINESS_TERM = re.compile(r"\b(B[TG]-\d+)\b")


class KositError(Exception):
    """The validator could not run or produced no usable report. Never means "invalid"."""


_RULE_CATEGORIES: tuple[Category, ...] = ("vat_relevant", "other_business_rule", "unclassified")


def _load_rule_map() -> dict[str, tuple[Category, str | None]]:
    """Rule id → (category, PROBLEM.md fact id), from the KoSIT/FeRD mapping table (L-19).

    The method and every check on the data are in tests/test_rule_map.py. A rule that is not
    listed stays "unclassified": NoCap never guesses that an error is harmless.
    """
    rules = json.loads(Path(__file__).with_name("rule_map.json").read_text(encoding="utf-8"))["rules"]
    mapping: dict[str, tuple[Category, str | None]] = {}
    for rule_id, entry in rules.items():
        category = next((c for c in _RULE_CATEGORIES if c == entry["category"]), None)
        if category is None:
            raise KositError(f"rule_map.json: unknown category {entry['category']!r} for {rule_id}")
        mapping[rule_id] = (category, entry["category_source"])
    return mapping


_RULE_MAP = _load_rule_map()


def _load_tolerated_rules() -> dict[str, frozenset[str]]:
    """Scenario name -> the error rules KoSIT's own scenario lowers (customLevel in scenarios.xml).

    Generated from the pinned configuration by validator/tolerated_rules.py; tests/test_tolerated_rules.py
    checks it against the image. KoSIT's report keeps level="error" on such a rule, so this is the only
    place that says which error a scenario tolerates.
    """
    data = json.loads(Path(__file__).with_name("tolerated_rules.json").read_text(encoding="utf-8"))
    return {name: frozenset(rules) for name, rules in data["scenarios"].items()}


_TOLERATED_RULES = _load_tolerated_rules()


def _tolerated(severity: Severity, rule_id: str, scenario: str | None, assessment: Assessment) -> bool:
    """An error KoSIT tolerates: its scenario lowers the rule, so it never causes a rejection.

    Per rule, so a rejected CVD invoice still shows BR-CL-13 as tolerated. A scenario that is not in
    the pinned configuration (or none) falls back to the report as a whole: every error in an
    accepted report ("Fehler derzeit toleriert"). Never changes the verdict: assessment is KoSIT's.
    """
    if severity != "error":
        return False
    lowered = _TOLERATED_RULES.get(scenario) if scenario is not None else None
    if lowered is None:
        return assessment == "accept"
    return rule_id in lowered


@dataclass(frozen=True)
class Location:
    xpath: str | None
    line: int | None


@dataclass(frozen=True)
class Finding:
    id: str
    step: Step
    rule_id: str
    severity: Severity
    tolerated: bool
    category: Category | None
    category_source: str | None
    business_terms: list[str]
    location: Location
    kosit_message: str


@dataclass(frozen=True)
class KositReport:
    engine: str
    configuration: str
    scenario: str | None
    assessment: Assessment
    findings: list[Finding] = field(default_factory=list)

    @property
    def counts(self) -> dict[str, int]:
        counts = {"error": 0, "warning": 0, "information": 0}
        for f in self.findings:
            counts[f.severity] += 1
        return counts

    @property
    def outcome(self) -> Outcome:
        """Red only if KoSIT rejects. Yellow if KoSIT accepts with any error or warning.

        This is the whole colour: NoCap's sanity hints never change it (contract Proposal 4 b).
        """
        if self.assessment == "reject":
            return "invalid"
        if any(f.severity in ("error", "warning") for f in self.findings):
            return "valid_with_notes"
        return "valid"

    @property
    def invalid_reason(self) -> InvalidReason | None:
        """Worst category wins; an unmapped rule is never silently treated as harmless."""
        if self.assessment == "accept":
            return None
        categories = {f.category for f in self.findings if f.severity == "error" and not f.tolerated}
        if "format" in categories:
            return "format_error"
        # Well-formed XML, but KoSIT has no XRechnung scenario for it (e.g. some other XML or a
        # ZUGFeRD profile outside XRechnung). Not called a format error: that would be a legal claim.
        if self.scenario is None:
            return "unknown_document_type"
        if "vat_relevant" in categories:
            return "vat_relevant_rule_error"
        if "unclassified" in categories:
            return "unclassified_rule_error"
        return "other_rule_error_only"


def _step(step_id: str) -> Step:
    if step_id == "val-xml":
        return "xml"
    if step_id == "val-xsd":
        return "schema"
    if step_id.startswith("val-sch"):
        return "business_rules"
    raise KositError(f"unknown KoSIT validation step {step_id!r}")


def _severity(level: str | None) -> Severity:
    if level in ("error", "fatal"):
        return "error"
    if level == "warning":
        return "warning"
    if level == "information":
        return "information"
    raise KositError(f"unknown KoSIT message level {level!r}")


def _category(step: Step, severity: Severity, rule_id: str) -> tuple[Category | None, str | None]:
    if severity != "error":
        return None, None
    if step in ("xml", "schema"):
        return "format", FORMAT_ERROR_SOURCE
    return _RULE_MAP.get(rule_id, ("unclassified", None))


def _business_terms(message: str) -> list[str]:
    return list(dict.fromkeys(_BUSINESS_TERM.findall(message)))


def parse_report(data: bytes) -> KositReport:
    """Parse a KoSIT VARL report (rep:report). Raises KositError if it is not one."""
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise KositError(f"report is not well-formed XML: {exc}") from exc
    if root.tag != f"{{{NS['rep']}}}report":
        raise KositError(f"not a KoSIT report: root element {root.tag!r}")

    if root.find("rep:assessment/rep:accept", NS) is not None:
        assessment: Assessment = "accept"
    elif root.find("rep:assessment/rep:reject", NS) is not None:
        assessment = "reject"
    else:
        raise KositError("report has no assessment")

    matched = root.find("rep:scenarioMatched", NS)
    scenario = matched.findtext("s:scenario/s:name", namespaces=NS) if matched is not None else None
    steps = matched if matched is not None else root.find("rep:noScenarioMatched", NS)

    findings: list[Finding] = []
    for step_result in steps.iterfind("rep:validationStepResult", NS) if steps is not None else []:
        step = _step(step_result.get("id", ""))
        for message in step_result.iterfind("rep:message", NS):
            severity = _severity(message.get("level"))
            text = (message.text or "").strip()
            rule_id = message.get("code") or ""
            category, source = _category(step, severity, rule_id)
            line = message.get("lineNumber")
            findings.append(
                Finding(
                    id=f"f{len(findings) + 1}",
                    step=step,
                    rule_id=rule_id,
                    severity=severity,
                    tolerated=_tolerated(severity, rule_id, scenario, assessment),
                    category=category,
                    category_source=source,
                    business_terms=_business_terms(text),
                    location=Location(xpath=message.get("xpathLocation"), line=int(line) if line else None),
                    kosit_message=text,
                )
            )

    return KositReport(
        engine=root.findtext("rep:engine/rep:name", namespaces=NS) or "",
        configuration=CONFIGURATION,
        scenario=scenario,
        assessment=assessment,
        findings=findings,
    )


@dataclass(frozen=True)
class KositRun:
    report: KositReport
    report_xml: bytes
    report_html: bytes


def _docker_run(
    in_dir: Path, out_dir: Path, names: list[str], *, image: str, timeout: float
) -> subprocess.CompletedProcess[str]:
    """The one docker command for KoSIT (no network, read-only, non-root, pinned image).

    run_kosit and run_kosit_many both call this, so their flags and mounts can't drift apart.
    `names` are our own fixed file names inside in_dir, never a user's file name.
    """
    # The container runs as its own non-root user (uid 10001), not as us. On Linux it can only
    # use the mounts if they are open to "other". That is safe because the temp folder around
    # them stays 0700: other users on the host can't reach anything inside it, only the container
    # (which gets in/ and out/ mounted directly) can. Docker Desktop on Windows ignores these bits.
    in_dir.chmod(0o755)
    for name in names:
        (in_dir / name).chmod(0o644)
    out_dir.chmod(0o777)
    try:
        return subprocess.run(
            [
                "docker",
                "run",
                "--rm",
                "--network",
                "none",
                "--read-only",
                "--tmpfs",
                "/tmp",
                "--tmpfs",
                "/jansi:exec,size=4m",
                "-v",
                f"{in_dir}:/in:ro",
                "-v",
                f"{out_dir}:/out",
                image,
                *(f"/in/{name}" for name in names),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise KositError(f"validator timed out after {timeout:.0f} s") from exc


def _read_run(out_dir: Path, name: str, proc: subprocess.CompletedProcess[str]) -> KositRun:
    """KoSIT's reports for one input file (`name` without .xml). KositError if there is no usable one."""
    report_xml = out_dir / f"{name}-report.xml"
    if not report_xml.exists():
        raise KositError(f"validator wrote no report (exit {proc.returncode}): {proc.stderr[-500:]}")
    data = report_xml.read_bytes()
    html_path = out_dir / f"{name}-report.html"
    html = html_path.read_bytes() if html_path.exists() else b""
    return KositRun(report=parse_report(data), report_xml=data, report_html=html)


def _dirs(tmp: str) -> tuple[Path, Path]:
    in_dir, out_dir = Path(tmp, "in"), Path(tmp, "out")
    in_dir.mkdir()
    out_dir.mkdir()
    return in_dir, out_dir


def run_kosit(path: Path, *, image: str = IMAGE, timeout: float = 180) -> KositRun:
    """Validate one XML file with the pinned validator image (no network, read-only, non-root).

    This is the app's path: one upload = one file = one container. The file is copied into a
    fresh folder under a fixed name, so the uploaded file name never reaches the docker command
    line. Raises KositError if Docker or the validator fails; a rejected invoice is a normal
    result, not an exception.
    """
    if shutil.which("docker") is None:
        raise KositError("docker is not installed")
    with tempfile.TemporaryDirectory(prefix="nocap-kosit-") as tmp:
        in_dir, out_dir = _dirs(tmp)
        shutil.copyfile(path, in_dir / "invoice.xml")
        proc = _docker_run(in_dir, out_dir, ["invoice.xml"], image=image, timeout=timeout)
        return _read_run(out_dir, "invoice", proc)


def run_kosit_http(xml: bytes, *, url: str, timeout: float = 180) -> KositRun:
    """Validate one XML document with the KoSIT runner at `url` (validator/runner): the API worker's way.

    The runner runs the same command as run_kosit, in the same image, on the same paths, in a fresh
    Java process per file. So the report is the same apart from its timestamp
    (tests/test_kosit_runner.py). It answers 200 with both reports in JSON; a rejected invoice is a
    normal result. Anything else (no answer, another status, not a runner answer, not a report)
    raises KositError, because then there is no verdict. The document goes only to `url`: proxy
    settings from the environment are ignored.
    """
    if not url.startswith(("http://", "https://")):
        raise KositError("validator URL must start with http:// or https://")
    request = urllib.request.Request(
        url.rstrip("/") + "/validate", data=xml, method="POST", headers={"Content-Type": "application/xml"}
    )
    try:
        with _NO_PROXY.open(request, timeout=timeout) as response:
            body = response.read()
    except urllib.error.HTTPError as exc:
        exc.close()
        raise KositError(f"validator answered HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise KositError(f"validator not reachable: {type(exc).__name__}") from exc
    try:
        answer = json.loads(body)
        report_xml = base64.b64decode(answer["report_xml"], validate=True)
        report_html = base64.b64decode(answer["report_html"], validate=True)
    except (ValueError, KeyError, TypeError) as exc:
        raise KositError("validator answer is not a KoSIT runner answer") from exc
    return KositRun(report=parse_report(report_xml), report_xml=report_xml, report_html=report_html)


def runner_healthy(url: str, *, timeout: float = 5) -> bool:
    """True when the KoSIT runner at `url` answers GET /health with status UP."""
    try:
        with _NO_PROXY.open(url.rstrip("/") + "/health", timeout=timeout) as response:
            answer = json.loads(response.read())
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return False
    return isinstance(answer, dict) and answer.get("status") == "UP"


_NO_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def run_kosit_many(
    paths: Iterable[Path], *, image: str = IMAGE, timeout: float = 600
) -> dict[Path, KositRun | KositError]:
    """Validate many files in ONE container. For tests and batch checks only; the app uses run_kosit.

    Why: a container start (JVM + loading the XRechnung configuration) takes a few seconds, the
    check itself milliseconds, so 26 files in one run instead of 26 runs saves minutes in CI.
    Same docker command as run_kosit (_docker_run). KoSIT's exit code here is the number of
    rejected files, so it says nothing about success: each file is judged by its own report. A
    file that can't be copied or gets no usable report is a KositError for that file only, the
    others keep their results. Docker missing or the whole run timing out raises KositError.
    """
    if shutil.which("docker") is None:
        raise KositError("docker is not installed")
    unique = list(dict.fromkeys(paths))
    results: dict[Path, KositRun | KositError] = {}
    with tempfile.TemporaryDirectory(prefix="nocap-kosit-") as tmp:
        in_dir, out_dir = _dirs(tmp)
        names: dict[Path, str] = {}
        for i, path in enumerate(unique):
            try:
                shutil.copyfile(path, in_dir / f"invoice-{i}.xml")
            except OSError as exc:
                results[path] = KositError(f"could not read {path.name}: {exc.strerror or exc}")
                continue
            names[path] = f"invoice-{i}"
        if names:
            proc = _docker_run(in_dir, out_dir, [f"{n}.xml" for n in names.values()], image=image, timeout=timeout)
            for path, name in names.items():
                try:
                    results[path] = _read_run(out_dir, name, proc)
                except KositError as exc:
                    results[path] = exc
    return {path: results[path] for path in unique}

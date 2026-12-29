"""One uploaded file → the check result of the contract (contracts/openapi.yaml, schema CheckResult).

The steps, in order: detect the format → ask KoSIT, unless the file was already decided before it
(pre-KoSIT reasons, Proposal 3; a ZUGFeRD profile KoSIT's rule set does not cover, Proposal 7) → read
the invoice summary from the XML → headline from the verdict (nocap.headline, Proposal 6; a fixed
template, no model) → explain each error → sanity hints → JSON.

KoSIT decides validity; this module only copies its verdict. Explanations come from an Explainer.
With the API off (ApiOff, the default) an error's explanation is `unavailable` and the UI shows
KoSIT's own message, unless Sreya has checked a written explanation for exactly that rule input
(nocap.written, `source: reference`); everything else in the result is the same. With the API on,
the model answers first and the written explanation is only the fallback. An explainer that fails
also gives `unavailable`: an explanation is help on top of the result, so it can never cost the
user the result.

Sanity hints (nocap.hints, Proposal 4) sit next to the findings and never change the colour. They
depend on the day of the check, so the caller passes that day; a file decided before KoSIT gets none
(it is not an e-invoice or could not be checked, so its due date is not the point).

Not here yet: storing the upload and report and the history behind `possible_duplicate` (Phase 4),
and the retention period behind `delete_after` (Sreya's decision).

From a terminal (from backend/, Docker running): `python -m nocap.result FILE [--day YYYY-MM-DD]`
prints the result body as JSON: everything above, without the id, timestamps and links that only
exist once the API stores a check (Phase 4). The API is off unless ANTHROPIC_API_KEY is set. Exit
0 for every completed check, red ones too (a rejected invoice is a result, not an error); 2 for a
usage error; 1 if the validator itself failed, because then there is no result to print.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sys
import tempfile
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol, TextIO

from nocap import headline
from nocap.cii import parse_cii
from nocap.cli import Parser, missing_file, parse, refuse
from nocap.cli import day as cli_day
from nocap.explanation import Explanation
from nocap.formats import Detected, PreKositReason, detect
from nocap.hints import PreviousCheck, sanity_hints
from nocap.kosit import Finding, KositError, KositRun, run_kosit
from nocap.model import Invoice
from nocap.summary import invoice_summary, specification
from nocap.ubl import parse_ubl
from nocap.written import ModelThenReference, Written

if TYPE_CHECKING:  # the worker's database sessions; nothing here loads SQLAlchemy at import
    from sqlalchemy.orm import Session, sessionmaker

logger = logging.getLogger("nocap.result")


class Explainer(Protocol):
    def explain(self, finding: Finding) -> Explanation: ...


class ApiOff:
    """No API key: nothing leaves NoCap. An error gets its checked written explanation if `written`
    has one (nocap.written), otherwise `unavailable` and the UI shows KoSIT's own message."""

    def __init__(self, written: Explainer | None = None) -> None:
        self.written = written

    def explain(self, finding: Finding) -> Explanation:
        return self.written.explain(finding) if self.written else Explanation.unavailable()


def explainer_from_env(
    env: Mapping[str, str] = os.environ, *, sessions: sessionmaker[Session] | None = None
) -> ApiOff | ModelThenReference:
    """ANTHROPIC_API_KEY set → Claude (model from NOCAP_MODEL); not set → ApiOff. Nothing else turns it on.

    Both fall back to the checked written explanations (nocap.written: references for business
    rules, templates for schema/XML errors; references.json `checked`).

    The SDK is imported only here, after the key check, so a NoCap without a key never loads it.
    Claude comes with the explanation cache (file from NOCAP_EXPLANATION_CACHE, nocap.cache), logs
    one cost line per request (nocap.costs), and always has both limits of nocap.spend: the monthly
    cap (NOCAP_CLAUDE_CAP_EUR × NOCAP_USD_PER_EUR; SpendSettingsError if they are missing or wrong)
    and the 24-hour pause after a failed rule. With `sessions` (the worker) both live in the
    database and hold for every worker; without, they hold for this process only.
    """
    written = Written.from_file()
    key = env.get("ANTHROPIC_API_KEY", "").strip()
    if not key:
        return ApiOff(written)
    from nocap.cache import ExplanationCache
    from nocap.claude import DEFAULT_MODEL, ClaudeExplainer
    from nocap.costs import log_call
    from nocap.spend import Budget, DbBudget, DbPauses, MemoryBudget, MemoryPauses, Pauses, cap_usd_from_env

    cap = cap_usd_from_env(env)
    budget: Budget = MemoryBudget(cap) if sessions is None else DbBudget(sessions, cap)
    pauses: Pauses = MemoryPauses() if sessions is None else DbPauses(sessions)
    model = env.get("NOCAP_MODEL", "").strip() or DEFAULT_MODEL
    claude = ClaudeExplainer.from_key(
        key, model=model, cache=ExplanationCache.from_env(env), on_call=log_call, budget=budget, pauses=pauses
    )
    return ModelThenReference(claude, written)


Validate = Callable[[bytes], KositRun]


def validate_with_kosit(xml: bytes) -> KositRun:
    """The real validator: the pinned KoSIT image in Docker (nocap.kosit.run_kosit)."""
    with tempfile.TemporaryDirectory(prefix="nocap-upload-") as tmp:
        path = Path(tmp, "invoice.xml")
        path.write_bytes(xml)
        return run_kosit(path)


@dataclass(frozen=True)
class Checked:
    """Everything a check produced: the result body, and KoSIT's report files if it was asked."""

    body: dict[str, Any]  # file, format, invoice, validation, summary, findings, hints
    kosit: KositRun | None
    invoice: Invoice | None = None  # as parsed, when KoSIT was asked: for the duplicate hint of later checks


def check_file(
    name: str,
    data: bytes,
    *,
    checked_on: date,
    previous: Iterable[PreviousCheck] = (),
    validate: Validate = validate_with_kosit,
    explainer: Explainer | None = None,
) -> Checked:
    """Check one upload. Raises KositError if the validator itself fails (the check then failed).

    `checked_on` is the day of the check in Berlin; `previous` are the user's earlier checks.
    """
    explainer = explainer or ApiOff()
    detected = detect(data)
    reason = detected.pre_kosit_reason
    if reason is not None or not detected.profile_covered:
        return Checked(body=_not_checked(name, data, detected, reason), kosit=None)
    if detected.xml is None:  # only unsafe XML has none, and that never reaches this point
        raise ValueError("no XML to validate")

    run = validate(detected.xml)
    report = run.report
    invoice = _parse(detected)
    hints = sanity_hints(invoice, checked_on=checked_on, previous=previous) if invoice is not None else ()
    body = {
        "file": _file(name, data, detected),
        "format": _format(detected),
        "invoice": invoice_summary(invoice) if invoice is not None else None,
        "validation": {
            "engine": report.engine,
            "configuration": report.configuration,
            "scenario": report.scenario,
            "assessment": report.assessment,
            "outcome": report.outcome,
            "invalid_reason": report.invalid_reason,
            "counts": report.counts,
        },
        "summary": headline.summary(report.outcome, report.invalid_reason, report.counts),
        "findings": [{**asdict(f), "explanation": _explain(explainer, f)} for f in report.findings],
        "hints": [h.model_dump(mode="json") for h in hints],
    }
    return Checked(body=body, kosit=run, invoice=invoice)


def result_document(
    check_id: str, created_at: datetime, completed_at: datetime, delete_after: datetime, checked: Checked
) -> dict[str, Any]:
    """The full CheckResult as GET /v1/checks/{id}/result returns it."""
    base = f"/v1/checks/{check_id}"
    asked = checked.kosit is not None
    return {
        "id": check_id,
        "status": "done",
        "created_at": timestamp(created_at),
        "completed_at": timestamp(completed_at),
        "delete_after": timestamp(delete_after),
        **checked.body,
        "links": {
            "self": base,
            "result": f"{base}/result",
            "report_xml": f"{base}/report?format=xml" if asked else None,
            "report_html": f"{base}/report?format=html" if asked else None,
            "export_csv": f"{base}/export?format=csv",
            "export_pdf": f"{base}/export?format=pdf",
        },
    }


def _not_checked(name: str, data: bytes, detected: Detected, reason: PreKositReason | None) -> dict[str, Any]:
    """A file decided before KoSIT: no verdict from KoSIT, so `assessment` is null, never "reject".

    With a reason the outcome is invalid (red). Without one the profile is BASIC or EXTENDED, which the
    rule set does not cover: outcome not_covered, neither red nor green, and no invalid_reason.
    """
    outcome: headline.ResultOutcome = "invalid" if reason is not None else "not_covered"
    return {
        "file": _file(name, data, detected),
        "format": _format(detected),
        # A ZUGFeRD file with a profile we don't send has readable XML, and its summary tells the user
        # which invoice this is (and, for MINIMUM/BASIC-WL, which sender to ask for a real e-invoice).
        # The other reasons have no XML to read.
        "invoice": _summary(detected) if reason in ("profile_not_allowed", None) else None,
        "validation": {
            "engine": None,
            "configuration": None,
            "scenario": None,
            "assessment": None,
            "outcome": outcome,
            "invalid_reason": reason,
            "counts": {"error": 0, "warning": 0, "information": 0},
        },
        "summary": headline.summary(outcome, reason, {}),
        "findings": [],
        "hints": [],
    }


def _explain(explainer: Explainer, finding: Finding) -> dict[str, Any] | None:
    if finding.severity != "error":
        return None  # the contract explains errors only
    try:
        explanation = explainer.explain(finding)
    except Exception as exc:  # noqa: BLE001 - whatever went wrong, the user still gets KoSIT's message
        # Logged, not swallowed: class name only, never the message (it may hold request data).
        line = {"event": "explainer_failed", "rule_id": finding.rule_id, "error": type(exc).__name__}
        logger.warning(json.dumps(line, sort_keys=True))
        explanation = Explanation.unavailable()
    return explanation.model_dump(mode="json")


def _file(name: str, data: bytes, detected: Detected) -> dict[str, Any]:
    return {
        "name": name,
        "size_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "media_type": "application/pdf" if detected.container == "pdf" else "application/xml",
    }


def _format(detected: Detected) -> dict[str, Any]:
    return {
        "syntax": detected.syntax,
        "container": detected.container,
        "specification": specification(detected.customization_id),
        "profile": detected.profile,
        "customization_id": detected.customization_id,
    }


def _parse(detected: Detected) -> Invoice | None:
    if detected.xml is None or detected.syntax is None:
        return None
    parse = parse_ubl if detected.syntax == "ubl" else parse_cii
    return parse(detected.xml)


def _summary(detected: Detected) -> dict[str, str | int | None] | None:
    invoice = _parse(detected)
    return invoice_summary(invoice) if invoice is not None else None


def timestamp(moment: datetime) -> str:
    if moment.tzinfo is None:
        raise ValueError("timestamps must carry a time zone")
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def berlin_today(now: datetime | None = None) -> date:
    """The day of the check in Berlin, without a time zone database (Windows Python has none unless
    the tzdata package is installed, and the backend does not depend on it).

    Berlin is UTC+1, and UTC+2 in summer time, which in the EU runs from 01:00 UTC on the last Sunday
    of March to 01:00 UTC on the last Sunday of October (Directive 2000/84/EC). If that rule ever
    changes, the test that compares this with the system's time zone database (CI, Linux) fails.
    """
    moment = (now or datetime.now(UTC)).astimezone(UTC)
    summer = _last_sunday_0100_utc(moment.year, 3) <= moment < _last_sunday_0100_utc(moment.year, 10)
    return (moment + timedelta(hours=2 if summer else 1)).date()


def _last_sunday_0100_utc(year: int, month: int) -> datetime:
    last = datetime(year, month + 1, 1, 1, tzinfo=UTC) - timedelta(days=1)
    return last - timedelta(days=(last.weekday() - 6) % 7)


# The one line on stderr when no key is set; stdout stays pure JSON.
API_OFF = (
    "API off (no ANTHROPIC_API_KEY): an error gets a hand-checked written explanation where one exists,"
    " otherwise KoSIT's own message"
)


def main(
    argv: list[str],
    env: Mapping[str, str] = os.environ,
    *,
    validate: Validate = validate_with_kosit,
    out: TextIO | None = None,
    err: TextIO | None = None,
) -> int:
    out, err = out or sys.stdout, err or sys.stderr
    parser = Parser(
        "python -m nocap.result",
        "Check one e-invoice with KoSIT (Docker must be running) and print the result JSON. Exit 0 for"
        " every completed check, red ones too; 1 if the validator failed; 2 for a usage error.",
    )
    parser.add_argument("file", type=Path, help="XRechnung (XML) or ZUGFeRD (PDF)")
    parser.add_argument("--day", type=cli_day, help="day of the check, YYYY-MM-DD (default: today in Berlin)")
    args = parse(parser, argv)
    if isinstance(args, int):  # argparse has already printed why
        return args
    if problem := missing_file([args.file]):
        return refuse(parser.prog, problem, err)
    day = args.day or berlin_today()
    from nocap.spend import SpendSettingsError

    try:
        explainer = explainer_from_env(env)
    except SpendSettingsError as exc:
        return refuse(parser.prog, str(exc), err)
    if isinstance(explainer, ApiOff):
        print(API_OFF, file=err)
    try:
        checked = check_file(
            args.file.name, args.file.read_bytes(), checked_on=day, validate=validate, explainer=explainer
        )
    except KositError as exc:
        print(f"the validator failed, no result: {exc}", file=err)
        return 1
    out.write(json.dumps(checked.body, ensure_ascii=False, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    # UTF-8 whatever the console's code page is: names and addresses in invoices are German.
    # typeshed types sys.stdout as TextIO, which has no reconfigure(); at run time it is a TextIOWrapper.
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.exit(main(sys.argv[1:]))

"""CI scans the validator image with a pinned and verified Trivy and fails only on what we can fix.

Reads the `image-scan` job in .github/workflows/ci.yml: it builds the image from validator/Dockerfile,
installs a pinned Trivy release only after its SHA-256 matches and scans exactly the image it built.
The first scan prints every finding and never fails; the second (the gate) fails on a CRITICAL or
HIGH finding that has a fixed version. An id ignored in validator/.trivyignore needs a written reason
and an expiry date. It runs on pull requests, by hand and on the weekly schedule, not on push. Also
runs validator/trivy_counts.py on a small synthetic report. The scan itself needs Docker, the binary
and the network, so it runs in CI, not here.

Needs PyYAML (backend/requirements-dev.lock); skipped (not passed) without it. CI fails on any skip
(tests/ci.py).
"""

import importlib.util
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

try:
    import yaml
except ImportError as exc:  # pragma: no cover - only without the dev lock
    raise unittest.SkipTest(f"needs the locked dependencies (make venv): {exc}") from exc

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"
COUNTS = ROOT / "validator" / "trivy_counts.py"
IGNORE_FILE = ROOT / "validator" / ".trivyignore"
REPORT_STEP = "Trivy (known vulnerabilities in all service images, report only)"
GATE_STEP = "Trivy gate (fails on CRITICAL or HIGH with a fixed version)"
IGNORED_ID = re.compile(r"CVE-\d{4}-\d{4,}|GHSA(-[23456789cfghjmpqrvwx]{4}){3}")
EXPIRY = re.compile(r"exp:\d{4}-\d{2}-\d{2}")  # Trivy's own syntax: `CVE-2019-14697 exp:2023-01-01`

_spec = importlib.util.spec_from_file_location("trivy_counts", COUNTS)
assert _spec and _spec.loader
trivy_counts = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(trivy_counts)


def workflow() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    return data


def scan_job() -> dict[str, Any]:
    job: dict[str, Any] = workflow()["jobs"]["image-scan"]
    return job


def script() -> str:
    return "\n".join(step.get("run", "") for step in scan_job()["steps"])


def step_script(name: str) -> str:
    [run] = [step["run"] for step in scan_job()["steps"] if step.get("name") == name]
    text: str = run
    return text


def ignore_problems(text: str) -> list[str]:
    """Ids in a .trivyignore without `# <id>: reason` on the line right above, or without `exp:<date>`."""
    problems = []
    lines = [line.strip() for line in text.splitlines()]
    for number, line in enumerate(lines):
        if not line or line.startswith("#"):
            continue
        first, *rest = line.split()
        if not IGNORED_ID.fullmatch(first):
            problems.append(f"line {number + 1}: not a CVE or GHSA id: {line}")
            continue
        if not (len(rest) == 1 and EXPIRY.fullmatch(rest[0])):
            problems.append(f"line {number + 1}: {first} has no expiry date (exp:YYYY-MM-DD)")
        above = lines[number - 1] if number else ""
        if not (above.startswith(f"# {first}:") and above.removeprefix(f"# {first}:").strip()):
            problems.append(f"line {number + 1}: {first} has no `# {first}: reason` line right above it")
    return problems


def vulnerability(severity: str, fixed: str = "") -> dict[str, str]:
    return {"VulnerabilityID": "CVE-2026-0001", "Severity": severity, "FixedVersion": fixed}


class ImageScanJobTest(unittest.TestCase):
    def test_runs_on_pull_requests_by_hand_and_weekly_not_on_push(self) -> None:
        self.assertEqual(
            scan_job()["if"],
            "github.event_name == 'pull_request' || github.event_name == 'workflow_dispatch'"
            " || github.event_name == 'schedule'",
        )

    def test_trivy_is_pinned_by_version_and_checksum(self) -> None:
        env = scan_job()["env"]
        self.assertRegex(str(env["TRIVY_VERSION"]), r"^\d+\.\d+\.\d+$")
        self.assertRegex(env["TRIVY_SHA256"], r"^[0-9a-f]{64}$")

    def test_the_checksum_is_verified_before_trivy_runs(self) -> None:
        text = script()
        verify = text.index('echo "$TRIVY_SHA256  $RUNNER_TEMP/$tarball" | sha256sum -c -')
        self.assertLess(verify, text.index("tar -xzf"))
        self.assertLess(verify, text.index('"$RUNNER_TEMP/trivy" image'))
        self.assertIn("aquasecurity/trivy/releases/download/v${TRIVY_VERSION}/", text)

    def test_scans_the_image_it_built_from_the_dockerfile(self) -> None:
        names = [step.get("name", "") for step in scan_job()["steps"]]
        self.assertLess(names.index("Build KoSIT validator image"), names.index("Install Trivy (checksum verified)"))
        self.assertIn("make validator-image", script())
        self.assertLess(names.index("Build backend and web images"), names.index("Install Trivy (checksum verified)"))
        build = step_script("Build backend and web images")
        self.assertIn("docker build --file backend/Dockerfile --tag nocap-backend:image-scan .", build)
        self.assertIn("docker build --file frontend/Dockerfile --tag nocap-web:image-scan frontend", build)
        compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
        validator_image = compose["services"]["kosit"]["image"]
        self.assertIn(f'docker save -o "$RUNNER_TEMP/nocap-validator.tar" {validator_image}', script())
        for image in ("nocap-validator", "nocap-backend", "nocap-web"):
            self.assertIn(f'"$RUNNER_TEMP/{image}.tar"', step_script(REPORT_STEP))
            self.assertIn(f'"$RUNNER_TEMP/{image}.tar"', step_script(GATE_STEP))

    def test_the_report_lists_every_finding_and_never_fails(self) -> None:
        text = step_script(REPORT_STEP)
        self.assertIn("--exit-code 0", text)
        self.assertNotRegex(text, r"--severity|--ignore-unfixed|--ignorefile")  # the table hides nothing
        self.assertIn(
            'trivy_counts.py "$RUNNER_TEMP/nocap-validator-trivy.json" "$RUNNER_TEMP/trivy-version.json"'
            ' | tee -a "$GITHUB_STEP_SUMMARY"',
            text,
        )
        self.assertIn("convert --format table", text)

    def test_the_counts_name_the_database_the_scan_used(self) -> None:
        # `trivy version` reads the DB from the cache folder: it must be the scan's, and run after the scan.
        text = step_script(REPORT_STEP)
        version = text.index(
            '"$RUNNER_TEMP/trivy" version --cache-dir "$RUNNER_TEMP/trivy-cache" --format json'
            ' > "$RUNNER_TEMP/trivy-version.json"'
        )
        self.assertLess(text.index('"$RUNNER_TEMP/trivy" image'), version)
        self.assertLess(version, text.index("trivy_counts.py"))

    def test_the_gate_fails_on_critical_or_high_with_a_fix(self) -> None:
        text = step_script(GATE_STEP)
        self.assertIn("--severity CRITICAL,HIGH", text)
        self.assertIn("--ignore-unfixed", text)  # a finding nobody can fix yet is listed, not a red CI
        self.assertIn("--exit-code 1", text)
        self.assertIn("--ignorefile validator/.trivyignore", text)
        self.assertTrue(IGNORE_FILE.is_file())

    def test_the_gate_judges_the_same_image_right_after_the_report(self) -> None:
        names = [step.get("name", "") for step in scan_job()["steps"]]
        self.assertEqual(names.index(GATE_STEP), names.index(REPORT_STEP) + 1)
        for text in (step_script(REPORT_STEP), step_script(GATE_STEP)):
            self.assertIn('--input "$RUNNER_TEMP/nocap-validator.tar"', text)
            self.assertIn('--cache-dir "$RUNNER_TEMP/trivy-cache"', text)

    def test_nothing_hides_a_failure(self) -> None:
        job = scan_job()
        self.assertNotIn("continue-on-error", job)
        for step in job["steps"]:
            self.assertNotIn("continue-on-error", step)
            self.assertNotRegex(step.get("run", ""), r"\|\|\s*true|;\s*exit 0")


class TrivyIgnoreFileTest(unittest.TestCase):
    def test_every_ignored_id_has_a_reason_and_an_expiry_date(self) -> None:
        self.assertEqual(ignore_problems(IGNORE_FILE.read_text(encoding="utf-8")), [])

    def test_a_reasoned_id_with_an_expiry_date_passes(self) -> None:
        for good in [
            "# CVE-2026-12345: only in a tool the validator never runs\nCVE-2026-12345 exp:2027-03-01\n",
            "# GHSA-cfgh-jmpq-rvwx: reason\nGHSA-cfgh-jmpq-rvwx exp:2027-03-01\n",
        ]:
            with self.subTest(good):
                self.assertEqual(ignore_problems(good), [])

    def test_a_missing_reason_or_expiry_is_caught(self) -> None:
        bad = {
            "no reason": "CVE-2026-12345 exp:2027-03-01\n",
            "empty reason": "# CVE-2026-12345:\nCVE-2026-12345 exp:2027-03-01\n",
            "reason for another id": "# CVE-2026-99999: reason\nCVE-2026-12345 exp:2027-03-01\n",
            "blank line between": "# CVE-2026-12345: reason\n\nCVE-2026-12345 exp:2027-03-01\n",
            "no expiry": "# CVE-2026-12345: reason\nCVE-2026-12345\n",
            "wrong expiry syntax": "# CVE-2026-12345: reason\nCVE-2026-12345 until:2027-03-01\n",
            "not an id": "# libssl: reason\nlibssl exp:2027-03-01\n",
        }
        for case, text in bad.items():
            with self.subTest(case):
                self.assertTrue(ignore_problems(text))


class TrivyCountsTest(unittest.TestCase):
    def test_counts_by_severity_and_fix(self) -> None:
        report = {
            "Results": [
                {"Target": "os", "Vulnerabilities": [vulnerability("HIGH", "1.2"), vulnerability("HIGH")]},
                {"Target": "jar", "Vulnerabilities": [vulnerability("CRITICAL", "2.0"), vulnerability("WEIRD")]},
                {"Target": "clean"},  # Trivy leaves out the key when nothing was found
                {"Target": "null", "Vulnerabilities": None},
            ]
        }
        total, fixable = trivy_counts.count(report)
        self.assertEqual(dict(total), {"HIGH": 2, "CRITICAL": 1, "UNKNOWN": 1})
        self.assertEqual(dict(fixable), {"HIGH": 1, "CRITICAL": 1})

    def test_an_empty_report_is_all_zero(self) -> None:
        empty: list[dict[str, Any]] = [{}, {"Results": None}, {"Results": []}]
        for report in empty:
            table = trivy_counts.table(*trivy_counts.count(report))
            self.assertIn("| CRITICAL | 0 | 0 |", table)
            self.assertIn("| **Total** | **0** | **0** |", table)

    def test_the_command_line_prints_the_table_and_exits_0(self) -> None:
        report = {"Results": [{"Vulnerabilities": [vulnerability("CRITICAL", "1.0"), vulnerability("LOW")]}]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trivy.json"
            path.write_text(json.dumps(report), encoding="utf-8")
            done = subprocess.run(
                [sys.executable, str(COUNTS), str(path)], capture_output=True, text=True, timeout=30, check=False
            )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("| CRITICAL | 1 | 1 |", done.stdout)
        self.assertIn("| LOW | 1 | 0 |", done.stdout)
        self.assertIn("| **Total** | **2** | **1** |", done.stdout)

    def test_wrong_usage_exits_2(self) -> None:
        self.assertEqual(trivy_counts.main([]), 2)
        self.assertEqual(trivy_counts.main(["a.json", "b.json", "c.json"]), 2)

    def test_the_line_names_trivy_and_the_database_date(self) -> None:
        version = {
            "Version": "0.76.2",
            "VulnerabilityDB": {
                "Version": 2,
                "UpdatedAt": "2026-12-03T06:12:34Z",
                "NextUpdate": "2026-12-04T06:12:34Z",
            },
        }
        self.assertEqual(
            trivy_counts.measured_with(version),
            "Measured with Trivy 0.76.2, vulnerability DB v2 updated 2026-12-03T06:12:34Z",
        )

    def test_a_missing_database_is_said_not_left_out(self) -> None:
        for version in ({"Version": "0.76.2"}, {"Version": "0.76.2", "VulnerabilityDB": None}, {}):
            with self.subTest(version):
                self.assertTrue(trivy_counts.measured_with(version).endswith("vulnerability DB: not reported"))

    def test_the_command_line_prints_the_line_above_the_table(self) -> None:
        version = {"Version": "0.76.2", "VulnerabilityDB": {"Version": 2, "UpdatedAt": "2026-12-03T06:12:34Z"}}
        with tempfile.TemporaryDirectory() as tmp:
            report, info = Path(tmp) / "trivy.json", Path(tmp) / "trivy-version.json"
            report.write_text(json.dumps({"Results": []}), encoding="utf-8")
            info.write_text(json.dumps(version), encoding="utf-8")
            done = subprocess.run(
                [sys.executable, str(COUNTS), str(report), str(info)],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
        self.assertEqual(done.returncode, 0, done.stderr)
        lines = done.stdout.splitlines()
        self.assertEqual(lines[0], "Measured with Trivy 0.76.2, vulnerability DB v2 updated 2026-12-03T06:12:34Z")
        self.assertEqual(lines[1], "")
        self.assertEqual(lines[2], "| Severity | Findings | With a fix |")


if __name__ == "__main__":
    unittest.main()

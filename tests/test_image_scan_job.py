"""CI lists known vulnerabilities in the validator image, with a pinned and verified Trivy, and only reports.

Reads the `image-scan` job in .github/workflows/ci.yml: it builds the image from validator/Dockerfile,
installs a pinned Trivy release only after its SHA-256 matches, scans exactly the image it built and
never fails on a finding (no gate yet: first measure, then decide). It runs on pull requests and by
hand, not on push or the weekly schedule. Also runs validator/trivy_counts.py on a small synthetic
report. The scan itself needs Docker, the binary and the network, so it runs in CI, not here.

Needs PyYAML (backend/requirements-dev.lock); skipped (not passed) without it. CI fails on any skip
(tests/ci.py).
"""

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

try:
    import yaml  # type: ignore[import-untyped]  # no hints in PyYAML; types-PyYAML not locked
except ImportError as exc:  # pragma: no cover - only without the dev lock
    raise unittest.SkipTest(f"needs the locked dependencies (make venv): {exc}") from exc

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"
COUNTS = ROOT / "validator" / "trivy_counts.py"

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


def vulnerability(severity: str, fixed: str = "") -> dict[str, str]:
    return {"VulnerabilityID": "CVE-2026-0001", "Severity": severity, "FixedVersion": fixed}


class ImageScanJobTest(unittest.TestCase):
    def test_runs_on_pull_requests_and_by_hand_only(self) -> None:
        self.assertEqual(
            scan_job()["if"], "github.event_name == 'pull_request' || github.event_name == 'workflow_dispatch'"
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
        self.assertIn("IMAGE ?=", (ROOT / "validator" / "Makefile").read_text(encoding="utf-8"))  # env wins
        text = script()
        self.assertIn('docker save -o "$RUNNER_TEMP/image.tar" "$IMAGE"', text)
        self.assertIn('--input "$RUNNER_TEMP/image.tar"', text)

    def test_reports_only_and_hides_nothing(self) -> None:
        job, text = scan_job(), script()
        self.assertIn("--exit-code 0", text)  # a finding never fails the job, on purpose and visibly
        self.assertNotIn("continue-on-error", job)
        for step in job["steps"]:
            self.assertNotIn("continue-on-error", step)
            self.assertNotRegex(step.get("run", ""), r"\|\|\s*true|;\s*exit 0|--severity|--ignore-unfixed")
        self.assertIn('trivy_counts.py "$RUNNER_TEMP/trivy.json" | tee -a "$GITHUB_STEP_SUMMARY"', text)
        self.assertIn("convert --format table", text)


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


if __name__ == "__main__":
    unittest.main()

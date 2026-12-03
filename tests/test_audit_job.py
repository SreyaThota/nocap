"""CI fails when a locked package has a known vulnerability, and an ignore always says why.

Reads the `audit` job in .github/workflows/ci.yml: it installs the locks the same way as the other
jobs and runs pip-audit on both lock files with their hashes, without letting pip resolve anything
(the lock already says exactly what gets installed). An ignored advisory (`--ignore-vuln ID`) is
only allowed with a comment `# ID: reason` in the workflow, so nobody silences a CVE without a
written reason. The audit also runs weekly on its own (a new advisory can appear for a lock nobody
touched), and that schedule starts the audit and the image scan only. The audit itself needs the network, so it runs
in CI, not here.

Needs PyYAML (backend/requirements-dev.lock); skipped (not passed) without it. CI fails on any skip
(tests/ci.py).
"""

import re
import unittest
from pathlib import Path
from typing import Any

try:
    import yaml  # type: ignore[import-untyped]  # no hints in PyYAML; types-PyYAML not locked
except ImportError as exc:  # pragma: no cover - only without the dev lock
    raise unittest.SkipTest(f"needs the locked dependencies (make venv): {exc}") from exc

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"
LOCKS = ["backend/requirements.lock", "backend/requirements-dev.lock"]


def workflow() -> dict[str | bool, Any]:
    data: dict[str | bool, Any] = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    return data


def triggers() -> dict[str, Any]:
    data = workflow()
    found: dict[str, Any] = data["on"] if "on" in data else data[True]  # YAML 1.1 (PyYAML) reads the key `on` as True
    return found


def audit_job() -> dict[str, Any]:
    job: dict[str, Any] = workflow()["jobs"]["audit"]
    return job


def ignores_without_reason(workflow: str) -> list[str]:
    """Advisory ids passed to --ignore-vuln that have no `# ID: reason` comment in `workflow`."""
    ids = re.findall(r"--ignore-vuln[ =]([A-Z]+-[\w-]+)", workflow)  # PYSEC-…, GHSA-…, CVE-…
    return [i for i in ids if not re.search(rf"#[ \t]*{re.escape(i)}:[ \t]*\S", workflow)]


class AuditJobTest(unittest.TestCase):
    def test_pip_audit_checks_both_locks_with_their_hashes(self) -> None:
        runs = [step.get("run", "") for step in audit_job()["steps"]]
        self.assertIn("make venv", runs)
        audit = next(run for run in runs if "pip-audit" in run)
        self.assertTrue(audit.startswith(".venv/bin/pip-audit "), audit)
        for flag in ["--require-hashes", "--disable-pip", *(f"-r {lock}" for lock in LOCKS)]:
            self.assertIn(flag, audit)

    def test_a_finding_fails_the_job(self) -> None:
        job = audit_job()
        self.assertNotIn("continue-on-error", job)
        for step in job["steps"]:
            self.assertNotIn("continue-on-error", step)
            self.assertNotRegex(step.get("run", ""), r"\|\|\s*true|;\s*exit 0|--dry-run")

    def test_pip_audit_is_pinned_with_hashes_in_the_dev_lock(self) -> None:
        lock = (ROOT / "backend" / "requirements-dev.lock").read_text(encoding="utf-8")
        self.assertRegex(lock, r"\npip-audit==[\d.]+ \\\n\s+--hash=sha256:[0-9a-f]{64}")

    def test_every_ignored_advisory_has_a_written_reason(self) -> None:
        self.assertEqual(ignores_without_reason(WORKFLOW.read_text(encoding="utf-8")), [])

    def test_the_reason_check_catches_a_bare_ignore(self) -> None:
        bare = "run: .venv/bin/pip-audit --ignore-vuln PYSEC-2023-74 -r x.lock\n"
        self.assertEqual(ignores_without_reason(bare), ["PYSEC-2023-74"])
        explained = "# PYSEC-2023-74: only in a dev tool, never shipped\n" + bare
        self.assertEqual(ignores_without_reason(explained), [])
        self.assertEqual(ignores_without_reason("# PYSEC-2023-74:\n" + bare), ["PYSEC-2023-74"])


class WeeklyAuditTest(unittest.TestCase):
    def test_runs_weekly_and_by_hand(self) -> None:
        on = triggers()
        self.assertIn("workflow_dispatch", on)
        [entry] = on["schedule"]
        minute, hour, day_of_month, month, day_of_week = entry["cron"].split()
        self.assertEqual((day_of_month, month), ("*", "*"))
        self.assertRegex(day_of_week, r"^[0-6]$")  # one day a week, not daily
        self.assertNotEqual(minute, "0")  # GitHub delays many schedules at the full hour
        self.assertRegex(hour, r"^\d+$")

    def test_push_and_pull_request_still_run_ci(self) -> None:
        on = triggers()
        self.assertIn("push", on)
        self.assertEqual(on["pull_request"], {"branches": ["main"]})

    def test_the_schedule_starts_audit_and_image_scan_nothing_else(self) -> None:
        jobs = workflow()["jobs"]
        self.assertNotIn("if", jobs["audit"])
        others = {name: job.get("if") for name, job in jobs.items() if name != "audit"}
        self.assertTrue(others)
        # The image scan runs weekly too (new advisories appear for a base image nobody touched, as for
        # an unchanged lock), and on pull requests and by hand; never on push (tests/test_image_scan_job.py).
        scan = (
            "github.event_name == 'pull_request' || github.event_name == 'workflow_dispatch'"
            " || github.event_name == 'schedule'"
        )
        for name, condition in others.items():
            expected = scan if name == "image-scan" else "github.event_name != 'schedule'"
            self.assertEqual(condition, expected, name)

    def test_a_push_cannot_cancel_the_weekly_audit(self) -> None:
        group = workflow()["concurrency"]["group"]
        self.assertIn("${{ github.ref }}", group)
        self.assertIn("${{ github.event_name }}", group)


if __name__ == "__main__":
    unittest.main()

"""CI fails when any commit in the history holds a secret, and an allowlist entry always says why.

Reads the `secrets` job in .github/workflows/ci.yml: it checks out the full history (a key that was
committed and later deleted is still in git), installs a pinned gitleaks release only after its
SHA-256 matches, and lets a finding fail the job. An allowlist (.gitleaks.toml or .gitleaksignore)
is only allowed with a comment saying why. The scan itself needs the binary and the network, so it
runs in CI, not here.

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


def secrets_job() -> dict[str, Any]:
    job: dict[str, Any] = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]["secrets"]
    return job


def runs(job: dict[str, Any]) -> list[str]:
    return [step.get("run", "") for step in job["steps"]]


def ignore_lines_without_reason(text: str) -> list[str]:
    """Entries in a .gitleaksignore that are not directly below a `# reason` comment line."""
    missing, reason = [], False
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("#"):
            reason = bool(line.lstrip("# \t"))
        elif line:
            if not reason:
                missing.append(line)
            reason = False
        else:
            reason = False
    return missing


class SecretsJobTest(unittest.TestCase):
    def test_checks_out_the_full_history(self) -> None:
        checkout = next(s for s in secrets_job()["steps"] if "actions/checkout@" in s.get("uses", ""))
        self.assertEqual(checkout.get("with", {}).get("fetch-depth"), 0)

    def test_gitleaks_is_pinned_by_version_and_checksum(self) -> None:
        env = secrets_job()["env"]
        self.assertRegex(str(env["GITLEAKS_VERSION"]), r"^\d+\.\d+\.\d+$")
        self.assertRegex(env["GITLEAKS_SHA256"], r"^[0-9a-f]{64}$")

    def test_the_checksum_is_verified_before_gitleaks_runs(self) -> None:
        script = "\n".join(runs(secrets_job()))
        verify = script.index('echo "$GITLEAKS_SHA256  $RUNNER_TEMP/$tarball" | sha256sum -c -')
        self.assertLess(verify, script.index("tar -xzf"))
        self.assertLess(verify, script.index('"$RUNNER_TEMP/gitleaks" git'))
        self.assertIn("releases/download/v${GITLEAKS_VERSION}/", script)

    def test_scans_the_git_history_and_a_finding_fails_the_job(self) -> None:
        job = secrets_job()
        scan = next(run for run in runs(job) if '"$RUNNER_TEMP/gitleaks" git' in run)
        for flag in ["--redact", "--exit-code 1"]:
            self.assertIn(flag, scan)
        self.assertNotRegex(scan, r"--log-opts|--no-git|\bdir\b")  # whole history, not a slice
        self.assertNotIn("continue-on-error", job)
        for step in job["steps"]:
            self.assertNotIn("continue-on-error", step)
            self.assertNotRegex(step.get("run", ""), r"\|\|\s*true|;\s*exit 0|--exit-code 0")

    def test_not_the_gitleaks_action(self) -> None:
        for job in yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"].values():
            for step in job["steps"]:
                self.assertNotIn("gitleaks-action", step.get("uses", ""))

    def test_every_allowlist_entry_has_a_written_reason(self) -> None:
        ignore = ROOT / ".gitleaksignore"
        if ignore.exists():
            self.assertEqual(ignore_lines_without_reason(ignore.read_text(encoding="utf-8")), [])
        config = ROOT / ".gitleaks.toml"
        if config.exists():  # a custom config may only add allowlists that explain themselves
            for block in re.findall(r"\[\[?\s*[\w.]*allowlists?\s*\]\]?[^\[]*", config.read_text("utf-8")):
                self.assertRegex(block, r"\bdescription\s*=\s*\"\S", block)

    def test_the_reason_check_catches_a_bare_ignore(self) -> None:
        bare = "abc123:tests/fixtures/x.xml:generic-api-key:4\n"
        self.assertEqual(ignore_lines_without_reason(bare), [bare.strip()])
        explained = "# synthetic sample key from the gitleaks docs, never valid\n" + bare
        self.assertEqual(ignore_lines_without_reason(explained), [])
        two = explained + "def456:a.py:generic-api-key:1\n"
        self.assertEqual(ignore_lines_without_reason(two), ["def456:a.py:generic-api-key:1"])
        self.assertEqual(ignore_lines_without_reason("#\n" + bare), [bare.strip()])


if __name__ == "__main__":
    unittest.main()

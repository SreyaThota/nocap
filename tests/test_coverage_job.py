"""Test coverage is a number CI prints and keeps from falling, measured the same way every time.

Reads the `tests` job in .github/workflows/ci.yml: the suite runs through tests/ci.py under
coverage.py, the next step prints `coverage report`, and both read their settings from one place,
[tool.coverage.*] in backend/pyproject.toml. fail_under there is a floor (the measured total
rounded down), so the report step goes red when coverage drops below it. The floor lives only in
pyproject.toml, never also on the command line, so there is one number to read and to raise.

The last test runs coverage for real on a tiny script that exits 1: wrapping tests/ci.py in
`coverage run` must not turn a red test run green.

Needs PyYAML and coverage (backend/requirements-dev.lock); skipped (not passed) without them. CI
fails on any skip (tests/ci.py).
"""

import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from typing import Any

try:
    import coverage  # noqa: F401  (only checks it is installed; the test runs it as a module)
    import yaml  # type: ignore[import-untyped]  # no hints in PyYAML; types-PyYAML not locked
except ImportError as exc:  # pragma: no cover - only without the dev lock
    raise unittest.SkipTest(f"needs the locked dependencies (make venv): {exc}") from exc

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"
PYPROJECT = ROOT / "backend" / "pyproject.toml"
RCFILE = "--rcfile=backend/pyproject.toml"


def tests_steps() -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]["tests"]["steps"]
    return found


def coverage_config() -> dict[str, Any]:
    config: dict[str, Any] = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["tool"]["coverage"]
    return config


class CoverageStepsTest(unittest.TestCase):
    def test_tests_run_under_coverage_through_ci_py(self) -> None:
        step = next(s for s in tests_steps() if s.get("name") == "Tests")
        self.assertEqual(step["run"], f".venv/bin/python -m coverage run {RCFILE} tests/ci.py")

    def test_report_comes_right_after_the_tests_and_can_fail(self) -> None:
        names = [s.get("name") for s in tests_steps()]
        report = tests_steps()[names.index("Tests") + 1]
        self.assertEqual(report.get("name"), "Coverage report")
        self.assertEqual(report["run"], f".venv/bin/python -m coverage report {RCFILE}")
        self.assertNotIn("continue-on-error", report)
        self.assertNotIn("if", report)  # runs only when the tests passed; a red run has no honest number

    def test_the_floor_is_only_in_pyproject(self) -> None:
        self.assertNotIn("--fail-under", WORKFLOW.read_text(encoding="utf-8"))


class CoverageConfigTest(unittest.TestCase):
    def test_measures_only_the_backend_package_with_branches(self) -> None:
        run = coverage_config()["run"]
        self.assertEqual(run["source_pkgs"], ["nocap"])
        self.assertIs(run["branch"], True)

    def test_floor_is_a_whole_percent_above_zero(self) -> None:
        floor = coverage_config()["report"]["fail_under"]
        self.assertIsInstance(floor, int)  # rounded down to a whole percent, not a decimal to chase
        self.assertGreater(floor, 0)
        self.assertLessEqual(floor, 100)

    def test_coverage_is_locked_with_hashes(self) -> None:
        lock = (ROOT / "backend" / "requirements-dev.lock").read_text(encoding="utf-8")
        self.assertRegex(lock, r"\ncoverage==[\d.]+ \\\n\s+--hash=sha256:[0-9a-f]{64}")


class CoverageKeepsTheExitCodeTest(unittest.TestCase):
    def test_a_failing_script_stays_failing_under_coverage_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "red.py"
            script.write_text("import sys\nsys.exit(1)\n", encoding="utf-8")
            process = subprocess.run(
                [sys.executable, "-m", "coverage", "run", f"--data-file={Path(tmp) / '.coverage'}", str(script)],
                cwd=tmp,
                capture_output=True,
                text=True,
                timeout=60,
            )
        self.assertEqual(process.returncode, 1, process.stderr)


if __name__ == "__main__":
    unittest.main()

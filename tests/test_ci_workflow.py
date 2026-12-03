"""The CI image build retries a broken download, and nothing else retries.

Runs the real `run:` script of the "Build KoSIT validator image" step from .github/workflows/ci.yml
under bash with the shell flags GitHub Actions uses (-e -o pipefail), with `make` and `sleep`
replaced by shell functions: the image is never built here. Checks that a build that fails twice and
then works passes, that one failing three times fails (a really changed file must stay red), and that
only this step has a retry (a failing test must never be run again until it passes).

Needs bash and PyYAML (backend/requirements-dev.lock); skipped (not passed) without them. CI fails on
any skip (tests/ci.py).
"""

import shutil
import subprocess
import unittest
from pathlib import Path
from typing import Any

try:
    import yaml  # type: ignore[import-untyped]  # no hints in PyYAML; types-PyYAML not locked
except ImportError as exc:  # pragma: no cover - only without the dev lock
    raise unittest.SkipTest(f"needs the locked dependencies (make venv): {exc}") from exc

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"
BUILD_STEP = "Build KoSIT validator image"


def steps() -> dict[str, dict[str, Any]]:
    jobs = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]
    return {f"{job}: {s.get('name', '')}": s for job, j in jobs.items() for s in j["steps"]}


def run_build_step(failures: int) -> tuple[subprocess.CompletedProcess[str], int, int]:
    """The step's script with `make` failing `failures` times; returns (process, makes, sleeps)."""
    script = steps()[f"tests: {BUILD_STEP}"]["run"]
    fakes = (
        f"n=0; s=0; trap 'echo \"makes=$n sleeps=$s\" >&2' EXIT\n"
        f'make() {{ n=$((n + 1)); [ "$1" = validator-image ] && [ "$n" -gt {failures} ]; }}\n'
        "sleep() { s=$((s + 1)); }\n"
    )
    bash = shutil.which("bash")
    assert bash is not None
    process = subprocess.run(
        [bash, "--noprofile", "--norc", "-eo", "pipefail", "-c", fakes + script],
        capture_output=True,
        text=True,
        timeout=30,
    )
    counts = dict(part.split("=") for part in process.stderr.split()[-2:])
    return process, int(counts["makes"]), int(counts["sleeps"])


@unittest.skipIf(shutil.which("bash") is None, "bash is not available")
class ImageBuildRetryTest(unittest.TestCase):
    def test_first_try_works(self) -> None:
        process, makes, sleeps = run_build_step(failures=0)
        self.assertEqual((process.returncode, makes, sleeps), (0, 1, 0))

    def test_broken_download_twice_then_green(self) -> None:
        process, makes, sleeps = run_build_step(failures=2)
        self.assertEqual((process.returncode, makes, sleeps), (0, 3, 2))
        self.assertIn("try 2 of 3", process.stdout)

    def test_three_failures_stay_red(self) -> None:
        process, makes, sleeps = run_build_step(failures=3)
        self.assertEqual((process.returncode, makes, sleeps), (1, 3, 2))


class OnlyTheImageBuildRetriesTest(unittest.TestCase):
    def test_the_image_scan_builds_with_the_same_script(self) -> None:
        all_steps = steps()
        self.assertEqual(all_steps[f"image-scan: {BUILD_STEP}"]["run"], all_steps[f"tests: {BUILD_STEP}"]["run"])

    def test_no_other_step_loops_or_retries(self) -> None:
        for name, step in steps().items():
            if name in (f"tests: {BUILD_STEP}", f"image-scan: {BUILD_STEP}"):
                continue
            with self.subTest(name):
                run = step.get("run", "")
                self.assertNotRegex(run, r"\b(for|while|until)\b|retry")
                self.assertNotIn("continue-on-error", step)


class TestStepIsStrictTest(unittest.TestCase):
    def test_tests_run_through_ci_py_with_ci_set(self) -> None:
        """tests/ci.py allows the known local skips unless CI is set; on the runner it must be."""
        step = steps()["tests: Tests"]
        self.assertIn("tests/ci.py", step["run"])
        self.assertEqual(step["env"]["CI"], "true")


if __name__ == "__main__":
    unittest.main()

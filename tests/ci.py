"""Runs every test in tests/ and fails if a test was skipped that must not skip here.

Locally, Docker- and make-dependent tests skip when the tool is missing, which is convenient on
a laptop. In CI a skip would hide a broken setup (the KoSIT tests would just not run), so CI
uses this runner instead of `python -m unittest`:

    NOCAP_REQUIRE_SAMPLES=1 python3 tests/ci.py

In CI (the CI environment variable is set) every skip is a failure. Locally, exactly the tests in
KNOWN_LOCAL_SKIPS may skip, and only with the reason written next to them (make missing on
Windows, no time zone database). Any other skip still fails, so a green local run exits 0 and a
red exit code always means something is really wrong. The last line says which it was.

`python tests/ci.py --fast` (`make test-fast`) is the quick local run: every test marked @slow
skips with SLOW_REASON, and nothing else may skip that would not skip in a full local run. CI
ignores --fast and always runs every test, so marking a test slow never takes it out of the gate.

Standard library only.
"""

import os
import sys
import time
import unittest
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import TextIO

TESTS = Path(__file__).resolve().parent

# How many of the slowest tests the runner lists at the end (unittest's own `durations` report).
SLOWEST = 10

# Test id -> the exact skip reason that is allowed for it, outside CI only.
KNOWN_LOCAL_SKIPS: dict[str, str] = {
    "test_makefile.RootMakefileTest.test_cost_report_reads_the_log_by_absolute_path": "make is not available",
    "test_makefile.RootMakefileTest.test_cost_report_without_a_log_fails_with_usage": "make is not available",
    "test_makefile.RootMakefileTest.test_eval_scores_offline_from_backend": "make is not available",
    "test_makefile.RootMakefileTest.test_lock_keeps_the_pins_unless_told_to_upgrade": "make is not available",
    "test_makefile.RootMakefileTest.test_missing_file_argument_fails_with_usage": "make is not available",
    "test_makefile.RootMakefileTest.test_relative_file_is_mounted_from_its_absolute_folder": "make is not available",
    "test_makefile.RootMakefileRealRunTest.test_validate_writes_reports_into_a_new_out_folder": (
        "make or Docker is not available"
    ),
    "test_result_cli.BerlinTodayTest.test_equals_the_time_zone_database_every_hour": (
        "no time zone database on this machine (CI has one)"
    ),
}


def in_ci(environ: Mapping[str, str] = os.environ) -> bool:
    """GitHub Actions sets CI=true; ci.yml also sets it on the test step."""
    return environ.get("CI", "").strip().lower() not in ("", "0", "false")


# The only skip reason a --fast run adds.
SLOW_REASON = "slow: left to CI and the full local run"


def fast_run(environ: Mapping[str, str] = os.environ) -> bool:
    """test-fast is on: NOCAP_FAST=1 outside CI. CI ignores it, so CI always runs every test."""
    return environ.get("NOCAP_FAST", "") == "1" and not in_ci(environ)


def slow[T: Callable[..., object]](item: T) -> T:
    """Marks a test, or a whole TestCase class, as slow: a --fast run skips it.

    On a class, setUpClass is skipped too, which is where the expensive validator runs usually are.
    The environment is read when the test module is imported, so main() sets it before discovery.
    """
    return unittest.skipIf(fast_run(), SLOW_REASON)(item)


def verdict(result: unittest.TestResult, ci: bool, fast: bool = False) -> tuple[int, list[str]]:
    """The exit code and the lines to print last: one per skip that is not allowed, then the summary."""
    lines = []
    known = 0
    left_to_ci = 0
    for test, reason in result.skipped:
        if not ci and KNOWN_LOCAL_SKIPS.get(test.id()) == reason:
            known += 1
        elif fast and not ci and reason == SLOW_REASON:
            left_to_ci += 1
        else:
            where = "IN CI" if ci else "LOCALLY (not a known local skip)"
            lines.append(f"NOT ALLOWED {where}, skipped: {test.id()}: {reason}")
    not_allowed = len(lines)
    if result.wasSuccessful() and not not_allowed:
        summary = f"{result.testsRun} run, OK, {known} known local skips"
        if fast and not ci:
            summary += f", {left_to_ci} slow tests left to CI"
        lines.append(summary)
        return 0, lines
    problems = [
        f"{len(result.failures)} failures",
        f"{len(result.errors)} errors",
        f"{not_allowed} skips not allowed",
    ]
    if result.unexpectedSuccesses:
        problems.append(f"{len(result.unexpectedSuccesses)} unexpected successes")
    lines.append(f"{result.testsRun} run, FAILED: {', '.join(problems)}")
    return 1, lines


def time_split(result: unittest.TestResult, wall: float) -> str:
    """Seconds inside test methods (setUp + test + tearDown) vs. everything else.

    unittest's durations report times each test, but not setUpClass/setUpModule (where for example
    the validator image is built) or discovery; the gap to the wall-clock time is that part.
    """
    inside = sum(seconds for _, seconds in result.collectedDurations)
    outside = wall - inside
    return (
        f"{wall:.0f} s total: {inside:.0f} s inside tests, {outside:.0f} s outside them (class/module setup, discovery)"
    )


def runner(stream: TextIO | None = None) -> unittest.TextTestRunner:
    """None = sys.stderr, as unittest's own default."""
    return unittest.TextTestRunner(stream=stream, verbosity=2, durations=SLOWEST)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args not in ([], ["--fast"]):
        print("usage: python tests/ci.py [--fast]", file=sys.stderr)
        return 2
    if args == ["--fast"]:
        # Before discovery: @slow reads it when each test module is imported.
        os.environ["NOCAP_FAST"] = "1"
        if in_ci():
            print("--fast is ignored in CI: every test runs", file=sys.stderr)
    fast = fast_run()
    start = time.perf_counter()
    suite = unittest.defaultTestLoader.discover(str(TESTS))
    result = runner().run(suite)
    print(time_split(result, time.perf_counter() - start), file=sys.stderr)
    code, lines = verdict(result, in_ci(), fast)
    for line in lines:
        print(line, file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())

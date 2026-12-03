"""tests/ci.py: skip = failure in CI; locally only the named known skips, with their exact reason.

The runner's verdict is checked on fake unittest results (no test is run twice). One guard test
keeps the named list honest: every id in it is a real test, and its reason is written in that
test's source, so renaming a test or rewording its skip shows up here instead of as a silent
"not a known local skip".
"""

import io
import unittest
from pathlib import Path

import ci

TESTS = Path(__file__).resolve().parent
MAKE = "test_makefile.RootMakefileTest.test_eval_scores_offline_from_backend"
TZ = "test_result_cli.BerlinTodayTest.test_equals_the_time_zone_database_every_hour"


class FakeTest:
    def __init__(self, test_id: str) -> None:
        self._id = test_id

    def id(self) -> str:
        return self._id


def fake_result(run: int, skips: dict[str, str], failures: int = 0, errors: int = 0) -> unittest.TestResult:
    result = unittest.TestResult()
    result.testsRun = run
    for test_id, reason in skips.items():
        # FakeTest only has id(), which is all ci.py reads; unittest's types want a real TestCase.
        result.addSkip(FakeTest(test_id), reason)  # type: ignore[arg-type]
    result.failures = [(FakeTest(f"test_x.T.test_fail_{i}"), "AssertionError") for i in range(failures)]  # type: ignore[misc]
    result.errors = [(FakeTest(f"test_x.T.test_error_{i}"), "RuntimeError") for i in range(errors)]  # type: ignore[misc]
    return result


class LocalRunTest(unittest.TestCase):
    def test_all_known_skips_with_their_reason_exit_0(self) -> None:
        code, lines = ci.verdict(fake_result(446, dict(ci.KNOWN_LOCAL_SKIPS)), ci=False)
        self.assertEqual((code, lines), (0, ["446 run, OK, 8 known local skips"]))

    def test_no_skips_exit_0(self) -> None:
        self.assertEqual(ci.verdict(fake_result(10, {}), ci=False), (0, ["10 run, OK, 0 known local skips"]))

    def test_a_known_test_skipping_for_another_reason_fails(self) -> None:
        code, lines = ci.verdict(fake_result(10, {MAKE: "ZUGFeRD samples not fetched"}), ci=False)
        self.assertEqual(code, 1)
        self.assertEqual(
            lines,
            [
                f"NOT ALLOWED LOCALLY (not a known local skip), skipped: {MAKE}: ZUGFeRD samples not fetched",
                "10 run, FAILED: 0 failures, 0 errors, 1 skips not allowed",
            ],
        )

    def test_an_unknown_test_skipping_with_a_known_reason_fails(self) -> None:
        code, lines = ci.verdict(fake_result(10, {"test_kosit.T.test_real": "make is not available"}), ci=False)
        self.assertEqual(code, 1)
        self.assertEqual(lines[-1], "10 run, FAILED: 0 failures, 0 errors, 1 skips not allowed")

    def test_a_failure_still_fails_next_to_known_skips(self) -> None:
        code, lines = ci.verdict(fake_result(10, {TZ: ci.KNOWN_LOCAL_SKIPS[TZ]}, failures=1, errors=2), ci=False)
        self.assertEqual((code, lines), (1, ["10 run, FAILED: 1 failures, 2 errors, 0 skips not allowed"]))

    def test_an_unexpected_success_fails(self) -> None:
        result = fake_result(3, {})
        result.addUnexpectedSuccess(FakeTest("test_x.T.test_expected_to_fail"))  # type: ignore[arg-type]  # FakeTest, see above
        self.assertEqual(
            ci.verdict(result, ci=False),
            (1, ["3 run, FAILED: 0 failures, 0 errors, 0 skips not allowed, 1 unexpected successes"]),
        )


class CiRunTest(unittest.TestCase):
    def test_a_known_local_skip_fails_in_ci(self) -> None:
        code, lines = ci.verdict(fake_result(446, {TZ: ci.KNOWN_LOCAL_SKIPS[TZ]}), ci=True)
        self.assertEqual(code, 1)
        self.assertEqual(
            lines,
            [
                f"NOT ALLOWED IN CI, skipped: {TZ}: {ci.KNOWN_LOCAL_SKIPS[TZ]}",
                "446 run, FAILED: 0 failures, 0 errors, 1 skips not allowed",
            ],
        )

    def test_every_known_skip_counts_in_ci(self) -> None:
        code, lines = ci.verdict(fake_result(446, dict(ci.KNOWN_LOCAL_SKIPS)), ci=True)
        self.assertEqual(code, 1)
        self.assertEqual(lines[-1], "446 run, FAILED: 0 failures, 0 errors, 8 skips not allowed")

    def test_no_skips_in_ci_exit_0(self) -> None:
        self.assertEqual(ci.verdict(fake_result(446, {}), ci=True), (0, ["446 run, OK, 0 known local skips"]))


class InCiTest(unittest.TestCase):
    def test_ci_variable(self) -> None:
        for env, expected in [
            ({}, False),
            ({"CI": ""}, False),
            ({"CI": "false"}, False),
            ({"CI": "0"}, False),
            ({"CI": "true"}, True),
            ({"CI": "1"}, True),
            ({"CI": "True"}, True),
        ]:
            with self.subTest(env=env):
                self.assertIs(ci.in_ci(env), expected)


class SlowestTestsTest(unittest.TestCase):
    """The runner lists the slowest tests at the end and says how much time the tests themselves took."""

    def test_runner_reports_the_10_slowest(self) -> None:
        self.assertEqual(ci.SLOWEST, 10)
        self.assertEqual(ci.runner().durations, 10)

    def test_report_names_each_test_with_its_seconds(self) -> None:
        class Two(unittest.TestCase):
            def test_a(self) -> None:
                pass

            def test_b(self) -> None:
                pass

        stream = io.StringIO()
        ci.runner(stream).run(unittest.defaultTestLoader.loadTestsFromTestCase(Two))
        report = stream.getvalue().split("Slowest test durations")[1]
        for name in ("test_a", "test_b"):
            self.assertRegex(report, rf"\d+\.\d{{3}}s +{name} ")

    def test_time_split_counts_what_the_tests_took(self) -> None:
        result = unittest.TestResult()
        result.collectedDurations = [("test_x.T.test_a", 2.0), ("test_x.T.test_b", 3.0)]
        line = ci.time_split(result, 12.0)
        self.assertEqual(line, "12 s total: 5 s inside tests, 7 s outside them (class/module setup, discovery)")


class KnownListIsRealTest(unittest.TestCase):
    def test_every_listed_id_is_a_test_and_its_reason_is_in_its_source(self) -> None:
        for test_id, reason in ci.KNOWN_LOCAL_SKIPS.items():
            with self.subTest(test_id):
                loaded = unittest.defaultTestLoader.loadTestsFromName(test_id)  # AttributeError if it is gone
                self.assertEqual([test.id() for test in loaded if isinstance(test, unittest.TestCase)], [test_id])
                module = test_id.split(".")[0]
                self.assertIn(f'"{reason}"', (TESTS / f"{module}.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()

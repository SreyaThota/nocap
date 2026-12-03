"""The terminal demo (`python -m nocap.result FILE`, backend/nocap/result.py `main`).

1. Exit 0 for every completed check, red ones too: one official file (green), one broken file (red),
   one MINIMUM PDF (red, KoSIT not asked). Stdout is exactly the result body check_file builds.
2. Non-zero only when there is no result: 2 for a usage error, 1 if the validator itself failed.
3. The API is off without a key, and the terminal says so on stderr (stdout stays pure JSON).
4. Run as a real `python -m` process: UTF-8 JSON on stdout whatever the console's code page.
5. The Berlin date without a time zone database: the EU summer-time rule, checked hour by hour
   against the system's database where there is one (CI, Linux).
"""

import io
import json
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stderr
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

from test_example_sources import PROFILE_NOT_ALLOWED  # noqa: E402
from test_example_sources import SOURCES as KOSIT_SOURCES  # noqa: E402
from test_pre_kosit import FIXTURES  # noqa: E402
from test_result import never_called, present, recorded  # noqa: E402

from nocap.kosit import KositError, KositRun  # noqa: E402
from nocap.result import Validate, berlin_today, check_file, main  # noqa: E402

DAY = "2026-12-02"
NO_KEY: dict[str, str] = {}


def run(argv: list[str], validate: Validate = never_called, env: dict[str, str] = NO_KEY) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = main(argv, env, validate=validate, out=out, err=err)
    return code, out.getvalue(), err.getvalue()


class CompletedChecksExitZeroTest(unittest.TestCase):
    def assert_prints_the_body(self, path: Path, validate: Validate, outcome: str) -> None:
        code, out, err = run([str(path), "--day", DAY], validate)
        self.assertEqual(code, 0, err)
        body = json.loads(out)
        expected = check_file(path.name, path.read_bytes(), checked_on=date.fromisoformat(DAY), validate=validate)
        self.assertEqual(body, json.loads(json.dumps(expected.body)))
        self.assertEqual(body["validation"]["outcome"], outcome)

    def test_official_file_green(self) -> None:
        path, report = KOSIT_SOURCES["result-valid.json"]
        self.assert_prints_the_body(path, recorded(report), "valid")

    def test_broken_file_red_is_still_exit_zero(self) -> None:
        path, report = KOSIT_SOURCES["result-invalid-vat-relevant.json"]
        self.assert_prints_the_body(path, recorded(report), "invalid")

    def test_minimum_pdf_red_without_asking_kosit(self) -> None:
        if not present(PROFILE_NOT_ALLOWED, self):
            self.skipTest("ZUGFeRD samples not fetched")
        self.assert_prints_the_body(PROFILE_NOT_ALLOWED, never_called, "invalid")
        _, out, _ = run([str(PROFILE_NOT_ALLOWED), "--day", DAY])
        self.assertEqual(json.loads(out)["validation"]["invalid_reason"], "profile_not_allowed")


class NoResultExitsNonZeroTest(unittest.TestCase):
    def test_usage_errors_exit_2_and_print_nothing(self) -> None:
        official = str(KOSIT_SOURCES["result-valid.json"][0])
        cases = {
            "no file": [],
            "two files": [official, official],
            "missing file": [str(ROOT / "no-such-invoice.xml")],
            "a directory": [str(ROOT / "data")],
            "bad day": [official, "--day", "02.12.2026"],
        }
        for name, argv in cases.items():
            with self.subTest(name), redirect_stderr(io.StringIO()):  # argparse prints there itself
                code, out, _ = run(argv)
                self.assertEqual(code, 2)
                self.assertEqual(out, "")

    def test_validator_failure_exits_1_and_prints_nothing(self) -> None:
        def broken_validator(xml: bytes) -> KositRun:
            raise KositError("docker is not installed")

        code, out, err = run([str(KOSIT_SOURCES["result-valid.json"][0])], broken_validator)
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("docker is not installed", err)


class ApiOffTest(unittest.TestCase):
    def test_no_key_means_api_off_said_on_stderr(self) -> None:
        path, report = KOSIT_SOURCES["result-invalid-vat-relevant.json"]
        code, out, err = run([str(path), "--day", DAY], recorded(report), env={"ANTHROPIC_API_KEY": "  "})
        self.assertEqual(code, 0)
        self.assertIn("API off", err)
        errors = [f for f in json.loads(out)["findings"] if f["severity"] == "error"]
        self.assertTrue(errors)
        for f in errors:
            self.assertEqual(f["explanation"]["status"], "unavailable")


class RealProcessTest(unittest.TestCase):
    def test_python_m_prints_utf8_json(self) -> None:
        # An unreadable PDF is decided before KoSIT, so this needs neither Docker nor the samples.
        path = FIXTURES / "truncated.pdf"
        env = {"SYSTEMROOT": os.environ.get("SYSTEMROOT", "")}  # no API key, no LANG: plain console
        proc = subprocess.run(
            [sys.executable, "-m", "nocap.result", str(path)],
            cwd=ROOT / "backend",
            capture_output=True,
            env=env,
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        body = json.loads(proc.stdout.decode("utf-8"))
        self.assertEqual(body["validation"]["invalid_reason"], "unreadable_pdf")
        # The German headline ("Wir konnten diese Datei nicht prüfen.") survives a console without UTF-8.
        self.assertIn("ü", body["summary"]["de"]["headline"])


class BerlinTodayTest(unittest.TestCase):
    def test_around_midnight_and_the_switches(self) -> None:
        cases = {
            datetime(2026, 12, 1, 22, 59, tzinfo=UTC): date(2026, 12, 1),  # 23:59 CET
            datetime(2026, 12, 1, 23, 0, tzinfo=UTC): date(2026, 12, 2),  # 00:00 CET
            datetime(2026, 7, 1, 21, 59, tzinfo=UTC): date(2026, 7, 1),  # 23:59 CEST
            datetime(2026, 7, 1, 22, 0, tzinfo=UTC): date(2026, 7, 2),  # 00:00 CEST
            datetime(2026, 3, 28, 23, 0, tzinfo=UTC): date(2026, 3, 29),  # night before summer time
            datetime(2026, 10, 24, 22, 0, tzinfo=UTC): date(2026, 10, 25),  # night before winter time
        }
        for moment, day in cases.items():
            with self.subTest(moment.isoformat()):
                self.assertEqual(berlin_today(moment), day)

    def test_equals_the_time_zone_database_every_hour(self) -> None:
        try:
            from zoneinfo import ZoneInfo

            berlin = ZoneInfo("Europe/Berlin")
        except Exception:  # noqa: BLE001 - Windows Python without the tzdata package
            self.skipTest("no time zone database on this machine (CI has one)")
        moment, end = datetime(2024, 1, 1, tzinfo=UTC), datetime(2031, 1, 1, tzinfo=UTC)
        checked = 0
        while moment < end:
            self.assertEqual(berlin_today(moment), moment.astimezone(berlin).date(), moment.isoformat())
            moment += timedelta(minutes=30)
            checked += 1
        self.assertGreater(checked, 120_000)


if __name__ == "__main__":
    unittest.main()

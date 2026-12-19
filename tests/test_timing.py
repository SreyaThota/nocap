"""The check-time script (`python -m nocap.timing`, backend/nocap/timing.py). No Docker, no real timing.

1. The split: a file KoSIT checks gets pre-KoSIT, KoSIT and after; a file decided before KoSIT gets
   only pre-KoSIT and is left out of the KoSIT row. A fake clock that ticks once per reading makes
   every step exactly one tick, so this checks where the marks sit, not how fast anything is.
2. The output shape: header lines, one row per step with files / median / p95 / max. Files decided
   before KoSIT are counted by why (most first), so an "invalid" KoSIT never saw is visible.
3. A validator failure on one file: named, left out of the times, exit 1; the other files still count.
4. Folders are searched for .xml and .pdf only; nothing to check is a usage error (exit 2).
5. --runner URL asks the KoSIT runner instead, and says so in the first line.
"""

import io
import shutil
import sys
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

from test_result import never_called, recorded  # noqa: E402

from nocap.kosit import KositError, KositRun  # noqa: E402
from nocap.result import Validate  # noqa: E402
from nocap.timing import FileTime, invoice_files, main, report, time_file  # noqa: E402

OFFICIAL = ROOT / "data" / "samples" / "xrechnung" / "standard" / "01.01a-INVOICE_ubl.xml"
TRUNCATED_PDF = ROOT / "tests" / "fixtures" / "pre-kosit" / "truncated.pdf"
VALID = recorded("01.01a-INVOICE_ubl-report.xml")


def ticking(step: float = 0.25) -> Callable[[], float]:
    """A clock that moves `step` seconds every time it is read."""
    now = [0.0]

    def clock() -> float:
        now[0] += step
        return now[0]

    return clock


def failing(xml: bytes) -> KositRun:
    raise KositError("docker is not installed")


class TimeFileTest(unittest.TestCase):
    def test_a_file_kosit_checks_has_three_steps(self) -> None:
        t = time_file(OFFICIAL, validate=VALID, clock=ticking())
        self.assertEqual(t, FileTime("01.01a-INVOICE_ubl.xml", "valid", 250, 250, 250))
        self.assertEqual(t.total_ms, 750)

    def test_a_file_decided_before_kosit_has_no_kosit_step(self) -> None:
        t = time_file(TRUNCATED_PDF, validate=never_called, clock=ticking())
        self.assertEqual(t, FileTime("truncated.pdf", "invalid", 250, None, 0, "unreadable_pdf"))
        self.assertIsNone(t.step_ms("KoSIT"))

    def test_a_validator_failure_is_raised(self) -> None:
        with self.assertRaises(KositError):
            time_file(OFFICIAL, validate=failing, clock=ticking())


class ReportTest(unittest.TestCase):
    def test_rows_per_step(self) -> None:
        times = [
            FileTime("a.xml", "valid", 10, 3000, 20),
            FileTime("b.xml", "invalid", 30, 5000, 40),
            FileTime("c.pdf", "invalid", 5, None, 0, "no_embedded_xml"),
        ]
        lines = report(times, []).splitlines()
        self.assertEqual(lines[0], "files checked       3 (API off, one KoSIT container per file, as the app does)")
        self.assertEqual(lines[1], "outcomes            invalid 2, valid 1")
        self.assertEqual(lines[2], "KoSIT asked         2 of 3")
        self.assertEqual(lines[3], "before KoSIT        1: no_embedded_xml 1")
        self.assertEqual(lines[4], "")
        self.assertEqual(lines[5].split(), ["seconds", "per", "file", "files", "median", "p95", "max"])
        rows = {line[:18].strip(): line[18:].split() for line in lines[6:]}
        self.assertEqual(
            rows,
            {
                "pre-KoSIT": ["3", "0.01", "0.03", "0.03"],
                "KoSIT": ["2", "3.00", "5.00", "5.00"],
                "after": ["3", "0.02", "0.04", "0.04"],
                "total": ["3", "3.03", "5.07", "5.07"],
            },
        )

    def test_reasons_before_kosit_most_first_then_by_name(self) -> None:
        times = [
            FileTime("a.pdf", "not_covered", 1, None, 0, "not_covered EXTENDED"),
            FileTime("b.pdf", "invalid", 1, None, 0, "profile_not_allowed MINIMUM"),
            FileTime("c.pdf", "invalid", 1, None, 0, "no_embedded_xml"),
            FileTime("d.pdf", "invalid", 1, None, 0, "no_embedded_xml"),
            FileTime("e.pdf", "invalid", 1, None, 0, "profile_not_allowed BASIC-WL"),
            FileTime("f.xml", "valid", 1, 2, 3),
        ]
        self.assertIn(
            "before KoSIT        5: no_embedded_xml 2, not_covered EXTENDED 1, profile_not_allowed BASIC-WL 1,"
            " profile_not_allowed MINIMUM 1\n",
            report(times, []),
        )

    def test_no_reasons_line_when_kosit_saw_every_file(self) -> None:
        text = report([FileTime("a.xml", "valid", 1, 2, 3)], [])
        self.assertIn("KoSIT asked         1 of 1\n", text)
        self.assertNotIn("before KoSIT", text)

    def test_failed_files_are_named(self) -> None:
        text = report([FileTime("a.xml", "valid", 1, 2, 3)], ["b.xml"])
        self.assertIn("validator failed    1: b.xml (not in the times)", text)


class MainTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def run_main(self, argv: list[str], validate: Validate = VALID) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        code = main(argv, validate=validate, clock=ticking(), out=out, err=err)
        return code, out.getvalue(), err.getvalue()

    def test_a_folder_is_searched_for_xml_and_pdf(self) -> None:
        shutil.copyfile(OFFICIAL, self.dir / "a.xml")
        (self.dir / "sub").mkdir()
        shutil.copyfile(TRUNCATED_PDF, self.dir / "sub" / "b.PDF")
        (self.dir / "notes.md").write_text("not an invoice file", encoding="utf-8")
        self.assertEqual(invoice_files([self.dir]), [self.dir / "a.xml", self.dir / "sub" / "b.PDF"])
        code, out, err = self.run_main([str(self.dir)])
        self.assertEqual((code, err), (0, ""))
        self.assertIn("files checked       2 ", out)
        self.assertIn("KoSIT asked         1 of 2\n", out)
        self.assertIn("before KoSIT        1: unreadable_pdf 1\n", out)
        self.assertEqual(len(out.splitlines()), 10)

    def test_a_validator_failure_gives_exit_1_and_keeps_the_rest(self) -> None:
        shutil.copyfile(OFFICIAL, self.dir / "a.xml")
        shutil.copyfile(TRUNCATED_PDF, self.dir / "b.pdf")
        code, out, _ = self.run_main([str(self.dir)], validate=failing)
        self.assertEqual(code, 1)
        self.assertIn("files checked       1 ", out)
        self.assertIn("validator failed    1: a.xml", out)

    def test_runner_posts_every_file_to_the_kosit_runner(self) -> None:
        shutil.copyfile(OFFICIAL, self.dir / "a.xml")
        asked: list[tuple[bytes, str]] = []

        def runner(xml: bytes, *, url: str) -> KositRun:
            asked.append((xml, url))
            raise KositError("validator not reachable: ConnectionRefusedError")

        with mock.patch("nocap.timing.run_kosit_http", runner):
            code, out, err = self.run_main(["--runner", "http://kosit:8080", str(self.dir)])
        self.assertEqual(asked, [(OFFICIAL.read_bytes(), "http://kosit:8080")])  # not the VALID stand-in
        self.assertEqual((code, err), (1, ""))
        self.assertIn("(API off, the KoSIT runner, one KoSIT run per file, as the API worker does)", out)
        self.assertIn("validator failed    1: a.xml", out)

    def test_nothing_to_check_is_a_usage_error(self) -> None:
        (self.dir / "notes.md").write_text("x", encoding="utf-8")
        code, out, err = self.run_main([str(self.dir)])
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, "python -m nocap.timing: no .xml or .pdf file found\n")


if __name__ == "__main__":
    unittest.main()

"""docs/DEMO.md is what the terminal check prints (backend/nocap/demo.py).

1. The committed page equals the generator, run on recorded KoSIT reports (no Docker needed).
2. Each demo file still ends with the outcome its plain sentence describes; a wrong one stops the run.
3. The trimmed JSON only leaves fields out, it never changes a value.
4. With Docker: the pinned validator, run today, says what the recorded report for the red file says.
"""

import sys
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

from test_example_sources import REPORTS, docker_available  # noqa: E402
from test_result import never_called, present  # noqa: E402

from nocap.demo import FILES, demo_page, run, trim  # noqa: E402
from nocap.evaluation import load_references  # noqa: E402
from nocap.kosit import KositRun, parse_report, run_kosit  # noqa: E402
from nocap.written import ReferenceExplainer, TemplateExplainer, Written, usable  # noqa: E402

PAGE = ROOT / "docs" / "DEMO.md"
# demo file → recorded report of that file; the MINIMUM PDF is decided before KoSIT and has none
RECORDED = {
    "data/samples/xrechnung/standard/01.01a-INVOICE_ubl.xml": "01.01a-INVOICE_ubl-report.xml",
    "data/broken/ubl-no-seller-city.xml": "ubl-no-seller-city-report.xml",
}


def recorded_kosit(xml: bytes) -> KositRun:
    """KoSIT as recorded for whichever demo file this XML is."""
    for path, report_name in RECORDED.items():
        if (ROOT / path).read_bytes() == xml:
            raw = (REPORTS / report_name).read_bytes()
            return KositRun(report=parse_report(raw), report_xml=raw, report_html=b"")
    return never_called(xml)


class DemoPageTest(unittest.TestCase):
    def setUp(self) -> None:
        if not all(present(ROOT / f.path, self) for f in FILES):
            self.skipTest("ZUGFeRD samples not downloaded (python data/samples/zugferd/fetch.py)")

    def test_committed_page_is_what_the_code_prints(self) -> None:
        self.assertEqual(PAGE.read_text(encoding="utf-8"), demo_page(recorded_kosit))

    def test_a_sentence_for_another_outcome_stops_the_run(self) -> None:
        red = FILES[1]
        with self.assertRaisesRegex(ValueError, "sentence describes valid/None"):
            run(replace(red, outcome="valid", invalid_reason=None), recorded_kosit)

    def test_a_ticked_written_explanation_stops_the_run(self) -> None:
        # The red file's sentence says KoSIT's own message is shown; once BR-DE-3 is ticked it isn't.
        references = ReferenceExplainer(usable(load_references(), [c.id for c in load_references()]))
        everything = Written(references, TemplateExplainer([], []))
        ticked = mock.patch.object(Written, "from_file", lambda: everything)
        with ticked, self.assertRaisesRegex(ValueError, "BR-DE-3 now has an explanation"):
            run(FILES[1], recorded_kosit)

    def test_trimming_only_leaves_fields_out(self) -> None:
        for demo in FILES:
            with self.subTest(demo.path):
                body = run(demo, recorded_kosit)
                short = trim(body)
                for block in ("file", "format", "validation"):
                    full = body[block]
                    self.assertEqual(short[block], {k: full[k] for k in short[block]})
                for block in ("invoice", "summary", "hints"):
                    self.assertEqual(short[block], body[block])
                self.assertEqual(len(short["findings"]), len(body["findings"]))
                for s, f in zip(short["findings"], body["findings"], strict=True):
                    explanation = s.pop("explanation")
                    self.assertEqual(s, {k: f[k] for k in s})
                    self.assertEqual(explanation, f["explanation"] and {"status": f["explanation"]["status"]})

    def test_one_green_one_vat_relevant_red_one_not_an_e_invoice(self) -> None:
        reasons = [(d.outcome, d.invalid_reason) for d in FILES]
        self.assertEqual(
            reasons,
            [("valid", None), ("invalid", "vat_relevant_rule_error"), ("invalid", "profile_not_allowed")],
        )

    def test_page_names_each_command_and_the_disclaimer(self) -> None:
        page = PAGE.read_text(encoding="utf-8")
        self.assertIn("Checks against official rules. Not tax advice.", page)
        for demo in FILES:
            self.assertIn(f"python -m nocap.result ../{demo.path} --day", page)


@unittest.skipUnless(docker_available(), "Docker not running")
class RecordedDemoReportIsCurrentTest(unittest.TestCase):
    def test_fresh_run_equals_recorded_report(self) -> None:
        path = ROOT / "data/broken/ubl-no-seller-city.xml"
        fresh = run_kosit(path).report
        self.assertEqual(fresh, parse_report((REPORTS / "ubl-no-seller-city-report.xml").read_bytes()))


if __name__ == "__main__":
    unittest.main()

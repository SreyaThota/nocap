"""KoSIT report → structured findings (backend/nocap/kosit.py).

Offline tests read real reports written by the pinned validator (tests/fixtures/kosit-reports,
see README there). The end-to-end test runs the validator image and needs Docker; it is skipped
(not passed) without it.
"""

import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

from nocap.kosit import IMAGE, KositError, KositReport, parse_report, run_kosit  # noqa: E402

REPORTS = ROOT / "tests" / "fixtures" / "kosit-reports"


def report(name: str) -> KositReport:
    return parse_report((REPORTS / f"{name}-report.xml").read_bytes())


def docker_available() -> bool:
    if shutil.which("docker") is None:
        return False
    return subprocess.run(["docker", "info"], capture_output=True).returncode == 0


class ParseReportTest(unittest.TestCase):
    def test_official_sample_with_tolerated_error_is_yellow_not_green(self) -> None:
        r = report("05.01a-INVOICE_ubl")
        self.assertEqual(r.engine, "KoSIT Validator 1.6.3")
        self.assertEqual(r.scenario, "EN16931 XRechnung Extension (UBL Invoice)")
        self.assertEqual((r.assessment, r.outcome, r.invalid_reason), ("accept", "valid_with_notes", None))
        self.assertEqual(r.counts, {"error": 1, "warning": 1, "information": 1})
        error, warning, info = r.findings
        self.assertEqual((error.rule_id, error.severity, error.tolerated), ("BR-CO-16", "error", True))
        self.assertEqual(error.business_terms, ["BT-115", "BT-112", "BT-113", "BT-114"])
        assert error.location.xpath is not None
        self.assertTrue(error.location.xpath.endswith("}LegalMonetaryTotal[1]"))
        self.assertEqual((warning.rule_id, warning.category, warning.tolerated), ("UBL-CR-470", None, False))
        self.assertEqual(info.rule_id, "BR-DE-TMP-32")
        # Message text is KoSIT's, only outer whitespace trimmed.
        self.assertTrue(info.kosit_message.startswith("[BR-DE-TMP-32] Eine Rechnung sollte"))

    def test_missing_buyer_reference_is_rejected_with_br_de_15_not_vat_relevant(self) -> None:
        r = report("ubl-no-buyer-reference")
        self.assertEqual((r.assessment, r.outcome), ("reject", "invalid"))
        errors = [f for f in r.findings if f.severity == "error"]
        self.assertEqual([f.rule_id for f in errors], ["BR-DE-15"])
        self.assertEqual(errors[0].business_terms, ["BT-10"])
        # The BMF's own example of a business-rule error that does not matter for VAT (L-13).
        self.assertEqual((errors[0].category, errors[0].category_source), ("other_business_rule", "L-13"))
        self.assertEqual(r.invalid_reason, "other_rule_error_only")

    def test_missing_seller_vat_id_is_vat_relevant(self) -> None:
        r = report("cii-no-seller-vat-id")
        errors = [(f.rule_id, f.category, f.category_source) for f in r.findings if f.severity == "error"]
        self.assertEqual(errors, [("BR-S-02", "vat_relevant", "L-19")] * 2 + [("BR-DE-16", "vat_relevant", "L-19")])
        self.assertEqual(r.invalid_reason, "vat_relevant_rule_error")

    def test_cii_findings_keep_every_kosit_message(self) -> None:
        r = report("cii-no-seller-vat-id")
        self.assertEqual(r.scenario, "EN16931 XRechnung (CII)")
        self.assertEqual([f.rule_id for f in r.findings if f.severity == "error"], ["BR-S-02", "BR-S-02", "BR-DE-16"])
        self.assertEqual([f.id for f in r.findings], ["f1", "f2", "f3", "f4"])

    def test_schema_error_is_a_format_error_with_line_number(self) -> None:
        r = report("ubl-german-date-format")
        self.assertEqual(r.invalid_reason, "format_error")
        first = r.findings[0]
        self.assertEqual(
            (first.step, first.rule_id, first.category, first.category_source),
            ("schema", "cvc-datatype-valid.1.2.1", "format", "L-12"),
        )
        self.assertEqual((first.location.line, first.location.xpath), (8, None))
        self.assertIn("'04.04.2016' is not a valid value for 'date'", first.kosit_message)

    def test_not_well_formed_xml_is_a_format_error_even_without_scenario(self) -> None:
        r = report("ubl-truncated")
        self.assertIsNone(r.scenario)
        self.assertEqual(r.invalid_reason, "format_error")
        self.assertEqual([(f.step, f.rule_id) for f in r.findings], [("xml", "generic-error")])

    def test_unknown_document_type_is_not_called_a_format_error(self) -> None:
        r = report("not-an-invoice")
        self.assertIsNone(r.scenario)
        self.assertEqual(r.findings, [])
        self.assertEqual((r.assessment, r.outcome, r.invalid_reason), ("reject", "invalid", "unknown_document_type"))

    def test_unknown_document_type_matches_its_contract_example(self) -> None:
        import json

        example = json.loads(
            (ROOT / "contracts" / "examples" / "result-unknown-document-type.json").read_text(encoding="utf-8")
        )["validation"]
        r = report("not-an-invoice")
        self.assertEqual(
            {
                "engine": r.engine,
                "configuration": r.configuration,
                "scenario": r.scenario,
                "assessment": r.assessment,
                "outcome": r.outcome,
                "invalid_reason": r.invalid_reason,
                "counts": r.counts,
            },
            example,
        )

    def test_outcome_and_reason_follow_the_contract_rules(self) -> None:
        from dataclasses import asdict

        from test_contract_examples import derive_invalid_reason, derive_outcome

        for path in sorted(REPORTS.glob("*-report.xml")):
            r = parse_report(path.read_bytes())
            with self.subTest(path.name):
                findings = [asdict(f) for f in r.findings]
                self.assertEqual(r.outcome, derive_outcome(r.assessment, findings))
                expected = derive_invalid_reason(findings, r.scenario) if r.outcome == "invalid" else None
                self.assertEqual(r.invalid_reason, expected)

    def test_garbage_is_an_engine_error_not_an_invalid_invoice(self) -> None:
        for data in (b"", b"<html/>", b"<rep:report xmlns:rep='http://www.xoev.de/de/validator/varl/1'/>"):
            with self.subTest(data), self.assertRaises(KositError):
                parse_report(data)


@unittest.skipUnless(docker_available(), "Docker is not available")
class RunKositTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        subprocess.run(
            ["docker", "build", "-q", "-t", IMAGE, str(ROOT / "validator")],
            check=True,
            capture_output=True,
            timeout=600,
        )

    def test_end_to_end_reject_keeps_original_reports(self) -> None:
        run = run_kosit(ROOT / "validator" / "fixtures" / "broken-no-buyer-reference_ubl.xml")
        self.assertEqual(run.report.assessment, "reject")
        self.assertEqual({f.rule_id for f in run.report.findings if f.severity == "error"}, {"BR-DE-15"})
        self.assertIn(b"<rep:report", run.report_xml)
        self.assertIn(b"<html", run.report_html)

    def test_end_to_end_accept(self) -> None:
        run = run_kosit(ROOT / "validator" / "fixtures" / "01.01a-INVOICE_uncefact.xml")
        self.assertEqual((run.report.assessment, run.report.outcome), ("accept", "valid"))
        self.assertEqual(run.report.counts["error"], 0)


if __name__ == "__main__":
    unittest.main()

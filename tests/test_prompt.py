"""The explanation prompt (backend/nocap/prompt.py): versioned, grounded, and blind to the invoice.

1. Versioned: a fingerprint of everything that shapes an answer is pinned per PROMPT_VERSION. Change
   the prompt, its input fields or the output schema without a new version and this fails, so the
   explanation cache (P2-04) never serves an answer written for another prompt.
2. Legal wording is not the model's: every category has a fixed sentence, the English ones are
   docs/PROBLEM.md point 4 word for word, the German ones carry TODO(de-review), and the system
   prompt contains all of them.
3. Grounded: every error in KoSIT's real reports becomes an input; business rules send the official
   rule text (the variant KoSIT used) and no message; schema and XML errors send the masked message.
4. Blind to the invoice: no value from the broken invoice files reaches the model, neither for the
   recorded reports (offline) nor for all broken files run through KoSIT now (needs Docker).
"""

import json
import re
import sys
import unittest
from dataclasses import asdict, replace
from pathlib import Path
from typing import get_args

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

from test_broken import broken_reports, docker_available  # noqa: E402

from nocap.grounding import matches  # noqa: E402
from nocap.kosit import Category, Finding, Location, parse_report  # noqa: E402
from nocap.prompt import (  # noqa: E402
    CATEGORY_STATEMENTS,
    MASK,
    PROMPT_VERSION,
    SYSTEM_PROMPT,
    TOLERATED_STATEMENT,
    fingerprint,
    mask_message,
    prompt_input,
    user_message,
)

# One entry per prompt version ever used. Changed the prompt on purpose? Add a new version here and
# in PROMPT_VERSION; never edit an existing line.
FINGERPRINTS = {
    "explain-v1": "31842fa06aec84485efe2590d57f0f6da5d391bdc7ecfa9def60f76a215baaa7",
}

REPORTS = ROOT / "tests" / "fixtures" / "kosit-reports"
BROKEN = ROOT / "data" / "broken"
PROMPT_SOURCE = (ROOT / "backend" / "nocap" / "prompt.py").read_text(encoding="utf-8")


def errors(report_xml: bytes) -> list[Finding]:
    return [f for f in parse_report(report_xml).findings if f.severity == "error"]


def invoice_values(path: Path) -> set[str]:
    """Every text node and attribute value in the file (works on the truncated file too)."""
    raw = path.read_text(encoding="utf-8")
    values = re.findall(r">([^<>]+)<", raw) + re.findall(r'="([^"]*)"', raw)
    # Short values ("S", "EUR", "19") are codes from official code lists, not personal data; they
    # also occur in any text. The file name is checked too: it may say whose invoice it is.
    return {v.strip() for v in values if len(v.strip()) >= 4 and not v.strip().startswith("urn:")} | {path.stem}


def strings(value: object) -> list[str]:
    """Every string in a prompt input as asdict gives it (lists, tuples and dicts walked)."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in strings(v)]
    if isinstance(value, (list, tuple)):
        return [s for v in value for s in strings(v)]
    return []


class VersionTest(unittest.TestCase):
    def test_fingerprint_is_pinned_for_this_version(self) -> None:
        self.assertIn(PROMPT_VERSION, FINGERPRINTS, "new PROMPT_VERSION: pin its fingerprint here")
        self.assertEqual(
            fingerprint(),
            FINGERPRINTS[PROMPT_VERSION],
            f"the prompt changed but PROMPT_VERSION is still {PROMPT_VERSION}: bump it and pin the new fingerprint",
        )

    def test_versions_differ(self) -> None:
        self.assertEqual(len(set(FINGERPRINTS.values())), len(FINGERPRINTS))


class LegalWordingTest(unittest.TestCase):
    def test_every_category_has_a_statement(self) -> None:
        self.assertEqual(set(CATEGORY_STATEMENTS), set(get_args(Category)))

    def test_english_statements_are_problem_md_point_4(self) -> None:
        problem = (ROOT / "docs" / "PROBLEM.md").read_text(encoding="utf-8")
        point_4 = problem[problem.index("4. **Separate three kinds of result") : problem.index("5. **Never claim")]
        point_4 = " ".join(point_4.split())
        for category in ("format", "vat_relevant", "other_business_rule"):
            with self.subTest(category):
                self.assertIn(CATEGORY_STATEMENTS[category][0], point_4)

    def test_german_statements_are_marked_for_review(self) -> None:
        for _, de in [*CATEGORY_STATEMENTS.values(), TOLERATED_STATEMENT]:
            with self.subTest(de):
                line = next(line for line in PROMPT_SOURCE.splitlines() if f'"{de}"' in line)
                self.assertIn("TODO(de-review)", line)

    def test_system_prompt_states_every_sentence(self) -> None:
        for en, de in [*CATEGORY_STATEMENTS.values(), TOLERATED_STATEMENT]:
            self.assertIn(f'"{en}"', SYSTEM_PROMPT)
            self.assertIn(f'"{de}"', SYSTEM_PROMPT)


class MaskTest(unittest.TestCase):
    def test_values_are_masked_schema_names_kept(self) -> None:
        cases = {
            # Real KoSIT messages (tests/fixtures/kosit-reports).
            "'04.04.2016' is not a valid value for 'date'.": f"'{MASK}' is not a valid value for 'date'.",
            "Element 'cbc:IssueDate' must have no element [children], and the value must be valid.": (
                "Element 'cbc:IssueDate' must have no element [children], and the value must be valid."
            ),
            "IOException while reading resource /in/ubl-truncated.xml: SXXP0003   Error reported by XML parser.": (
                f"IOException while reading resource /in/{MASK}: SXXP0003   Error reported by XML parser."
            ),
            # Xerces wording for other schema errors (same patterns, made-up values).
            "Value 'Max Mustermann GmbH' with length = '20' is not facet-valid with respect to maxLength '10' "
            "for type 'TextType'.": (
                f"Value '{MASK}' with length = '{MASK}' is not facet-valid with respect to maxLength '{MASK}' "
                "for type 'TextType'."
            ),
            "Value 'XYZ' is not facet-valid with respect to enumeration '[EUR, USD]'.": (
                f"Value '{MASK}' is not facet-valid with respect to enumeration '{MASK}'."
            ),
            "Invalid content was found starting with element '{\"urn:x:CommonBasicComponents-2\":Note}'. "
            'One of \'{"urn:x:a":ID, "urn:x:a":UUID}\' is expected.': (
                "Invalid content was found starting with element '{\"urn:x:CommonBasicComponents-2\":Note}'. "
                'One of \'{"urn:x:a":ID, "urn:x:a":UUID}\' is expected.'
            ),
            'The element type "cbc:ID" must be terminated by the matching end-tag "</cbc:ID>".': (
                'The element type "cbc:ID" must be terminated by the matching end-tag "</cbc:ID>".'
            ),
            # Looks like a name but has no namespace prefix: could be anything from the invoice.
            "The value 'Mustermann' of element 'cbc:Name' is not valid.": (
                f"The value '{MASK}' of element 'cbc:Name' is not valid."
            ),
            "Value 'DE:123' is not valid.": f"Value '{MASK}' is not valid.",
            # Only names in schema_names.json are kept (P2-16). These look like schema names but are not.
            "Value 'AcmeType' is not valid for type 'TextType'.": f"Value '{MASK}' is not valid for type 'TextType'.",
            "The value 'MustermannType' of element 'cbc:Mustermann' is not valid.": (
                f"The value '{MASK}' of element '{MASK}' is not valid."
            ),
            "Invalid content was found starting with element '{\"urn:x:a\":Mustermann}'.": (
                f"Invalid content was found starting with element '{MASK}'."
            ),
            'One of \'{"urn:x:a":ID, "urn:x:a":Mustermann}\' is expected.': f"One of '{MASK}' is expected.",
            # A bare element name is masked ('G' is also a VAT category code); a bare attribute name is kept.
            "Value 'G' is not valid.": f"Value '{MASK}' is not valid.",
            "Value 'City' is not valid.": f"Value '{MASK}' is not valid.",
            "Attribute 'currencyID' must appear on element 'cbc:PayableAmount'.": (
                "Attribute 'currencyID' must appear on element 'cbc:PayableAmount'."
            ),
            "Element 'ram:IssueDateTime' is not valid for type 'DateTimeType'.": (
                "Element 'ram:IssueDateTime' is not valid for type 'DateTimeType'."
            ),
            # XML Schema's own types are in no XSD of the configuration, so they are listed in prompt.py.
            "cvc-datatype-valid.1.2.1: '12,50' is not a valid value for 'decimal'.": (
                f"cvc-datatype-valid.1.2.1: '{MASK}' is not a valid value for 'decimal'."
            ),
        }
        for message, expected in cases.items():
            with self.subTest(message):
                self.assertEqual(mask_message(message), expected)


class GroundedInputTest(unittest.TestCase):
    def test_every_recorded_error_becomes_an_input(self) -> None:
        count = 0
        for path in sorted(REPORTS.glob("*-report.xml")):
            for finding in errors(path.read_bytes()):
                count += 1
                with self.subTest(f"{path.name} {finding.rule_id}"):
                    item = prompt_input(finding)
                    if finding.step == "business_rules":
                        self.assertIsNone(item.kosit_message)
                        self.assertEqual(len(item.rule_texts), 1)  # exactly the variant KoSIT used
                        self.assertTrue(matches(item.rule_texts[0], finding.kosit_message))
                    else:
                        self.assertEqual(item.rule_texts, ())
                        self.assertEqual(item.kosit_message, mask_message(finding.kosit_message))
                    self.assertEqual(json.loads(user_message(item)), json.loads(json.dumps(asdict(item))))
        self.assertEqual(count, 9)

    def test_warnings_and_information_are_not_explained(self) -> None:
        finding = Finding(
            id="f1",
            step="business_rules",
            rule_id="BR-DE-TMP-32",
            severity="information",
            tolerated=False,
            category=None,
            category_source=None,
            business_terms=[],
            location=Location(None, None),
            kosit_message="x",
        )
        with self.assertRaises(ValueError):
            prompt_input(finding)
        with self.assertRaises(ValueError):
            prompt_input(replace(finding, severity="warning"))

    def test_unknown_rule_falls_back_to_the_masked_message(self) -> None:
        finding = errors((REPORTS / "ubl-no-buyer-reference-report.xml").read_bytes())[0]
        unknown = replace(finding, rule_id="BR-XX-99", kosit_message="[BR-XX-99] Wert 'Mustermann' fehlt.")
        item = prompt_input(unknown)
        self.assertEqual(item.rule_texts, ())
        self.assertEqual(item.kosit_message, f"[BR-XX-99] Wert '{MASK}' fehlt.")

    def test_only_the_wording_kosit_used(self) -> None:
        # BR-08 is worded differently for UBL and CII; the model gets the one in the report.
        finding = errors((REPORTS / "ubl-no-buyer-reference-report.xml").read_bytes())[0]
        for wording in (
            "[BR-08]-An Invoice shall contain the Seller postal address (BG-5).",
            "[BR-08]-An Invoice shall contain the Seller postal address.",
        ):
            with self.subTest(wording):
                item = prompt_input(replace(finding, rule_id="BR-08", kosit_message=wording))
                self.assertEqual(item.rule_texts, (wording,))

    def test_same_finding_same_bytes(self) -> None:
        # Equal input must give an equal message, or neither the cache nor prompt caching can work.
        finding = errors((REPORTS / "cii-no-seller-vat-id-report.xml").read_bytes())[0]
        self.assertEqual(user_message(prompt_input(finding)), user_message(prompt_input(replace(finding, id="f9"))))


class BlindToInvoiceTest(unittest.TestCase):
    def assert_no_value_sent(self, invoice: Path, report_xml: bytes) -> int:
        values = invoice_values(invoice)
        sent = 0
        for finding in errors(report_xml):
            item = prompt_input(finding)
            # The official rule texts are not from the invoice; every other string in the input is
            # checked. Only strings: a JSON `false` (tolerated) is not a value from the invoice, but
            # an invoice's own `false` (02.02a's ChargeIndicator) would match it.
            message = "\n".join(strings({**asdict(item), "rule_texts": []}))
            leaked = sorted(v for v in values if v in message)
            with self.subTest(f"{invoice.name} {finding.rule_id}"):
                self.assertEqual(leaked, [])
            sent += 1
        return sent

    def test_recorded_reports(self) -> None:
        sent = 0
        for report in sorted(REPORTS.glob("*-report.xml")):
            invoice = BROKEN / report.name.replace("-report.xml", ".xml")
            if invoice.exists():
                sent += self.assert_no_value_sent(invoice, report.read_bytes())
        self.assertEqual(sent, 8)

    def test_the_masked_value_was_really_there(self) -> None:
        # Guards the test above: KoSIT's raw message does contain invoice values.
        report = (REPORTS / "ubl-german-date-format-report.xml").read_bytes()
        raw = " ".join(f.kosit_message for f in errors(report))
        self.assertIn("04.04.2016", raw)
        self.assertIn("04.04.2016", invoice_values(BROKEN / "ubl-german-date-format.xml"))

    @unittest.skipUnless(docker_available(), "Docker is not available")
    def test_every_broken_file_now(self) -> None:
        reports = broken_reports()
        self.assertEqual(len(reports), len(list(BROKEN.glob("*.xml"))))
        sent = sum(self.assert_no_value_sent(BROKEN / f"{case_id}.xml", raw) for case_id, raw in reports.items())
        self.assertGreater(sent, len(reports))


if __name__ == "__main__":
    unittest.main()

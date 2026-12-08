"""Rule id → VAT relevance (backend/nocap/rule_map.json, PROBLEM.md point 4).

The method (docs/DECISIONS.md, 2026-11-28, "VAT-relevant only when the official table says so") is
written down here as tests, so the data file cannot quietly drift from it:
- vat_relevant: a failure of the rule necessarily means a business term that the KoSIT/FeRD table
  (L-19) assigns to an unconditional mandatory VAT detail is missing or inconsistent.
- other_business_rule: only with an explicit official example (L-13: BT-10), or an EN 16931 core
  rule whose terms are all absent from the table (L-18 speaks of core rules only).
- unclassified: everything else, with the reason written down. Unknown rules are unclassified too.

Offline tests check the data file against itself, the broken files and the saved reports. The
Docker tests read the rule texts from inside the pinned validator image and run KoSIT for real.
"""

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

from test_kosit import docker_available  # noqa: E402

from nocap import kosit  # noqa: E402
from nocap.kosit import IMAGE, parse_report  # noqa: E402

MAP = json.loads((ROOT / "backend" / "nocap" / "rule_map.json").read_text(encoding="utf-8"))
RULES: dict[str, Any] = MAP["rules"]
ROWS: dict[str, Any] = MAP["rows"]
GROUPS: dict[str, Any] = {k: v for k, v in MAP["groups"].items() if k != "about"}
CASES = json.loads((ROOT / "data" / "broken" / "cases.json").read_text(encoding="utf-8"))["cases"]
REPORTS = ROOT / "tests" / "fixtures" / "kosit-reports"
FORMAT_CODES = re.compile(r"^(cvc-|generic-error$)")

# What each broken file must come out as. Written by hand from the mapping above, so a change in
# the data file that moves a whole invoice into another result type is visible in review.
EXPECTED_REASON = {
    "ubl-no-buyer-reference": "other_rule_error_only",
    "ubl-no-invoice-number": "format_error",
    "ubl-german-date-format": "format_error",
    "ubl-no-payable-amount": "format_error",
    "ubl-amount-without-currency": "format_error",
    "ubl-exempt-without-reason": "unclassified_rule_error",
    "ubl-reverse-charge-without-buyer-vat-id": "unclassified_rule_error",
    "ubl-not-subject-to-vat-with-seller-vat-id": "unclassified_rule_error",
    "ubl-intra-community-without-buyer-vat-id": "unclassified_rule_error",
    "cii-intra-community-without-buyer-vat-id": "unclassified_rule_error",
    "cii-not-subject-to-vat-with-seller-vat-id": "unclassified_rule_error",
    "cii-reverse-charge-without-buyer-vat-id": "unclassified_rule_error",
    "cii-exempt-without-reason": "unclassified_rule_error",
    "ubl-unknown-invoice-type": "unclassified_rule_error",
    "ubl-unknown-currency": "vat_relevant_rule_error",
    "ubl-no-seller-city": "vat_relevant_rule_error",
    "ubl-no-seller-email": "unclassified_rule_error",
    "ubl-no-seller-vat-id": "vat_relevant_rule_error",
    "ubl-no-payment-instructions": "unclassified_rule_error",
    "ubl-line-total-mismatch": "vat_relevant_rule_error",
    "ubl-wrong-vat-amount": "vat_relevant_rule_error",
    "ubl-vat-id-without-country-code": "unclassified_rule_error",
    "ubl-wrong-net-total": "vat_relevant_rule_error",
    "ubl-exemption-reason-on-standard-rate": "unclassified_rule_error",
    "ubl-malformed-skonto": "unclassified_rule_error",
    "ubl-no-buyer-city": "vat_relevant_rule_error",
    "ubl-negative-item-price": "unclassified_rule_error",
    "ubl-invoice-period-end-before-start": "unclassified_rule_error",
    "ubl-buyer-country-three-letters": "unclassified_rule_error",
    "ubl-truncated": "format_error",
    "cii-no-buyer-reference": "other_rule_error_only",
    "cii-iso-date-format": "unclassified_rule_error",
    "cii-unknown-currency": "vat_relevant_rule_error",
    "cii-no-seller-vat-id": "vat_relevant_rule_error",
    "cii-grand-total-mismatch": "vat_relevant_rule_error",
    "cii-no-seller-postcode": "vat_relevant_rule_error",
    "cii-wrong-vat-rate": "vat_relevant_rule_error",
    "cii-no-buyer-postcode": "vat_relevant_rule_error",
    "cii-line-period-end-before-start": "unclassified_rule_error",
    "cii-seller-e-address-without-scheme": "unclassified_rule_error",
    "zugferd-en16931-unknown-payment-means-code": "unclassified_rule_error",
    "zugferd-en16931-line-period-end-before-start": "unclassified_rule_error",
    "zugferd-en16931-reverse-charge-without-buyer-vat-id": "unclassified_rule_error",
    "zugferd-en16931-not-subject-to-vat-with-seller-vat-id": "unclassified_rule_error",
    "zugferd-en16931-intra-community-without-buyer-vat-id": "unclassified_rule_error",
    "zugferd-en16931-zero-rated-line-with-vat-rate": "unclassified_rule_error",
    "ubl-zero-rated-line-with-vat-rate": "unclassified_rule_error",
    "cii-zero-rated-line-with-vat-rate": "unclassified_rule_error",
    "ubl-line-amount-with-three-decimals": "unclassified_rule_error",
    "ubl-line-with-two-notes": "unclassified_rule_error",
    "ubl-extension-subline-without-vat": "unclassified_rule_error",
    "ubl-no-seller-name": "unclassified_rule_error",
    "ubl-no-buyer-name": "unclassified_rule_error",
    "cii-line-amount-with-three-decimals": "unclassified_rule_error",
    "cii-seller-with-two-contacts": "unclassified_rule_error",
    "zugferd-en16931-line-amount-with-three-decimals": "unclassified_rule_error",
    "zugferd-en16931-seller-with-two-contacts": "unclassified_rule_error",
    "not-an-invoice": "unknown_document_type",
}


def in_table(term: str) -> list[str]:
    """Table rows that list this business term, directly or through its group."""
    return [rid for rid, row in ROWS.items() if term in row["terms"] or GROUPS.get(term) in row["terms"]]


class MethodTest(unittest.TestCase):
    def test_every_entry_is_complete(self) -> None:
        for rule_id, e in RULES.items():
            with self.subTest(rule_id):
                self.assertIn(e["layer"], {"en16931", "en16931_syntax", "xrechnung"})
                self.assertIn(e["category"], {"vat_relevant", "other_business_rule", "unclassified"})
                self.assertGreater(len(e["reason"]), 20)
                for term in e["rule_terms"]:
                    self.assertRegex(term, r"^B[TG]-\d+$")

    def test_vat_relevant_needs_an_unconditional_table_row_for_what_the_failure_breaks(self) -> None:
        for rule_id, e in RULES.items():
            if e["category"] != "vat_relevant":
                continue
            with self.subTest(rule_id):
                self.assertEqual(e["category_source"], "L-19")
                self.assertTrue(e["affects"], "say which mandatory detail a failure breaks")
                for term, row_id in e["affects"].items():
                    self.assertIn(term, e["rule_terms"], "can only affect a term the rule itself names")
                    self.assertIn(row_id, in_table(term), f"{term} is not on row {row_id}")
                    self.assertFalse(ROWS[row_id]["conditional"], f"{row_id} applies only in some cases")

    def test_other_business_rule_needs_an_explicit_source(self) -> None:
        for rule_id, e in RULES.items():
            if e["category"] != "other_business_rule":
                continue
            with self.subTest(rule_id):
                self.assertEqual(e["affects"], {})
                if e["category_source"] == "L-13":
                    # The BMF example names exactly this business term and nothing else.
                    self.assertEqual(e["rule_terms"], ["BT-10"])
                else:
                    self.assertEqual(e["category_source"], "L-18")
                    self.assertEqual(e["layer"], "en16931", "L-18 (BMF 2026 Rn. 23) covers core rules only")
                    self.assertTrue(e["rule_terms"])
                    self.assertEqual([t for t in e["rule_terms"] if in_table(t)], [])

    def test_unclassified_has_no_source_and_claims_nothing(self) -> None:
        for rule_id, e in RULES.items():
            if e["category"] == "unclassified":
                with self.subTest(rule_id):
                    self.assertIsNone(e["category_source"])
                    self.assertEqual(e["affects"], {})

    def test_sources_are_facts_in_problem_md(self) -> None:
        problem = (ROOT / "docs" / "PROBLEM.md").read_text(encoding="utf-8")
        for source in {e["category_source"] for e in RULES.values()} - {None} | {MAP["table"]["problem_md"]}:
            with self.subTest(source):
                self.assertIn(f"| {source} |", problem)

    def test_layer_matches_the_rule_id(self) -> None:
        for rule_id, e in RULES.items():
            with self.subTest(rule_id):
                if rule_id.startswith(("BR-DE-", "BR-DEX-", "PEPPOL-")):
                    self.assertEqual(e["layer"], "xrechnung")
                elif rule_id.startswith(("CII-", "UBL-")):
                    self.assertEqual(e["layer"], "en16931_syntax")
                else:
                    self.assertEqual(e["layer"], "en16931")


class PinTest(unittest.TestCase):
    """The mapping was read against one validator configuration and one table version."""

    def test_mapping_was_made_for_the_pinned_validator(self) -> None:
        # Fails on every configuration bump (e.g. XRechnung 4.0): re-read each rule, then update.
        self.assertEqual(MAP["validator"]["image"], IMAGE)
        dockerfile = (ROOT / "validator" / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn(f"--checksum=sha256:{MAP['validator']['configuration_zip_sha256']}", dockerfile)

    def test_table_version_is_recorded(self) -> None:
        t = MAP["table"]
        self.assertEqual((t["stand"], t["standard"]), ("2025-07-25", "EN 16931-1:2019"))
        self.assertRegex(t["sha256"], r"^[0-9a-f]{64}$")


class CoverageTest(unittest.TestCase):
    def test_every_business_rule_in_the_broken_files_is_mapped(self) -> None:
        rules = {r for case in CASES for r in case["expected"]["errors"] if not FORMAT_CODES.match(r)}
        self.assertEqual(sorted(rules - set(RULES)), [])

    def test_expected_reasons_cover_every_broken_file(self) -> None:
        self.assertEqual(sorted(EXPECTED_REASON), sorted(c["id"] for c in CASES))

    def test_unknown_rule_stays_unclassified(self) -> None:
        self.assertEqual(kosit._category("business_rules", "error", "BR-XX-999"), ("unclassified", None))
        self.assertEqual(kosit._category("business_rules", "warning", "BR-CO-10"), (None, None))
        self.assertEqual(kosit._category("schema", "error", "BR-DE-15"), ("format", "L-12"))


class SavedReportTest(unittest.TestCase):
    """Real reports written by the pinned validator (tests/fixtures/kosit-reports)."""

    def test_rule_terms_match_what_kosit_says(self) -> None:
        for path in sorted(REPORTS.glob("*-report.xml")):
            for f in parse_report(path.read_bytes()).findings:
                if f.rule_id in RULES:
                    with self.subTest(f"{path.name} {f.rule_id}"):
                        self.assertLessEqual(set(f.business_terms), set(RULES[f.rule_id]["rule_terms"]))

    def test_saved_reports_get_the_expected_reason(self) -> None:
        for case_id, reason in EXPECTED_REASON.items():
            path = REPORTS / f"{case_id}-report.xml"
            if path.exists():
                with self.subTest(case_id):
                    self.assertEqual(parse_report(path.read_bytes()).invalid_reason, reason)

    def test_tolerated_br_co_16_stays_unclassified_and_green_rules_unchanged(self) -> None:
        r = parse_report((REPORTS / "05.01a-INVOICE_ubl-report.xml").read_bytes())
        self.assertEqual((r.findings[0].rule_id, r.findings[0].category), ("BR-CO-16", "unclassified"))
        self.assertEqual((r.outcome, r.invalid_reason), ("valid_with_notes", None))


@unittest.skipUnless(docker_available(), "Docker is not available")
class PinnedConfigurationTest(unittest.TestCase):
    """Read every mapped rule's text from the configuration inside the pinned image."""

    _tmp: tempfile.TemporaryDirectory[str]
    texts: dict[str, dict[str, set[str]]]  # rule id → xsl file name → rule texts

    @classmethod
    def setUpClass(cls) -> None:
        subprocess.run(
            ["docker", "build", "-q", "-t", IMAGE, str(ROOT / "validator")],
            check=True,
            capture_output=True,
            timeout=600,
        )
        cls._tmp = tempfile.TemporaryDirectory()
        name = subprocess.run(["docker", "create", IMAGE], check=True, capture_output=True, text=True).stdout.strip()
        try:
            subprocess.run(
                ["docker", "cp", f"{name}:/opt/kosit/config/resources", cls._tmp.name],
                check=True,
                capture_output=True,
            )
        finally:
            subprocess.run(["docker", "rm", name], capture_output=True)
        cls.texts = {}
        for xsl in Path(cls._tmp.name).rglob("*.xsl"):
            source = xsl.read_text(encoding="utf-8")
            for m in re.finditer(r"<svrl:text>\s*\[([A-Za-z0-9-]+)\](.*?)</svrl:text>", source, re.DOTALL):
                cls.texts.setdefault(m.group(1), {}).setdefault(xsl.name, set()).add(" ".join(m.group(2).split()))

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_every_mapped_rule_exists_in_the_pinned_configuration(self) -> None:
        self.assertEqual(sorted(set(RULES) - set(self.texts)), [])

    def test_layer_is_the_schematron_that_defines_the_rule(self) -> None:
        for rule_id, e in RULES.items():
            with self.subTest(rule_id):
                files = set(self.texts[rule_id])
                prefix = "XRechnung-" if e["layer"] == "xrechnung" else "EN16931-"
                self.assertTrue(files and all(f.startswith(prefix) for f in files), files)

    def test_rule_terms_are_exactly_the_terms_the_rule_texts_name(self) -> None:
        for rule_id, e in RULES.items():
            with self.subTest(rule_id):
                named: list[str] = []
                for texts in self.texts[rule_id].values():
                    for text in sorted(texts):
                        named += [t for t in kosit._business_terms(text) if t not in named]
                self.assertEqual(sorted(named), sorted(e["rule_terms"]))

    def test_br_de_cvd_only_fires_on_cvd_and_br_cl_13_has_no_cvd_scheme(self) -> None:
        # docs/EVAL.md: every CVD invoice carries BR-CL-13, so no single-rule BR-DE-CVD file exists.
        resources = Path(self._tmp.name)
        for xsl in sorted(resources.rglob("XRechnung-*-validation.xsl")):
            with self.subTest(xsl.name):
                source = xsl.read_text(encoding="utf-8")
                gated = []
                for template in source.split("<xsl:template ")[1:]:
                    ids = re.findall(r'id="(BR-DE-CVD-[\w-]+)"', template)
                    if not ids:
                        continue
                    contexts = re.findall(r'<xsl:attribute name="context">([^<]*)</xsl:attribute>', template)
                    self.assertTrue(contexts and all("$isCVD" in c for c in contexts), (ids, contexts))
                    gated += ids
                in_file = {r for r, files in self.texts.items() if r.startswith("BR-DE-CVD-") and xsl.name in files}
                self.assertEqual(len(in_file), 7)
                self.assertEqual(set(gated), in_file)
        for xsl in sorted(resources.rglob("EN16931-*-validation.xsl")):
            with self.subTest(xsl.name):
                template = next(
                    t for t in xsl.read_text(encoding="utf-8").split("<xsl:template ") if 'id="BR-CL-13"' in t
                )
                codes = re.search(r"contains\(' (AA AB [A-Z0-9 ]+) '", template)
                assert codes is not None
                self.assertIn("ZZZ", codes.group(1).split())
                self.assertNotIn("CVD", codes.group(1).split())

    def test_br_dex_only_fires_on_the_extension_id_the_broken_readme_quotes(self) -> None:
        # data/broken/README.md says no standard XRechnung ever gets a BR-DEX error (P2-127). The
        # schematron builds the id with concat() and a version variable, so rebuild it from those.
        xsl = next(Path(self._tmp.name).rglob("XRechnung-UBL-validation.xsl"))
        source = xsl.read_text(encoding="utf-8")
        version = re.search(r"<xsl:variable name=\"XR-MAJOR-MINOR-VERSION\" select=\"'([^']+)'\"/>", source)
        gate = re.search(
            r"<xsl:variable name=\"isExtension\" select=\"exists\(/ubl:Invoice/cbc:CustomizationID"
            r"\[text\(\) = concat\((.*?)\) \]",
            source,
        )
        assert version is not None and gate is not None
        parts = [p.strip() for p in gate.group(1).split(",")]
        extension_id = "".join(version.group(1) if p == "$XR-MAJOR-MINOR-VERSION" else p.strip("'") for p in parts)
        self.assertTrue(extension_id.endswith("#conformant#urn:xeinkauf.de:kosit:extension:xrechnung_3.0"))
        readme = (ROOT / "data" / "broken" / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"BT-24 = `{extension_id}`", readme)
        built = (ROOT / "data" / "broken" / "ubl-extension-subline-without-vat.xml").read_text(encoding="utf-8")
        self.assertIn(f"<cbc:CustomizationID>{extension_id}</cbc:CustomizationID>", built)
        # Every template that can report a BR-DEX rule only matches when $isExtension holds.
        gated = []
        for template in source.split("<xsl:template ")[1:]:
            ids = re.findall(r'id="(BR-DEX-\d+)"', template)
            if not ids:
                continue
            contexts = re.findall(r'<xsl:attribute name="context">([^<]*)</xsl:attribute>', template)
            self.assertTrue(contexts and all("$isExtension" in c for c in contexts), (ids, contexts))
            gated += ids
        in_ubl = {r for r, files in self.texts.items() if r.startswith("BR-DEX-") and xsl.name in files}
        self.assertIn("BR-DEX-03", in_ubl)
        self.assertEqual(set(gated), in_ubl)

    def test_br_b_only_fails_on_vat_category_b(self) -> None:
        # docs/EVAL.md: "Split payment" is code B in the pinned schematron, BR-B-01 compares with 'IT'.
        # Each assertion is `not(<breaks> or not(<B is used>))`, so it can only fail when B is used.
        code_b = {"UBL": "//cac:ClassifiedTaxCategory/cbc:ID = 'B'", "CII": "//ram:CategoryCode ='B'"}
        for syntax, b in code_b.items():
            source = next(Path(self._tmp.name).rglob(f"EN16931-{syntax}-validation.xsl")).read_text(encoding="utf-8")
            for rule_id in ("BR-B-01", "BR-B-02"):
                with self.subTest(f"{syntax} {rule_id}"):
                    end = source.index(f'id="{rule_id}"')
                    test = re.findall(r'<xsl:if test="([^"]*)"', source[:end])[-1]
                    self.assertTrue(test.startswith("not(") and test.endswith(")))"), test)
                    guard = test.rsplit(" or (not(", 1)[1]
                    self.assertIn(b, guard)
                    self.assertEqual(set(re.findall(r"= ?'(\w+)'", guard)), {"B"})
                    self.assertEqual("'IT'" in test, rule_id == "BR-B-01")

"""Keeps docs/EVAL.md "What the eval does not cover" equal to the data it counts.

The numbers come from three files, no Docker:
- backend/nocap/rule_texts.json: every rule of the pinned XRechnung configuration with its official
  text and flag (tests/test_rule_texts.py keeps it equal to the validator image);
- data/eval/references.json: the eval cases;
- data/broken/cases.json: the rule ids each broken file must fail with.

An error-level rule is one with a `fatal` text (KoSIT reports `fatal` as an error; there is no
`error` flag in the configuration today, but it would count too). A rule whose flag differs by syntax
(BR-51) counts once, as error-level. A family is the rule id up to its number: BR-DE-15 -> BR-DE,
BR-DE-CVD-06-a -> BR-DE-CVD, PEPPOL-EN16931-R054 -> PEPPOL-EN16931.
"""

import json
import re
import sys
import unittest
from collections import Counter
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from test_samples import TOLERATED_ERRORS  # noqa: E402  (pinned against the real validator there)

DOC = ROOT / "docs" / "EVAL.md"
RULE_TEXTS = ROOT / "backend" / "nocap" / "rule_texts.json"
REFERENCES = ROOT / "data" / "eval" / "references.json"
TEMPLATES = ROOT / "data" / "eval" / "templates.json"
BROKEN = ROOT / "data" / "broken" / "cases.json"
BROKEN_README = ROOT / "data" / "broken" / "README.md"
DATA = ROOT / "data"

SECTION = "### What the eval does not cover"
ERROR_FLAGS = ("fatal", "error")
FAMILY = re.compile(r"^(.+?)-R?\d")
TOP = 5
# The VAT category code (BT-151, BT-95, BT-102, BT-118) in UBL and in CII.
UBL_VAT_CATEGORY = re.compile(r"<cac:(?:Classified)?TaxCategory>\s*<cbc:ID[^>]*>\s*(\w+)\s*</cbc:ID>")
CII_VAT_CATEGORY = re.compile(r"<ram:CategoryCode>\s*(\w+)\s*</ram:CategoryCode>")


@cache
def _load(path: Path) -> dict[str, object]:
    data = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def rules() -> dict[str, dict[str, object]]:
    found = _load(RULE_TEXTS)["rules"]
    assert isinstance(found, dict)
    return found


def texts(rule: dict[str, object]) -> list[dict[str, str]]:
    found = rule["texts"]
    assert isinstance(found, list)
    return found


def flags(rule: dict[str, object]) -> set[str]:
    return {t["flag"] for t in texts(rule)}


@cache
def error_rules() -> frozenset[str]:
    return frozenset({rule_id for rule_id, rule in rules().items() if flags(rule) & set(ERROR_FLAGS)})


@cache
def vat_category_codes() -> frozenset[str]:
    """Every VAT category code used by an XML file in data/ (UBL and CII)."""
    codes: set[str] = set()
    for path in DATA.rglob("*.xml"):
        text = path.read_text(encoding="utf-8", errors="replace")
        codes |= set(UBL_VAT_CATEGORY.findall(text)) | set(CII_VAT_CATEGORY.findall(text))
    return frozenset(codes)


def eval_inputs() -> list[str]:
    """The rule id of every eval case's input, one per case (a rule can be two cases)."""
    cases = _load(REFERENCES)["cases"]
    assert isinstance(cases, list)
    return [c["input"]["rule_id"] for c in cases]


def broken_rule_ids() -> set[str]:
    cases = _load(BROKEN)["cases"]
    assert isinstance(cases, list)
    return {e for c in cases for e in c["expected"].get("errors", [])}


def family(rule_id: str) -> str:
    match = FAMILY.match(rule_id)
    assert match is not None, rule_id
    return match.group(1)


def uncovered_families() -> list[tuple[str, int]]:
    """Families with error-level rules and no eval case, most rules first (ties by name)."""
    covered = {family(r) for r in set(eval_inputs()) & error_rules()}
    sizes = Counter(family(r) for r in error_rules())
    return sorted(((f, n) for f, n in sizes.items() if f not in covered), key=lambda fn: (-fn[1], fn[0]))


def first_text(family_name: str) -> tuple[str, str]:
    """The lowest error-level rule id of a family and its official text."""
    rule_id = min((r for r in error_rules() if family(r) == family_name), key=_natural)
    return rule_id, next(t["text"] for t in texts(rules()[rule_id]) if t["flag"] in ERROR_FLAGS)


def _natural(rule_id: str) -> list[object]:
    return [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", rule_id)]


NO_FILE_HEADER = "| Family | Rule texts only about | Why no file | Pinned by |"


def no_file_rows() -> dict[str, tuple[str, str, str]]:
    """EVAL.md's table of why each family without a case has no file: family -> (about, why, pinned by)."""
    table = section().split(NO_FILE_HEADER + "\n")[1].split("\n\n")[0]
    rows = {}
    for line in table.splitlines()[1:]:  # skip the |---| line
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        rows[cells[0]] = (cells[1], cells[2], cells[3])
    return rows


def flat_section() -> str:
    return " ".join(section().split())


def section() -> str:
    text = DOC.read_text(encoding="utf-8")
    start = text.index(SECTION)
    end = text.find("\n### ", start + len(SECTION))
    return text[start : end if end != -1 else len(text)]


class EvalScopeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.doc = section()
        self.errors = error_rules()
        self.inputs = eval_inputs()

    def test_error_level_rule_count(self) -> None:
        others = len(rules()) - len(self.errors)
        self.assertIn(f"**{len(self.errors)}** rules", self.doc)
        self.assertIn(f"other {others:,} rules", self.doc)

    def test_every_error_level_rule_has_a_text(self) -> None:
        with_text = {r for r in self.errors if any(t["text"] for t in texts(rules()[r]))}
        self.assertEqual(with_text, self.errors)
        self.assertIn(f"**{len(with_text)} of {len(self.errors)}** have an official text", self.doc)

    def test_eval_coverage(self) -> None:
        rule_inputs = [r for r in self.inputs if r in rules()]
        not_rules = [r for r in self.inputs if r not in rules()]
        distinct = set(rule_inputs)
        # Every eval rule is error-level: the eval only has errors, never a warning.
        self.assertLessEqual(distinct, self.errors)
        share = round(100 * len(distinct) / len(self.errors))
        self.assertIn(f"**{len(distinct)} of {len(self.errors)}** ({share} %)", self.doc)
        self.assertIn(f"the {len(self.inputs)} cases are {len(rule_inputs)} rule inputs", self.doc)
        self.assertIn(f"plus the {len(not_rules)} schema/XML inputs", self.doc)
        twice = sorted(r for r, n in Counter(rule_inputs).items() if n > 1)
        self.assertIn(f"({', '.join(twice)} twice", self.doc)

    def test_broken_files_share(self) -> None:
        from_broken = set(self.inputs) & self.errors & broken_rule_ids()
        elsewhere = sorted(set(self.inputs) & self.errors - broken_rule_ids(), key=_natural)
        self.assertIn(f"data/broken alone triggers {len(from_broken)} of them", self.doc)
        self.assertIn(f"the other {len(elsewhere)} ({', '.join(elsewhere)})", self.doc)

    def test_broken_files_beyond_the_eval(self) -> None:
        # data/broken is the test data; the eval is the part of it with a checked reference.
        broken = broken_rule_ids() & self.errors
        beyond = sorted(broken - set(self.inputs), key=_natural)
        in_eval = len(broken) - len(beyond)
        share = f"**{len(broken)} of {len(self.errors)}** error-level rules are triggered by data/broken"
        self.assertIn(share, self.doc)
        if beyond:
            self.assertIn(f"The {len(beyond)} beyond the eval's {in_eval} are {', '.join(beyond)}", self.doc)
        else:
            self.assertIn(f"Every one of these {in_eval} has an eval case", self.doc)
        core = [r for r in broken if family(r) == "BR"]
        size = sum(1 for r in self.errors if family(r) == "BR")
        flat = " ".join(self.doc.split())
        self.assertIn(f"data/broken now has a file for {len(core)} of its {size} rules", flat)

    def test_family_counts(self) -> None:
        families = {family(r) for r in self.errors}
        covered = {family(r) for r in set(self.inputs) & self.errors}
        self.assertIn(f"{len(families)} families have error-level rules, {len(covered)} have a case", self.doc)

    def test_top_uncovered_families_table(self) -> None:
        rows = []
        for name, size in uncovered_families()[:TOP]:
            _rule_id, text = first_text(name)
            rows.append(f"| {name} | {size} | {text} |")
        self.assertIn("\n".join(rows), self.doc)

    def test_family_pattern(self) -> None:
        self.assertEqual(family("BR-01"), "BR")
        self.assertEqual(family("BR-DE-23-a"), "BR-DE")
        self.assertEqual(family("BR-DE-CVD-06-a"), "BR-DE-CVD")
        self.assertEqual(family("PEPPOL-EN16931-R054"), "PEPPOL-EN16931")
        self.assertEqual(family("CII-SR-009"), "CII-SR")


class WrittenCoverageTest(unittest.TestCase):
    """EVAL.md "Baseline": how many error-level rules get a written explanation with the API off
    (nocap.written: only ticked business-rule cases, see `checked` in references.json)."""

    def test_written_coverage_line(self) -> None:
        data = _load(REFERENCES)
        cases, checked = data["cases"], data["checked"]
        assert isinstance(cases, list) and isinstance(checked, list)
        business = [c for c in cases if c["input"]["step"] == "business_rules"]
        now = {c["input"]["rule_id"] for c in business if c["id"] in checked} & error_rules()
        most = {c["input"]["rule_id"] for c in business} & error_rules()
        twice = sorted(r for r, n in Counter(c["input"]["rule_id"] for c in business).items() if n > 1)
        total = len(error_rules())
        text = " ".join(DOC.read_text(encoding="utf-8").split())
        self.assertIn(f"**{len(now)} of {total}** error-level rules get a written explanation today", text)
        self.assertIn(f"({len([i for i in checked if not i.startswith('template:')])} cases ticked)", text)
        self.assertIn(f"at most **{len(most)} of {total}** once all {len(business)} business-rule cases", text)
        self.assertIn(f"({', '.join(twice)} is two cases)", text)
        self.assertIn(f"The {len(cases) - len(business)} schema/XML cases are never shown", text)
        templates = _load(TEMPLATES)["templates"]
        assert isinstance(templates, list)
        ticked_templates = sum(t["id"] in checked for t in templates)
        self.assertIn(f"({len(templates)} templates, {ticked_templates} ticked)", text)


class TestSetLineTest(unittest.TestCase):
    """EVAL.md "Test set": which broken XML files feed the eval, counted from cases.json (one case per
    XML file, a ZUGFeRD PDF carries the same XML) and the `sources` of references.json. It went stale
    once (P2-101: "35 of the 37" while the data said 36 of 40)."""

    def setUp(self) -> None:
        self.text = " ".join(DOC.read_text(encoding="utf-8").split())
        broken = _load(BROKEN)["cases"]
        refs = _load(REFERENCES)["cases"]
        assert isinstance(broken, list) and isinstance(refs, list)
        self.broken = broken
        self.refs = refs
        self.ids = {c["id"] for c in broken}
        self.sources = {s for c in refs for s in c["sources"]}

    def test_one_case_per_broken_xml_file(self) -> None:
        on_disk = {p.stem for p in BROKEN.parent.glob("*.xml")}
        self.assertEqual(on_disk, self.ids)

    def test_broken_files_in_the_eval(self) -> None:
        in_eval = self.ids & self.sources
        inputs = [c for c in self.refs if set(c["sources"]) & self.ids]
        self.assertIn(
            f"{len(in_eval)} of the {len(self.ids)} broken XML files in [`data/broken`](../data/broken)"
            f" → {len(inputs)} inputs",
            self.text,
        )

    def test_broken_files_left_out(self) -> None:
        left_out = [c for c in self.broken if c["id"] not in self.sources]
        no_error = sorted(c["id"] for c in left_out if not c["expected"].get("errors"))
        with_errors = [c for c in left_out if c["expected"].get("errors")]
        schema = [c for c in with_errors if not set(c["expected"]["errors"]) & set(rules())]
        rule_files = [c for c in with_errors if c not in schema]
        # The sentence names the one rule file left out by its wording; a new one needs a new sentence.
        self.assertEqual(
            [(c["id"], c["expected"]["errors"]) for c in rule_files], [("cii-exempt-without-reason", ["BR-E-10"])]
        )
        named = " and ".join(f"`{i}`" for i in no_error)
        self.assertIn(
            f"of the other {len(left_out)}, {named} has no error and {len(with_errors)} are not in the eval"
            f" ({len(schema)} schema codes and the CII BR-E-10 wording",
            self.text,
        )

    def test_official_samples_line(self) -> None:
        official = [c for c in self.refs if not set(c["sources"]) & self.ids]
        self.assertTrue(all(c["input"]["tolerated"] for c in official))
        self.assertIn(
            f"the {len({s for c in official for s in c['sources']})} official KoSIT samples with errors"
            f" KoSIT tolerates → {len(official)} inputs",
            self.text,
        )
        self.assertIn(f"**{len(self.refs)} cases**", self.text)


class NoFileTableTest(unittest.TestCase):
    """EVAL.md gives every family without a case one row: what its rule texts are about, why there is
    no file, and the test that pins both. The rows below check each fact; this checks the table."""

    def test_one_row_per_family_without_a_case_and_no_file_planned(self) -> None:
        self.assertEqual(list(no_file_rows()), [f for f, _ in uncovered_families()[:TOP]])
        self.assertIn(
            "All five stay in this table. No file is planned for BR-AF, BR-AG, BR-G or BR-B; for BR-DE-CVD a"
            " measurement is queued (its row).",
            flat_section(),
        )

    def test_every_named_test_exists(self) -> None:
        rule_map = (ROOT / "tests" / "test_rule_map.py").read_text(encoding="utf-8")
        for family_name, (_, _, pinned) in no_file_rows().items():
            for name in (n.strip().strip("`") for n in pinned.split(",")):
                with self.subTest(family_name, test=name):
                    if name.startswith("test_"):
                        self.assertIn(f"    def {name}(self)", rule_map)
                    else:
                        self.assertTrue(isinstance(globals().get(name), type), name)


class NoSampleForAFamilyTest(unittest.TestCase):
    """EVAL.md says BR-AF and BR-AG stay without a case: no XML in data/ uses their VAT category
    (L for IGIC, M for IPSI in the pinned KoSIT schematron), so no official file can be broken
    with one changed value. The broken README's category names must be the rule texts' own."""

    def test_no_sample_uses_igic_or_ipsi(self) -> None:
        codes = vat_category_codes()
        self.assertTrue(codes, "no VAT category code found in data/")
        self.assertFalse(codes & {"L", "M"})
        self.assertIn(
            f"The VAT category codes in data/samples and data/broken are {', '.join(sorted(codes))}, so for BR-AF"
            " and BR-AG there is no official file in which one changed value could break them.",
            flat_section(),
        )
        rows = no_file_rows()
        self.assertEqual(rows["BR-AF"][1], "No XML in data/ uses L.")
        self.assertEqual(rows["BR-AG"][1], "No XML in data/ uses M.")

    def test_the_families_are_about_igic_and_ipsi(self) -> None:
        for name, category in (("BR-AF", "IGIC"), ("BR-AG", "IPSI")):
            ids = [r for r in error_rules() if family(r) == name]
            self.assertTrue(ids)
            for rule_id in ids:
                self.assertTrue(all(f'"{category}"' in t["text"] for t in texts(rules()[rule_id])), rule_id)
        rows = no_file_rows()
        self.assertEqual(rows["BR-AF"][0], 'VAT category "IGIC" (code L)')
        self.assertEqual(rows["BR-AG"][0], 'VAT category "IPSI" (code M)')

    def test_readme_category_names_are_in_the_rule_texts(self) -> None:
        table = BROKEN_README.read_text(encoding="utf-8").split("## VAT categories with a broken file")[1]
        names = re.findall(r"^\| [A-Z]{1,2}, ([^|]+?) \|", table.split("\n## ")[0], re.MULTILINE)
        self.assertEqual(len(names), 9)
        all_texts = " ".join(t["text"].lower() for rule in rules().values() for t in texts(rule))
        for name in names:
            self.assertTrue(name.lower() in all_texts, f"not in any rule text: {name}")


class NoSampleForExportTest(unittest.TestCase):
    """EVAL.md says BR-G stays without a case: its rule texts are about "Export outside the EU" (code G
    in the pinned KoSIT schematron) and no XML in data/ uses G."""

    def test_no_sample_uses_export_outside_the_eu(self) -> None:
        codes = vat_category_codes()
        self.assertTrue(codes, "no VAT category code found in data/")
        self.assertNotIn("G", codes)

    def test_problem_md_has_no_export_fact(self) -> None:
        # "export" alone is the accountant export (L-14); these words would mean exports outside the EU.
        text = (ROOT / "docs" / "PROBLEM.md").read_text(encoding="utf-8").lower()
        for word in ("outside the eu", "ausfuhr", "drittland", "third countr"):
            self.assertNotIn(word, text)

    def test_every_br_g_rule_is_about_export_outside_the_eu(self) -> None:
        ids = [r for r in error_rules() if family(r) == "BR-G"]
        self.assertEqual(len(ids), 10)
        for rule_id in ids:
            self.assertTrue(all('"Export outside the EU"' in t["text"] for t in texts(rules()[rule_id])), rule_id)
        about, why, _ = no_file_rows()["BR-G"]
        self.assertEqual(
            about,
            "VAT category \"Export outside the EU\" (code G: `cbc:ID` = 'G' in UBL, `ram:CategoryCode` = 'G' in CII)",
        )
        self.assertEqual(
            why, "No XML in data/ uses G; [PROBLEM.md](PROBLEM.md) has no fact on who receives such invoices."
        )


class NoSampleForSplitPaymentTest(unittest.TestCase):
    """EVAL.md says BR-B stays without a case: its rule texts are about "Split payment" (code B in the
    pinned KoSIT schematron, checked in tests/test_rule_map.py with Docker) and no XML in data/ uses B."""

    def test_no_sample_uses_split_payment(self) -> None:
        codes = vat_category_codes()
        self.assertTrue(codes, "no VAT category code found in data/")
        self.assertNotIn("B", codes)

    def test_problem_md_has_no_split_payment_fact(self) -> None:
        text = (ROOT / "docs" / "PROBLEM.md").read_text(encoding="utf-8").lower()
        for word in ("split payment", "italian", "italy", "italien"):
            self.assertNotIn(word, text)

    def test_every_br_b_rule_is_about_split_payment(self) -> None:
        ids = sorted(r for r in error_rules() if family(r) == "BR-B")
        self.assertEqual(ids, ["BR-B-01", "BR-B-02"])
        # The official texts mix curly and straight quotes around the name, so match the words only.
        for rule_id in ids:
            self.assertTrue(all("Split payment" in t["text"] for t in texts(rules()[rule_id])), rule_id)
        self.assertTrue(all("domestic Italian invoice" in t["text"] for t in texts(rules()["BR-B-01"])))
        about, why, _ = no_file_rows()["BR-B"]
        self.assertTrue(about.startswith("VAT category \"Split payment\" (code B: `cbc:ID` = 'B' in UBL"), about)
        self.assertIn("`ram:CategoryCode` = 'B' in CII", about)
        self.assertIn(
            "BR-B-01: \"shall be a domestic Italian invoice\" and compares the country codes with 'IT'", about
        )
        self.assertEqual(
            why, "No XML in data/ uses B; [PROBLEM.md](PROBLEM.md) has no fact on who receives such invoices."
        )


class NoFileForCvdTest(unittest.TestCase):
    """EVAL.md says BR-DE-CVD has no case yet and BR-CL-13 no longer blocks one: every CVD invoice
    carries BR-CL-13, which both CVD scenarios lower, so it stays tolerated in a rejected copy
    (tests/test_tolerated_rules.py shows it with Docker). The schematron half (the $isCVD gate, no
    'CVD' in the BR-CL-13 list) is in tests/test_rule_map.py, it needs Docker."""

    CVD_ID = (
        "urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0"
        "#compliant#urn:xeinkauf.de:kosit:xrechnung:cvd_0.9"
    )
    SAMPLES = ("technical-cases/cvd/02.01a-cvd_INVOICE_ubl.xml", "technical-cases/cvd/02.01a-cvd_INVOICE_uncefact.xml")

    def test_seven_error_rules_and_one_asks_for_the_cvd_scheme(self) -> None:
        ids = [r for r in error_rules() if family(r) == "BR-DE-CVD"]
        self.assertEqual(len(ids), 7)
        self.assertTrue(all("'CVD'" in t["text"] for t in texts(rules()["BR-DE-CVD-03"])))
        self.assertTrue(all("UNTDID 7143" in t["text"] for t in texts(rules()["BR-CL-13"])))

    def test_both_official_cvd_samples_are_cvd_invoices_that_tolerate_br_cl_13(self) -> None:
        for name in self.SAMPLES:
            with self.subTest(name):
                self.assertEqual(TOLERATED_ERRORS[name], {"BR-CL-13"})
                xml = (DATA / "samples" / "xrechnung" / name).read_text(encoding="utf-8")
                self.assertIn(f">{self.CVD_ID}</", xml)
                self.assertIn('listID="CVD"', xml)

    def test_both_cvd_scenarios_lower_br_cl_13(self) -> None:
        scenarios = json.loads((ROOT / "backend" / "nocap" / "tolerated_rules.json").read_text(encoding="utf-8"))
        cvd = {name: rules for name, rules in scenarios["scenarios"].items() if " CVD " in name}
        self.assertEqual(len(cvd), 3)  # UBL Invoice, UBL CreditNote, CII
        self.assertTrue(all("BR-CL-13" in rules for rules in cvd.values()))
        self.assertEqual([n for n, rules in scenarios["scenarios"].items() if "BR-CL-13" in rules], list(cvd))

    def test_eval_md_quotes_the_id_and_says_no_file(self) -> None:
        about, why, _ = no_file_rows()["BR-DE-CVD"]
        self.assertEqual(about, "A CVD invoice: every rule is gated by `$isCVD` (BT-24 = the CVD id below)")
        self.assertEqual(
            why,
            "No file yet: BR-CL-13 no longer blocks one (it stays tolerated per scenario, below);"
            " a measurement is queued.",
        )
        text = flat_section()
        note = text[text.index("BR-DE-CVD: the CVD id is") : text.index("BR, the core")]
        self.assertIn(f"`{self.CVD_ID}`", note)
        self.assertIn("So both official CVD samples (02.01a, UBL and CII) are accepted with BR-CL-13 as a", note)
        self.assertIn("Both CVD scenarios in the pinned scenarios.xml lower BR-CL-13", note)
        self.assertIn("stays marked tolerated when KoSIT rejects the copy", note)


if __name__ == "__main__":
    unittest.main()

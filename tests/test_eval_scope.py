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
import unittest
from collections import Counter
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "EVAL.md"
RULE_TEXTS = ROOT / "backend" / "nocap" / "rule_texts.json"
REFERENCES = ROOT / "data" / "eval" / "references.json"
TEMPLATES = ROOT / "data" / "eval" / "templates.json"
BROKEN = ROOT / "data" / "broken" / "cases.json"

SECTION = "### What the eval does not cover"
ERROR_FLAGS = ("fatal", "error")
FAMILY = re.compile(r"^(.+?)-R?\d")
TOP = 5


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


if __name__ == "__main__":
    unittest.main()

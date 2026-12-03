"""The result headline (backend/nocap/headline.py): a fixed template, never the model.

1. Complete: every outcome and every invalid_reason has a headline and a detail in both languages,
   and the code is the outcome, or the invalid_reason when the outcome is invalid, or
   profile_not_covered when it is not_covered (BASIC / EXTENDED, contract Proposal 7).
2. Legal wording only from docs/PROBLEM.md: the three kinds of rule error use the same fixed
   sentences as the explanations (point 4, word for word), green/yellow say "passes the official
   format and business rules" (point 5) and nothing stronger; every German string is marked
   TODO(de-review).
3. Nothing checked, nothing called invalid: a file NoCap refused or could not read says "We could
   not check this file", never "invalid" or "e-invoice"; only a PDF without XML, MINIMUM/BASIC-WL and
   a format error say "not ... e-invoice".
4. Counts: one line from KoSIT's counts, singular/plural, zero counts left out.
5. Real results: every result example in contracts/examples gets a summary whose code agrees.
"""

import ast
import json
import re
import sys
import unittest
from pathlib import Path
from typing import get_args

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from nocap.headline import _TEXT, Reason, ResultOutcome, SummaryText, code, count_line, summary  # noqa: E402
from nocap.kosit import Category, InvalidReason, Outcome  # noqa: E402
from nocap.prompt import CATEGORY_STATEMENTS  # noqa: E402

PROBLEM = re.sub(r"\s+", " ", (ROOT / "docs" / "PROBLEM.md").read_text(encoding="utf-8"))
SOURCE = (ROOT / "backend" / "nocap" / "headline.py").read_text(encoding="utf-8")
EXAMPLES = sorted((ROOT / "contracts" / "examples").glob("result-*.json"))
NONE = {"error": 0, "warning": 0, "information": 0}
PRE_KOSIT: tuple[Reason, ...] = ("no_embedded_xml", "profile_not_allowed", "unsafe_xml", "unreadable_pdf")


def every_case() -> list[tuple[ResultOutcome, Reason | None]]:
    cases: list[tuple[ResultOutcome, Reason | None]] = [("valid", None), ("valid_with_notes", None)]
    cases += [("invalid", reason) for reason in (*get_args(InvalidReason), *PRE_KOSIT)]
    return cases + [("not_covered", None)]


def expected_code(outcome: str, reason: str | None) -> str:
    return "profile_not_covered" if outcome == "not_covered" else reason or outcome


def detail_of(text: SummaryText) -> str:
    """The detail line. SummaryText allows None there; summary() always fills it, and this fails if not."""
    detail = text["detail"]
    assert detail is not None, f"no detail under {text['headline']!r}"
    return detail


def words_of(text: SummaryText) -> str:
    return f"{text['headline']} {detail_of(text)}"


def en_headline(outcome: ResultOutcome, reason: Reason | None) -> str:
    return summary(outcome, reason, NONE)["en"]["headline"]


class CompleteTest(unittest.TestCase):
    def test_every_state_has_both_languages(self) -> None:
        expected = {*get_args(Outcome), *get_args(InvalidReason), *PRE_KOSIT, "profile_not_covered"} - {"invalid"}
        self.assertEqual(set(_TEXT), expected)
        for outcome, reason in every_case():
            with self.subTest(outcome=outcome, reason=reason):
                result = summary(outcome, reason, {"error": 1, "warning": 0, "information": 0})
                self.assertEqual(result["code"], expected_code(outcome, reason))
                for text in (result["de"], result["en"]):
                    self.assertTrue(text["headline"].strip())
                    self.assertTrue(detail_of(text).strip())
                self.assertNotEqual(result["de"]["headline"], result["en"]["headline"])

    def test_invalid_without_a_reason_is_a_bug(self) -> None:
        with self.assertRaises(ValueError):
            code("invalid", None)

    def test_not_covered_says_only_what_we_know(self) -> None:
        # Proposal 7 (c): the rule set doesn't cover the profile, and that says nothing about validity.
        # Not red, not green: no "invalid", no "not an e-invoice", no "passes".
        result = summary("not_covered", None, NONE)
        self.assertEqual(result["code"], "profile_not_covered")
        self.assertEqual(result["en"]["headline"], "NoCap cannot check this ZUGFeRD profile (BASIC or EXTENDED) yet.")
        self.assertIn("This says nothing about whether the invoice is valid.", detail_of(result["en"]))
        self.assertIn("Das sagt nichts darüber aus, ob die Rechnung gültig ist.", detail_of(result["de"]))
        english = words_of(result["en"]).lower()
        for word in ("invalid", "not an e-invoice", "passes", "rejects"):
            self.assertNotIn(word, english)

    def test_headlines_differ_except_the_two_not_checked(self) -> None:
        headlines = [en_headline(o, r) for o, r in every_case()]
        self.assertEqual(len(set(headlines)), len(headlines) - 1)  # unsafe_xml and unreadable_pdf share one


class WordingTest(unittest.TestCase):
    def test_rule_errors_say_exactly_what_the_explanations_say(self) -> None:
        pairs: dict[InvalidReason, Category] = {
            "format_error": "format",
            "vat_relevant_rule_error": "vat_relevant",
            "other_rule_error_only": "other_business_rule",
        }
        for reason, category in pairs.items():
            with self.subTest(reason=reason):
                result = summary("invalid", reason, NONE)
                en, de = CATEGORY_STATEMENTS[category]
                self.assertEqual((result["en"]["headline"], result["de"]["headline"]), (en, de))
                self.assertIn(f'"{en}"', PROBLEM)  # point 4, word for word
        unclassified = en_headline("invalid", "unclassified_rule_error")
        self.assertTrue(unclassified.endswith(CATEGORY_STATEMENTS["unclassified"][0]))

    def test_green_and_yellow_claim_no_more_than_point_5(self) -> None:
        self.assertIn('"passes the official format and business rules"', PROBLEM)
        for outcome in ("valid", "valid_with_notes"):
            text = en_headline(outcome, None).lower()
            with self.subTest(outcome=outcome):
                self.assertTrue(text.startswith("passes the official format and business rules."))
                for claim in ("correct", "valid", "deduct", "legal", "compliant", "e-invoice"):
                    self.assertNotRegex(text, rf"\b{claim}\b")

    def test_files_never_checked_are_not_called_invalid(self) -> None:
        for reason in ("unsafe_xml", "unreadable_pdf"):
            with self.subTest(reason=reason):
                result = summary("invalid", reason, NONE)
                self.assertEqual(result["en"]["headline"], "We could not check this file.")
                text = f"{words_of(result['en'])} {words_of(result['de'])}".lower()
                for word in ("invalid", "e-invoice", "e-rechnung", "ungültig"):
                    self.assertNotIn(word, text)

    def test_not_an_e_invoice_only_where_allowed(self) -> None:
        for outcome, reason in every_case():
            text = en_headline(outcome, reason)
            allowed = reason in ("no_embedded_xml", "profile_not_allowed", "format_error")
            with self.subTest(reason=reason):
                self.assertEqual(bool(re.search(r"not (?:an|a valid) e-invoice", text)), allowed, text)

    def test_every_german_string_is_marked_for_review(self) -> None:
        # Every string literal that only ever ends up in German text: its line carries the marker.
        counts = [{"error": e, "warning": w, "information": i} for e in (0, 1, 2) for w in (0, 1, 2) for i in (0, 1, 2)]
        out = {"de": [], "en": []}  # type: dict[str, list[str]]
        for outcome, reason in every_case():
            for c in counts:
                result = summary(outcome, reason, c)
                for language in ("de", "en"):
                    out[language] += [result[language]["headline"], detail_of(result[language])]
        german, english = " | ".join(out["de"]), " | ".join(out["en"])
        lines = SOURCE.splitlines()
        literals = [
            (node.lineno, node.value)
            for node in ast.walk(ast.parse(SOURCE))
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and len(node.value) > 2
        ]
        checked = 0
        for lineno, value in literals:
            if value in german and value not in english:
                checked += 1
                with self.subTest(text=value):
                    self.assertIn("TODO(de-review)", lines[lineno - 1])
        self.assertGreaterEqual(checked, 14)


class CountTest(unittest.TestCase):
    def test_count_lines(self) -> None:
        cases = {
            (1, 0, 0): ("1 error.", "1 Fehler."),
            (2, 1, 0): ("2 errors, 1 warning.", "2 Fehler, 1 Warnung."),
            (0, 3, 2): ("3 warnings, 2 information messages.", "3 Warnungen, 2 Informationen."),
            (0, 0, 1): ("1 information message.", "1 Information."),
            (0, 0, 0): (
                "The validator reported no errors or warnings.",
                "Der Validator hat keine Fehler oder Warnungen gemeldet.",
            ),
        }
        for (e, w, i), expected in cases.items():
            counts = {"error": e, "warning": w, "information": i}
            with self.subTest(counts=counts):
                self.assertEqual((count_line(counts, "en"), count_line(counts, "de")), expected)

    def test_kosit_states_count_and_pre_kosit_states_say_why(self) -> None:
        counts = {"error": 3, "warning": 0, "information": 0}
        self.assertEqual(summary("invalid", "vat_relevant_rule_error", counts)["en"]["detail"], "3 errors.")
        for reason in PRE_KOSIT:
            with self.subTest(reason=reason):
                self.assertNotRegex(detail_of(summary("invalid", reason, NONE)["en"]), r"\d|no errors")


class ExamplesTest(unittest.TestCase):
    def test_every_result_example_gets_a_matching_summary(self) -> None:
        self.assertGreaterEqual(len(EXAMPLES), 10)
        seen = set()
        for path in EXAMPLES:
            validation = json.loads(path.read_text(encoding="utf-8"))["validation"]
            with self.subTest(example=path.name):
                result = summary(validation["outcome"], validation["invalid_reason"], validation["counts"])
                self.assertEqual(result["code"], expected_code(validation["outcome"], validation["invalid_reason"]))
                self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["summary"], result)
                seen.add(result["code"])
        self.assertLessEqual(
            {"valid", "valid_with_notes", "vat_relevant_rule_error", *PRE_KOSIT, "profile_not_covered"}, seen
        )


if __name__ == "__main__":
    unittest.main()

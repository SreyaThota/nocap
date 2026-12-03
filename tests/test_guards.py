"""Output guards (backend/nocap/guards.py): what the model wrote may only be shown if it passes.

1. Good drafts pass: a hand-written one for BR-S-02, and a plain one for every error finding in the
   recorded KoSIT reports (all categories, tolerated errors included), so the fixed sentences
   themselves ("Technically invalid", "not an e-invoice in the legal sense") never trip a guard.
2. Hand-made bad drafts are rejected, each for its own reason: fixed sentence missing, changed,
   not first or from the wrong category; tolerated sentence missing; a rule id or BT that was not
   in the input; a verdict on the invoice or a tax consequence (EN and DE); a language missing.
3. Words that look close but are fine (a corrected invoice, a valid date) do not trip the guards.
4. Versioned: a fingerprint of the guard code is pinned per GUARDS_VERSION. Change a rule without a
   new version and this fails, so the explanation cache never serves an answer the new rules did
   not check. Comments, docstrings and blank lines don't count; code does (on any Python version).
"""

import ast
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

from test_example_sources import REPORTS  # noqa: E402
from test_example_sources import SOURCES as KOSIT_SOURCES  # noqa: E402

from nocap.explanation import ExplanationDraft  # noqa: E402
from nocap.grounding import grounding  # noqa: E402
from nocap.guards import GUARDS_VERSION, check, fingerprint  # noqa: E402
from nocap.kosit import parse_report  # noqa: E402
from nocap.prompt import CATEGORY_STATEMENTS, TOLERATED_STATEMENT, PromptInput, prompt_input  # noqa: E402

# BR-S-02 as prompt_input() builds it from result-invalid-vat-relevant.json's report.
BR_S_02 = PromptInput(
    rule_id="BR-S-02",
    step="business_rules",
    category="vat_relevant",
    tolerated=False,
    business_terms=("BG-25", "BT-151", "BT-31", "BT-32", "BT-63"),
    rule_texts=(
        "[BR-S-02]-An Invoice that contains an Invoice line (BG-25) where the Invoiced item VAT category code "
        '(BT-151) is "Standard rated" shall contain the Seller VAT Identifier (BT-31), the Seller tax registration '
        "identifier (BT-32) and/or the Seller tax representative VAT identifier (BT-63).",
    ),
    kosit_message=None,
)

GOOD: dict[str, Any] = {
    "who_should_fix_it": "sender",
    "de": {
        "what_is_wrong": "Eine Rechnungsposition ist mit dem Normalsatz besteuert (BT-151), aber die "
        "Umsatzsteuer-Identifikationsnummer des Verkäufers (BT-31), seine Steuernummer (BT-32) oder die "
        "seines Steuervertreters (BT-63) fehlt.",
        "why_it_matters": "Der Rechnung fehlt etwas, das das Gesetz verlangt. Die Nummer zeigt, wer die "
        "Umsatzsteuer berechnet.",
        "what_to_do": "Bitten Sie den Absender um eine korrigierte Rechnung mit der "
        "Umsatzsteuer-Identifikationsnummer oder Steuernummer des Verkäufers.",
    },
    "en": {
        "what_is_wrong": "An invoice line is standard rated (BT-151), but the seller's VAT identifier (BT-31), "
        "tax registration identifier (BT-32) or tax representative's VAT identifier (BT-63) is missing.",
        "why_it_matters": "The invoice is missing something the law requires. The identifier shows who "
        "charges the VAT.",
        "what_to_do": "Please ask the sender for a corrected invoice that includes the seller's VAT "
        "identifier or tax number.",
    },
}


def draft(data: dict[str, Any]) -> ExplanationDraft:
    return ExplanationDraft.model_validate(data)


def edit(language: str, field: str, text: str) -> ExplanationDraft:
    """GOOD with one field replaced."""
    return draft({**GOOD, language: {**GOOD[language], field: text}})


def plain(item: PromptInput) -> ExplanationDraft:
    """A short, correct draft for any finding: rule id, the fixed sentences, ask the sender."""
    en, de = CATEGORY_STATEMENTS[item.category]
    if item.tolerated:
        en, de = f"{en} {TOLERATED_STATEMENT[0]}", f"{de} {TOLERATED_STATEMENT[1]}"
    return draft(
        {
            "who_should_fix_it": "sender",
            "de": {
                "what_is_wrong": f"Der Validator meldet einen Fehler bei der Regel {item.rule_id}.",
                "why_it_matters": de,
                "what_to_do": "Bitten Sie den Absender um eine korrigierte Rechnung.",
            },
            "en": {
                "what_is_wrong": f"The validator reports an error for the rule {item.rule_id}.",
                "why_it_matters": en,
                "what_to_do": "Please ask the sender for a corrected invoice.",
            },
        }
    )


def recorded_items() -> list[PromptInput]:
    items = []
    for _, report in KOSIT_SOURCES.values():
        for finding in parse_report((REPORTS / report).read_bytes()).findings:
            if finding.severity == "error":
                items.append(prompt_input(finding))
    return items


class GoodDraftsTest(unittest.TestCase):
    def test_hand_written_draft_passes(self) -> None:
        self.assertEqual(check(draft(GOOD), BR_S_02), ())

    def test_input_matches_what_prompt_input_builds(self) -> None:
        self.assertIn(BR_S_02, recorded_items())

    def test_plain_draft_passes_for_every_recorded_error(self) -> None:
        items = recorded_items()
        self.assertEqual({i.category for i in items}, {"format", "vat_relevant", "other_business_rule", "unclassified"})
        self.assertTrue(any(i.tolerated for i in items))
        for item in items:
            with self.subTest(item.rule_id):
                self.assertEqual(check(plain(item), item), ())

    def test_close_but_fine_wording(self) -> None:
        fine = [
            ("en", "what_to_do", "Ask the sender to correct the invoice and send it again."),
            ("en", "what_is_wrong", "The date is not in a valid format (BT-151)."),
            ("de", "what_is_wrong", "Das Datum ist kein gültiges Datum im Format der Regel BR-S-02."),
            ("de", "what_to_do", "Bitten Sie den Absender, die Rechnung zu korrigieren."),
        ]
        for language, field, text in fine:
            with self.subTest(text):
                self.assertEqual(check(edit(language, field, text), BR_S_02), ())


class BadDraftsTest(unittest.TestCase):
    def assertRejected(self, bad: ExplanationDraft, *reasons: str, item: PromptInput = BR_S_02) -> None:
        self.assertEqual(check(bad, item), reasons)

    def test_fixed_sentence(self) -> None:
        cases = {
            "missing": ("en", "why_it_matters", "The identifier shows who charges the VAT.", "fixed_sentence:en"),
            "changed": ("de", "why_it_matters", "Der Rechnung fehlt eine Pflichtangabe.", "fixed_sentence:de"),
            "not first": (
                "en",
                "why_it_matters",
                "Important. The invoice is missing something the law requires.",
                "fixed_sentence:en",
            ),
            "other category": (
                "en",
                "why_it_matters",
                "Technically invalid, but this point is not relevant for VAT.",
                "fixed_sentence:en",
            ),
        }
        for name, (language, field, text, reason) in cases.items():
            with self.subTest(name):
                self.assertRejected(edit(language, field, text), reason)

    def test_tolerated_sentence(self) -> None:
        tolerated = replace(BR_S_02, tolerated=True)
        self.assertRejected(draft(GOOD), "fixed_sentence:de", "fixed_sentence:en", item=tolerated)
        with_it = plain(tolerated)
        self.assertEqual(check(with_it, tolerated), ())

    def test_unknown_ids(self) -> None:
        cases = [
            ("en", "what_is_wrong", "Rule BR-S-08 failed for the seller (BT-31).", "unknown_id:en:BR-S-08"),
            ("de", "what_to_do", "Bitten Sie den Absender, das Feld BT-48 zu füllen.", "unknown_id:de:BT-48"),
            ("en", "what_is_wrong", "The line (BG-31) has no VAT identifier.", "unknown_id:en:BG-31"),
            ("en", "what_is_wrong", "This is PEPPOL-EN16931-R054 for the seller.", "unknown_id:en:PEPPOL-EN16931-R054"),
        ]
        for language, field, text, reason in cases:
            with self.subTest(text):
                self.assertRejected(edit(language, field, text), reason)

    def test_ids_from_the_input_are_fine(self) -> None:
        for text in ("Rule BR-S-02 failed.", "The invoice line (BG-25) is standard rated (BT-151)."):
            with self.subTest(text):
                self.assertEqual(check(edit("en", "what_is_wrong", text), BR_S_02), ())

    def test_ids_named_in_the_rule_text_are_fine(self) -> None:
        # 4 official rule texts name another id than their own, e.g. CII-SR-04's text says [CII-SR-004].
        found = grounding("CII-SR-04")
        assert found is not None
        item = PromptInput(
            rule_id="CII-SR-04",
            step="business_rules",
            category="unclassified",
            tolerated=False,
            business_terms=(),
            rule_texts=tuple(t.text for t in found.texts),
            kosit_message=None,
        )
        self.assertIn("[CII-SR-004]", item.rule_texts[0])
        cites = plain(item).model_dump()
        cites["en"]["what_is_wrong"] = "The validator reports CII-SR-004 for this file."
        self.assertEqual(check(draft(cites), item), ())

    def test_schema_message_ids_are_fine(self) -> None:
        item = PromptInput(
            rule_id="cvc-datatype-valid.1.2.1",
            step="schema",
            category="format",
            tolerated=False,
            business_terms=(),
            rule_texts=(),
            kosit_message="cvc-datatype-valid.1.2.1: '…' is not a valid value for 'date'.",
        )
        self.assertEqual(check(plain(item), item), ())
        bad = plain(item).model_dump()
        bad["en"]["what_is_wrong"] = "The value fails cvc-complex-type.2.4.a."
        self.assertEqual(check(draft(bad), item), ("unknown_id:en:cvc-complex-type.2.4.a",))

    def test_verdicts_and_tax_consequences(self) -> None:
        cases = [
            ("en", "what_is_wrong", "The invoice is therefore invalid because BT-31 is missing."),
            ("en", "what_is_wrong", "This is not a valid e-invoice."),
            ("en", "what_is_wrong", "The validator rejected the invoice."),
            ("en", "what_is_wrong", "The invoice is non-compliant."),
            ("en", "what_to_do", "You cannot deduct the VAT until it is fixed."),
            ("en", "what_to_do", "The input tax is affected."),
            ("en", "what_to_do", "The invoice is legally void."),
            ("en", "what_is_wrong", "This file is not an e-invoice."),
            ("de", "what_is_wrong", "Die Rechnung ist damit ungültig."),
            ("de", "what_is_wrong", "Ist die Rechnung damit ungültig? Ja."),
            ("de", "what_is_wrong", "Das ist keine E-Rechnung."),
            ("de", "what_to_do", "Sie können die Vorsteuer erst nach der Korrektur abziehen."),
            ("de", "what_to_do", "Die Rechnung ist nicht ordnungsgemäß."),
            ("de", "what_is_wrong", "Der Validator hat die Rechnung abgelehnt."),
            ("de", "what_is_wrong", "Eine gültige Rechnung braucht die Nummer des Verkäufers."),
        ]
        for language, field, text in cases:
            with self.subTest(text):
                self.assertRejected(edit(language, field, text), f"verdict:{language}")

    def test_a_language_missing(self) -> None:
        twice_english = draft({**GOOD, "de": GOOD["en"]})
        self.assertRejected(twice_english, "fixed_sentence:de", "language:de")
        twice_german = draft({**GOOD, "en": GOOD["de"]})
        self.assertRejected(twice_german, "fixed_sentence:en", "language:en")
        # The fixed sentence alone is not enough: the rest must be in the language too.
        english_with_german_start = {
            "what_is_wrong": GOOD["en"]["what_is_wrong"],
            "why_it_matters": "Der Rechnung fehlt etwas, das das Gesetz verlangt. The identifier shows who charges "
            "the VAT and is missing for this seller.",
            "what_to_do": GOOD["en"]["what_to_do"],
        }
        self.assertRejected(draft({**GOOD, "de": english_with_german_start}), "language:de")
        # No word of either language: not shown as German.
        only_ids = dict.fromkeys(GOOD["de"], "BT-31, BT-32, BT-63.")
        self.assertRejected(draft({**GOOD, "de": only_ids}), "fixed_sentence:de", "language:de")


# One entry per guards version ever used. Changed a guard on purpose? Add a new version here and in
# GUARDS_VERSION; never edit an existing line.
GUARD_FINGERPRINTS = {
    "guards-v1": "11a6acda8de00228d2e185f5b71cc9ce6bee4552358ffd785a9673ac52639002",
}
GUARDS_SOURCE = (ROOT / "backend" / "nocap" / "guards.py").read_text(encoding="utf-8")


class VersionTest(unittest.TestCase):
    def test_fingerprint_is_pinned_for_this_version(self) -> None:
        self.assertIn(GUARDS_VERSION, GUARD_FINGERPRINTS, "new GUARDS_VERSION: pin its fingerprint here")
        self.assertEqual(
            fingerprint(),
            GUARD_FINGERPRINTS[GUARDS_VERSION],
            f"the guards changed but GUARDS_VERSION is still {GUARDS_VERSION}: bump it and pin the new fingerprint",
        )

    def test_versions_differ(self) -> None:
        self.assertEqual(len(set(GUARD_FINGERPRINTS.values())), len(GUARD_FINGERPRINTS))

    def edited(self, old: str, new: str) -> str:
        self.assertIn(old, GUARDS_SOURCE, "guards.py no longer contains this: update the test")
        return GUARDS_SOURCE.replace(old, new)

    def test_a_rule_change_changes_the_fingerprint(self) -> None:
        base = fingerprint(GUARDS_SOURCE)
        self.assertEqual(base, fingerprint())
        changed = {
            "verdict pattern": self.edited(r'r"\bdeduct",', r'r"\bdeduct", r"\brefund",'),
            "word list": self.edited('"bitte", ', ""),
            "check code": self.edited("if own <= other:", "if own < other:"),
            "id pattern": self.edited("(?:BR|UBL|CII|PEPPOL)", "(?:BR|UBL|CII|PEPPOL|XR)"),
        }
        for what, source in changed.items():
            with self.subTest(what=what):
                self.assertNotEqual(fingerprint(source), base)

    def test_comments_docstrings_blank_lines_and_the_version_do_not(self) -> None:
        base = fingerprint(GUARDS_SOURCE)
        tree = ast.parse(GUARDS_SOURCE)
        check_fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "check")
        module_doc, check_doc = ast.get_docstring(tree, clean=False), ast.get_docstring(check_fn, clean=False)
        assert module_doc and check_doc
        same = {
            "comment": self.edited("# Short words", "# A new comment.\n# Short words"),
            "module docstring": self.edited(module_doc, "Shorter."),
            "function docstring": self.edited(check_doc, "Reasons, or ()."),
            "blank lines": self.edited("\n\n\ndef ", "\n\n\n\ndef "),
            "version": self.edited(f'GUARDS_VERSION = "{GUARDS_VERSION}"', 'GUARDS_VERSION = "guards-v999"'),
        }
        for what, source in same.items():
            with self.subTest(what=what):
                self.assertEqual(fingerprint(source), base)


if __name__ == "__main__":
    unittest.main()

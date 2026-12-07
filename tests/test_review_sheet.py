"""The reference review sheet (backend/nocap/review_sheet.py, docs/EVAL_REVIEW.md). Offline.

1. The committed sheet is what the generator gives from data/eval/references.json (ticks and the
   reviewer's notes aside), so it can't show a reference that is no longer the one scored.
2. Every case is on it once, with its input and every reference text in both languages.
3. The generator never ticks a box.
4. Regenerating keeps the review: ticks of unchanged cases and every Note: line; a changed case
   loses its tick; a case with notes that disappeared stops the run instead of losing them.
5. The ticks are the gate for written explanations (nocap.written): `checked` in references.json is
   exactly the ticked case ids of the committed sheet, and the generator writes it.
6. The templates for schema/XML errors (P2-89, P2-93) come after the cases, each with its box, its text with
   {placeholders}, its pattern, the line saying where a filled-in name comes from, and its text
   filled in for its real example message. A ticked template id goes into `checked` like a case.
"""

import io
import json
import shutil
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from nocap.evaluation import LANGUAGES, REFERENCES, load_references  # noqa: E402
from nocap.review_sheet import (  # noqa: E402
    BOX,
    TICKED,
    ReviewLost,
    _cell,
    generated_part,
    keep_review,
    main,
    review_sheet,
    ticked,
)
from nocap.written import FIELDS, load_checked, load_templates  # noqa: E402

CASES = load_references()
TEMPLATES = load_templates()
SHEET = ROOT / "docs" / "EVAL_REVIEW.md"


def tick(sheet: str, case_id: str) -> str:
    heading = f"## {case_id}\n\n{BOX}"
    assert heading in sheet, case_id
    return sheet.replace(heading, f"## {case_id}\n\n{TICKED}", 1)


def add_note(sheet: str, case_id: str, note: str) -> str:
    heading = f"## {case_id}\n\n"
    return sheet.replace(heading, f"{heading}{note}\n\n", 1)


class CommittedSheetTest(unittest.TestCase):
    def test_committed_sheet_is_what_the_generator_gives(self) -> None:
        committed = SHEET.read_text(encoding="utf-8")
        self.assertEqual(generated_part(committed), generated_part(review_sheet(CASES, TEMPLATES)))

    def test_a_changed_reference_makes_the_committed_sheet_stale(self) -> None:
        first = CASES[0]
        draft = first.reference.model_copy(
            update={"en": first.reference.en.model_copy(update={"what_to_do": "Something else."})}
        )
        changed = [replace(first, reference=draft), *CASES[1:]]
        committed = SHEET.read_text(encoding="utf-8")
        self.assertNotEqual(generated_part(committed), generated_part(review_sheet(changed, TEMPLATES)))

    def test_checked_list_is_exactly_the_ticks(self) -> None:
        # Only a tick on the sheet may switch on a written explanation (nothing is ticked today).
        self.assertEqual(sorted(load_checked()), sorted(ticked(SHEET.read_text(encoding="utf-8"))))


class ContentTest(unittest.TestCase):
    def test_every_case_once_with_input_and_every_text(self) -> None:
        sheet = review_sheet(CASES)
        self.assertEqual(sheet.count(BOX), 44)
        for case in CASES:
            self.assertEqual(sheet.count(f"\n## {case.id}\n"), 1, case.id)
            for text in case.input.rule_texts:
                self.assertIn(f"> {text}", sheet)
            if not case.input.rule_texts:
                self.assertIn(f"> KoSIT's message, masked: {case.input.kosit_message}", sheet)
            self.assertIn(f"`{case.reference.who_should_fix_it}`", sheet)
            for lang in LANGUAGES:
                for name in FIELDS:
                    text = getattr(getattr(case.reference, lang), name)
                    self.assertIn(text.replace("|", "\\|"), sheet, f"{case.id} {lang} {name}")

    def test_the_generator_never_ticks(self) -> None:
        self.assertNotIn("[x]", review_sheet(CASES, TEMPLATES).lower())

    def test_every_template_once_after_the_cases_with_placeholders_and_a_filled_example(self) -> None:
        sheet = review_sheet(CASES, TEMPLATES)
        self.assertEqual(sheet.count(BOX), 44 + 6)
        self.assertIn("44 cases and 6 templates.", sheet)
        last_case = max(sheet.index(f"\n## {c.id}\n") for c in CASES)
        for template in TEMPLATES:
            with self.subTest(template.id):
                heading = f"\n## {template.id}\n"
                self.assertEqual(sheet.count(heading), 1)
                self.assertGreater(sheet.index(heading), last_case)
                section = sheet.split(heading)[1].split("\n## ")[0]
                self.assertIn(f"`{template.pattern.pattern}`", section)
                self.assertIn(f"> KoSIT's message, masked: {template.example_message}", section)
                example = template.filled(template.example_message)
                assert example is not None
                for draft in (template.text, example):
                    for lang in LANGUAGES:
                        for name in FIELDS:
                            self.assertIn(_cell(getattr(getattr(draft, lang), name)), section)
                if template.placeholders():
                    self.assertIn("copied from the validator's message", section)
                    self.assertIn("schema_names.json", section)
                    self.assertTrue(all(f"{{{p}}}" in section for p in template.placeholders()))
                else:
                    self.assertIn("No placeholders", section)


class KeepReviewTest(unittest.TestCase):
    def setUp(self) -> None:
        self.sheet = review_sheet(CASES)

    def test_ticks_and_notes_of_unchanged_cases_survive(self) -> None:
        old = add_note(tick(self.sheet, "BR-DE-3"), "BR-DE-4", "Note: should mention the post code")
        new, dropped = keep_review(self.sheet, old)
        self.assertEqual(dropped, [])
        self.assertEqual(new.count(TICKED), 1)
        self.assertIn(f"## BR-DE-3\n\n{TICKED}", new)
        self.assertIn("Note: should mention the post code", new)
        self.assertEqual(generated_part(new), generated_part(self.sheet))

    def test_regenerating_twice_changes_nothing(self) -> None:
        old = add_note(tick(self.sheet, "BR-DE-3"), "BR-DE-3", "Note: fine")
        once, _ = keep_review(self.sheet, old)
        twice, _ = keep_review(self.sheet, once)
        self.assertEqual(once, twice)

    def test_a_changed_case_loses_its_tick_but_keeps_its_note(self) -> None:
        old = add_note(tick(self.sheet, CASES[0].id), CASES[0].id, "Note: checked on Monday")
        draft = CASES[0].reference.model_copy(update={"who_should_fix_it": "both"})
        changed = review_sheet([replace(CASES[0], reference=draft), *CASES[1:]])
        new, dropped = keep_review(changed, old)
        self.assertEqual(dropped, [CASES[0].id])
        self.assertNotIn(TICKED, new)
        self.assertIn("Note: checked on Monday", new)

    def test_a_vanished_case_with_notes_stops_the_run(self) -> None:
        old = add_note(self.sheet, CASES[0].id, "Note: wrong rule")
        with self.assertRaises(ReviewLost):
            keep_review(review_sheet(CASES[1:]), old)

    def test_cli_keeps_review_and_refuses_to_lose_notes(self) -> None:
        before = REFERENCES.read_bytes()
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / "sheet.md"
            # A copy: ticking here must never switch on a written explanation in the real data.
            refs = Path(shutil.copy(REFERENCES, Path(tmp) / "references.json"))

            with redirect_stdout(io.StringIO()):
                self.assertEqual(main([str(out)], refs), 0)
            self.assertEqual(json.loads(refs.read_text(encoding="utf-8"))["checked"], [])
            reviewed = add_note(tick(out.read_text(encoding="utf-8"), "BR-DE-3"), "BR-DE-3", "Note: ok")
            out.write_text(reviewed, encoding="utf-8", newline="\n")
            with redirect_stdout(io.StringIO()) as said:
                self.assertEqual(main([str(out)], refs), 0)
            self.assertIn("1 of 50 ticked", said.getvalue())
            self.assertIn("checked = BR-DE-3", said.getvalue())
            self.assertEqual(json.loads(refs.read_text(encoding="utf-8"))["checked"], ["BR-DE-3"])
            self.assertEqual(load_references(refs), CASES)  # only the list changed
            regenerated = out.read_text(encoding="utf-8")
            section = regenerated.split("## BR-DE-3\n")[1].split("\n## ")[0]
            self.assertIn(TICKED, section)
            self.assertIn("Note: ok", section)  # moved to the end of its case, never lost
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main([str(out)], refs), 0)
            self.assertEqual(out.read_text(encoding="utf-8"), regenerated)
            reviewed = regenerated

            orphan = reviewed + "\n## NO-SUCH-CASE\n\nNote: keep me\n"
            out.write_text(orphan, encoding="utf-8", newline="\n")
            with redirect_stderr(io.StringIO()) as err:
                self.assertEqual(main([str(out)], refs), 1)
            self.assertIn("NO-SUCH-CASE", err.getvalue())
            self.assertEqual(out.read_text(encoding="utf-8"), orphan)
        self.assertEqual(REFERENCES.read_bytes(), before)

    def test_cli_usage(self) -> None:
        with redirect_stderr(io.StringIO()):
            self.assertEqual(main([]), 2)
            self.assertEqual(main(["--nope", "out.md"]), 2)  # --help is 0 now, with every CLI: tests/test_cli.py


if __name__ == "__main__":
    unittest.main()

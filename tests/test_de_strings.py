"""The German strings page for the native reviewer (backend/nocap/de_strings.py, docs/DE_REVIEW.md).

1. The committed page is what the code gives today.
2. It is complete: every TODO(de-review) comment in backend/nocap belongs to a listed pair, and the
   German texts the app really uses (headline statements, category statements) are all on it.
3. The pair finder reads the shapes the code uses: (en, de), (en forms, de forms) on one line,
   (headline, detail) tuples are split into their pairs, a string split over two lines is one entry.
4. A new marked string that is not in an (en, de) pair is reported, and the CLI refuses to write.
"""

import io
import json
import re
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from nocap import de_strings  # noqa: E402
from nocap.de_strings import all_pairs, main, marker_lines, review_page, unlisted_markers, web_rows  # noqa: E402
from nocap.headline import _COUNT_WORDS, _NOTHING  # noqa: E402
from nocap.prompt import CATEGORY_STATEMENTS, TOLERATED_STATEMENT  # noqa: E402

PAGE = ROOT / "docs" / "DE_REVIEW.md"
M = "# TODO(de-review)"


def fake_backend(tmp: str, source: str) -> Path:
    root = Path(tmp)
    (root / "nocap").mkdir()
    (root / "nocap" / "texts.py").write_text(source, encoding="utf-8")
    return root


class CommittedPageTest(unittest.TestCase):
    def test_committed_page_is_what_the_code_gives(self) -> None:
        self.assertEqual(PAGE.read_text(encoding="utf-8"), review_page(all_pairs(), web_rows()))


class CompletenessTest(unittest.TestCase):
    def test_every_review_mark_in_the_backend_is_listed(self) -> None:
        self.assertEqual(unlisted_markers(), [])
        marks = sum(len(marker_lines(p.read_text(encoding="utf-8"))) for p in (ROOT / "backend/nocap").glob("*.py"))
        self.assertEqual(sum(len(p.marker_lines) for p in all_pairs()), marks)

    def test_texts_the_app_uses_are_on_the_page(self) -> None:
        listed = {(p.en, p.de) for p in all_pairs()}
        for en, de in [*CATEGORY_STATEMENTS.values(), TOLERATED_STATEMENT, _NOTHING]:
            self.assertIn(((en,), (de,)), listed)
        for en_forms, de_forms in _COUNT_WORDS.values():
            self.assertIn((en_forms, de_forms), listed)

    def test_no_entry_twice(self) -> None:
        pairs = all_pairs()
        self.assertEqual(len({(p.path, p.line) for p in pairs}), len(pairs))
        self.assertEqual(len(pairs), 35)  # 22 headline and explanation strings + 13 PDF labels


class FinderTest(unittest.TestCase):
    def pairs(self, source: str) -> list[tuple[tuple[str, ...], tuple[str, ...]]]:
        with TemporaryDirectory() as tmp:
            return [(p.en, p.de) for p in all_pairs(fake_backend(tmp, source))]

    def test_headline_detail_tuple_is_split_into_its_pairs(self) -> None:
        source = (
            f'X = (\n    (\n        "Head.",\n        "Kopf.",  {M}\n    ),\n'
            f'    (\n        "Detail.",\n        "Einzelheit.",  {M}\n    ),\n)\n'
        )
        self.assertEqual(self.pairs(source), [(("Head.",), ("Kopf.",)), (("Detail.",), ("Einzelheit.",))])

    def test_forms_on_one_line_are_one_pair(self) -> None:
        source = f'X = {{"e": (("error", "errors"), ("Fehler", "Fehler")),  {M}\n}}\n'
        self.assertEqual(self.pairs(source), [(("error", "errors"), ("Fehler", "Fehler"))])

    def test_string_over_two_lines_is_one_entry(self) -> None:
        source = f'X = (\n    "One. "\n    "Two.",\n    "Eins. "  {M}\n    "Zwei.",  {M}\n)\n'
        self.assertEqual(self.pairs(source), [(("One. Two.",), ("Eins. Zwei.",))])

    def test_unmarked_tuples_and_mentions_in_strings_are_ignored(self) -> None:
        source = 'X = ("a", "b")\nY = ("say TODO(de-review)", "c")\n'
        self.assertEqual(self.pairs(source), [])


class WebMessagesTest(unittest.TestCase):
    def test_german_and_english_have_the_same_texts_with_the_same_blanks(self) -> None:
        de, en = (
            flat(json.loads((de_strings.WEB / f"{lang}.json").read_text(encoding="utf-8"))) for lang in ("de", "en")
        )
        self.assertEqual(sorted(de), sorted(en))
        for key in de:
            with self.subTest(key):
                self.assertTrue(de[key].strip() and en[key].strip())
                self.assertEqual(blanks(de[key]), blanks(en[key]))

    def test_a_doubt_about_a_text_that_is_gone_is_an_error(self) -> None:
        with self.assertRaisesRegex(KeyError, "no message footer.gone"):
            de_strings.message({"footer": {}}, "footer.gone")


def flat(messages: dict[str, Any], prefix: str = "") -> dict[str, str]:
    out: dict[str, str] = {}
    for key, value in messages.items():
        out.update(flat(value, f"{prefix}{key}.") if isinstance(value, dict) else {f"{prefix}{key}": value})
    return out


def blanks(text: str) -> set[str]:
    """The names a text is filled in with: {name} and {count, plural, ...}."""
    return set(re.findall(r"\{(\w+)[,}]", text))


class UnlistedTest(unittest.TestCase):
    def test_a_marked_string_outside_a_pair_is_reported_and_nothing_is_written(self) -> None:
        source = f'X = ("Hello.", "Hallo.")  {M}\nY = "Nur Deutsch."  {M}\n'
        with TemporaryDirectory() as tmp:
            root = fake_backend(tmp, source)
            self.assertEqual(unlisted_markers(root), ["nocap/texts.py:2"])
            out = Path(tmp) / "page.md"
            original = de_strings.BACKEND
            de_strings.BACKEND = root
            try:
                with redirect_stderr(io.StringIO()) as err:
                    code = main([str(out)])
            finally:
                de_strings.BACKEND = original
            self.assertEqual(code, 1)
            self.assertIn("nocap/texts.py:2", err.getvalue())
            self.assertFalse(out.exists())

    def test_cli_writes_the_page_and_checks_usage(self) -> None:
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / "page.md"
            with redirect_stdout(io.StringIO()) as said:
                self.assertEqual(main([str(out)]), 0)
            self.assertIn("35 German strings", said.getvalue())
            self.assertEqual(out.read_text(encoding="utf-8"), PAGE.read_text(encoding="utf-8"))
        with redirect_stderr(io.StringIO()):
            self.assertEqual(main([]), 2)
        with redirect_stdout(io.StringIO()) as said:
            self.assertEqual(main(["--help"]), 0)  # tests/test_cli.py: --help is an answer, not an error
        self.assertIn("usage: python -m nocap.de_strings", said.getvalue())


if __name__ == "__main__":
    unittest.main()

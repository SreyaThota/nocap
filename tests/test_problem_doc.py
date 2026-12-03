"""Guards docs/PROBLEM.md: every legal fact must cite an official source.

Stdlib only, so it runs with `python -m pytest` or `python -m unittest`.
"""

import re
import unittest
from pathlib import Path

DOC = Path(__file__).resolve().parents[1] / "docs" / "PROBLEM.md"

OFFICIAL_DOMAINS = (
    "bundesfinanzministerium.de",
    "gesetze-im-internet.de",
    "eur-lex.europa.eu",
    "xeinkauf.de",
    "github.com/itplr-kosit",
)
# Citing a BMF letter by date counts: they are listed with official links under "Official documents".
BMF_LETTER = re.compile(r"BMF letter 15 Oct 20(24|25|26)")
ROW = re.compile(r"^\| (L-\d{2}) \| (.+?) \| (.+?) \|$", re.MULTILINE)


class ProblemDocTest(unittest.TestCase):
    text: str
    rows: list[tuple[str, str, str]]  # ROW has three groups: id, fact, source

    @classmethod
    def setUpClass(cls) -> None:
        cls.text = DOC.read_text(encoding="utf-8")
        cls.rows = ROW.findall(cls.text)

    def test_has_facts(self) -> None:
        self.assertGreaterEqual(len(self.rows), 10)

    def test_ids_unique_and_sequential(self) -> None:
        ids = [r[0] for r in self.rows]
        expected = [f"L-{i:02d}" for i in range(1, len(ids) + 1)]
        self.assertEqual(ids, expected)

    def test_every_fact_has_official_source(self) -> None:
        for fact_id, _fact, source in self.rows:
            with self.subTest(fact_id):
                official = any(d in source for d in OFFICIAL_DOMAINS) or BMF_LETTER.search(source)
                self.assertTrue(official, f"{fact_id} has no official source: {source!r}")

    def test_cited_bmf_letters_are_linked(self) -> None:
        for year in {m.group(0)[-4:] for m in BMF_LETTER.finditer(self.text)}:
            with self.subTest(year):
                self.assertIn(f"/{year}-10-15-", self.text, f"BMF letter {year} cited but not linked")

    def test_disclaimer_and_date(self) -> None:
        self.assertIn("Checks against official rules. Not tax advice.", self.text)
        self.assertRegex(self.text, r"Last verified: \d{4}-\d{2}-\d{2}")


if __name__ == "__main__":
    unittest.main()

"""README's "What works today" says exactly what docs/STATUS.md says, feature by feature.

STATUS.md holds the proof: one command per feature, run for real, with its output. The README is
what a stranger reads first. If the two drift apart, the README claims something nobody checked,
so the README's table must list the same features with the same answer, in the same order.
"""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATUS = ROOT / "docs" / "STATUS.md"
README = ROOT / "README.md"
HEADING = "## What works today"


def table(text: str, heading: str) -> list[list[str]]:
    """The rows of the first table under the heading, without the header and separator rows."""
    section = text.split(heading + "\n", 1)[1].split("\n## ", 1)[0]
    rows = []
    for line in section.splitlines():
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if cells[0] == "Feature" or set(cells[0]) <= set("-: "):
            continue
        rows.append(cells)
    return rows


class StatusDocTest(unittest.TestCase):
    def test_readme_lists_the_same_features_with_the_same_answer(self) -> None:
        status = [row[:2] for row in table(STATUS.read_text(encoding="utf-8"), HEADING)]
        readme = [row[:2] for row in table(README.read_text(encoding="utf-8"), HEADING)]
        self.assertGreaterEqual(len(status), 10)
        self.assertEqual(readme, status)

    def test_every_row_names_the_command_that_proves_it(self) -> None:
        for feature, _, command, *_ in table(STATUS.read_text(encoding="utf-8"), HEADING):
            with self.subTest(feature):
                self.assertRegex(command, r"`[^`]+`")

    def test_answers_are_plain(self) -> None:
        answers = {row[1] for row in table(STATUS.read_text(encoding="utf-8"), HEADING)}
        self.assertLessEqual(answers, {"yes", "no", "fake model only", "written, no server"})


if __name__ == "__main__":
    unittest.main()

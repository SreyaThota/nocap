"""Every file in the repository explains a decision by its reason, not by who made it.

A comment like "approved on 29 Nov" tells a reader nothing they can check. The reason itself, or the
dated entry in docs/DECISIONS.md that holds it, does. Private planning notes stay out of the
repository (.gitignore), so nothing in it may point at them either.

Scans every file git tracks, so a new file is covered the day it is added.
"""

import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Written so this file does not match itself.
FORBIDDEN = re.compile(
    "|".join(
        [
            r"\bL" + r"EAD\b",
            r"\bL" + r"ead(?:'s)?\s+(?:decision|wording|\d)",
            r"\bL" + r"ead,\s*\d",
            r"by the L" + r"ead\b",
            r"\[(?:CC|AG|L" + r"EAD|SREYA)\]",
            r"TEAM" + r"LOG",
            r"COORDI" + r"NATION\.md",
        ]
    )
)
# .gitignore must name the private folder to keep it out.
ALLOWED = {".gitignore"}


def tracked_files() -> list[str]:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    return [name for name in out.decode("utf-8").split("\0") if name]


class PublicWordingTest(unittest.TestCase):
    def test_no_tracked_file_names_who_decided(self) -> None:
        files = tracked_files()
        self.assertGreater(len(files), 50)
        hits = []
        for name in files:
            if name in ALLOWED:
                continue
            try:
                text = (ROOT / name).read_text(encoding="utf-8")
            except (UnicodeDecodeError, FileNotFoundError):
                continue  # binary, or deleted in the working tree
            for number, line in enumerate(text.splitlines(), 1):
                if FORBIDDEN.search(line):
                    hits.append(f"{name}:{number}: {line.strip()}")
        self.assertEqual(hits, [])

    def test_the_pattern_catches_what_it_should(self) -> None:
        caught = [
            "# " + "L" + "ead 2026-11-29 00:55: a MINIMUM file ...",
            "(" + "L" + "ead decision, 2026-12-01)",
            "The plan (" + "L" + "ead, 2026-11-29)",
            "approved by the " + "L" + "ead, 28 Nov",
            "x  # " + "L" + "EAD 2026-11-29",
            "[" + "CC] wrote this",
        ]
        missed = ["LeadTimeMeasureType", "leading zeros", "this may lead to a rejection"]
        for line in caught:
            self.assertRegex(line, FORBIDDEN)
        for line in missed:
            self.assertNotRegex(line, FORBIDDEN)


if __name__ == "__main__":
    unittest.main()

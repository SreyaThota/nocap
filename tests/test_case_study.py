"""docs/CASE_STUDY.md and the README only cite what is in the repo.

Every file they name as a source must exist, and the upload-classifier numbers they quote must be
the ones in ml/results.json. NEEDS SREYA markers are left for Sreya and are not checked here.
"""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = [ROOT / "docs" / "CASE_STUDY.md", ROOT / "README.md"]
PATH = re.compile(
    r"(?<![\w/.-])((?:docs|backend|tests|ml|data|infra|contracts|scripts|validator|frontend)/[\w./-]*\w|docker-compose\.yml)"
)


def cited_paths(text: str) -> set[str]:
    return {match.rstrip(".") for match in PATH.findall(text)}


class CitedFilesTest(unittest.TestCase):
    def test_every_cited_file_exists(self) -> None:
        for doc in DOCS:
            missing = sorted(p for p in cited_paths(doc.read_text(encoding="utf-8")) if not (ROOT / p).exists())
            self.assertEqual(missing, [], f"{doc.name} cites files that do not exist")

    def test_the_path_finder_sees_paths_in_text_and_tables(self) -> None:
        self.assertEqual(
            cited_paths("see docs/EVAL.md section 4, `backend/nocap/spend.py`."),
            {"docs/EVAL.md", "backend/nocap/spend.py"},
        )


class ClassifierNumbersTest(unittest.TestCase):
    def test_quoted_numbers_are_the_results(self) -> None:
        results = json.loads((ROOT / "ml" / "results.json").read_text(encoding="utf-8"))
        minilm = " / ".join(f"{results['minilm']['seeds'][s]['macro_f1']:.3f}" for s in ("0", "1", "2"))
        logreg = {f"{v['macro_f1']:.3f}" for v in results["logreg"]["seeds"].values()}
        self.assertEqual(len(logreg), 1, "the docs quote one logistic-regression number for all seeds")
        quoted = f"rules {results['rules']['macro_f1']:.3f}, logistic regression {logreg.pop()}, MiniLM {minilm}"
        for doc in DOCS:
            self.assertIn(quoted, doc.read_text(encoding="utf-8"), doc.name)


if __name__ == "__main__":
    unittest.main()

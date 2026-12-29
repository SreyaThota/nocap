"""Phase H: the upload-classifier dataset and the numbers reported from it.

Runs in the backend venv (no torch): it checks the committed index, the origin split, and that
every number docs/EVAL.md reports for Phase H is the one ml/results.json holds.
"""

from __future__ import annotations

import csv
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ml"))

from dataset import CLASSES, kosit_group, split  # noqa: E402

INDEX = ROOT / "ml" / "data" / "index.csv"
RESULTS = ROOT / "ml" / "results.json"


def rows() -> list[dict[str, str]]:
    with INDEX.open(encoding="utf-8") as file:
        return list(csv.DictReader(file))


class DatasetTest(unittest.TestCase):
    def test_every_row_has_a_known_label_and_unique_bytes(self) -> None:
        index = rows()
        self.assertEqual({r["label"] for r in index} - set(CLASSES), set())
        self.assertEqual(len({r["sha256"] for r in index}), len(index))

    def test_no_real_invoices_only_the_public_and_generated_folders(self) -> None:
        allowed = ("data/samples/", "data/broken/", "ml/data/generated/")
        self.assertEqual([r["path"] for r in rows() if not r["path"].startswith(allowed)], [])

    def test_the_datasheet_counts_are_the_index_counts(self) -> None:
        sheet = (ROOT / "ml" / "DATASHEET.md").read_text(encoding="utf-8")
        for label in CLASSES:
            count = sum(r["label"] == label for r in rows())
            self.assertRegex(sheet, rf"\| {re.escape(label)} \| {count} \|")

    def test_ubl_and_cii_twins_of_one_kosit_case_share_a_group(self) -> None:
        self.assertEqual(kosit_group("01.01a-INVOICE_ubl.xml"), kosit_group("01.01a-INVOICE_uncefact.xml"))
        self.assertNotEqual(kosit_group("01.01a-INVOICE_ubl.xml"), kosit_group("01.02a-INVOICE_ubl.xml"))


class SplitTest(unittest.TestCase):
    def test_a_group_is_never_on_both_sides(self) -> None:
        index = rows()
        train, test = split(index)
        self.assertEqual(sorted(train + test), list(range(len(index))))
        self.assertEqual({index[i]["group"] for i in train} & {index[i]["group"] for i in test}, set())

    def test_the_split_is_the_same_every_time(self) -> None:
        self.assertEqual(split(rows()), split(rows()))

    def test_the_results_were_made_from_this_split(self) -> None:
        results = json.loads(RESULTS.read_text(encoding="utf-8"))
        train, test = split(rows())
        self.assertEqual((results["train"], results["test"]), (len(train), len(test)))


class ReportedNumbersTest(unittest.TestCase):
    """docs/EVAL.md section 4 may only show numbers that ml/results.json holds."""

    def test_eval_table_matches_results(self) -> None:
        results = json.loads(RESULTS.read_text(encoding="utf-8"))
        doc = (ROOT / "docs" / "EVAL.md").read_text(encoding="utf-8")
        section = doc[doc.index("## 4. Upload classifier") :]
        rules = results["rules"]
        self.assertIn(f"| rules (nocap.formats) | {rules['macro_f1']:.3f} | {rules['macro_f1_ci95'][0]:.3f}–", section)
        for method, name in (("logreg", "logistic regression"), ("minilm", "MiniLM + head")):
            for seed, scores in results[method]["seeds"].items():
                low, high = scores["macro_f1_ci95"]
                self.assertIn(f"| {name}, seed {seed} | {scores['macro_f1']:.3f} | {low:.3f}–{high:.3f} |", section)


if __name__ == "__main__":
    unittest.main()

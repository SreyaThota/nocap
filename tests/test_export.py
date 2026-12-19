"""The CSV and PDF exports, built from every result example in the contract."""

import csv
import io
import json
import sys
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from pypdf import PdfReader  # noqa: E402

from nocap.export import CSV_COLUMNS, csv_export, pdf_export  # noqa: E402

EXAMPLES = sorted((ROOT / "contracts" / "examples").glob("result-*.json"))


def load(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def example(name: str) -> dict[str, Any]:
    return load(ROOT / "contracts" / "examples" / name)


def rows(data: bytes) -> list[list[str]]:
    assert data.startswith(b"\xef\xbb\xbf"), "the byte order mark Excel needs"
    return list(csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), delimiter=";"))


def text_of(pdf: bytes) -> str:
    return "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(pdf)).pages)


class CsvTest(unittest.TestCase):
    def test_every_example_one_row_per_finding_or_one_row(self) -> None:
        self.assertGreater(len(EXAMPLES), 10)
        for path in EXAMPLES:
            with self.subTest(path.name):
                result = load(path)
                table = rows(csv_export(result))
                self.assertEqual(table[0], list(CSV_COLUMNS))
                self.assertEqual(len(table) - 1, max(len(result["findings"]), 1))
                for row in table[1:]:
                    self.assertEqual(row[0], result["file"]["name"])
                    self.assertEqual(row[5], result["validation"]["outcome"])

    def test_a_finding_row(self) -> None:
        row = rows(csv_export(example("result-invalid.json")))[1]
        self.assertEqual(
            row[:7],
            ["ubl-no-buyer-reference.xml", "123456XX", "2016-04-04", "[Seller name]", "336.90", "invalid", "BR-DE-15"],
        )
        self.assertEqual(row[7:9], ["error", "other_business_rule"])
        self.assertIn('"Buyer reference"', row[9])
        self.assertTrue(row[10].startswith("Bitten Sie den Absender"))

    def test_no_cell_starts_a_spreadsheet_formula(self) -> None:
        result = example("result-invalid.json")
        result["file"]["name"] = "=HYPERLINK(1).xml"
        result["invoice"]["seller_name"] = "@SUM(A1)"
        result["invoice"]["total_gross"] = "-12.00"
        result["findings"][0]["kosit_message"] = "+cmd"
        row = rows(csv_export(result))[1]
        self.assertEqual((row[0], row[3], row[9]), ("'=HYPERLINK(1).xml", "'@SUM(A1)", "'+cmd"))
        self.assertEqual(row[4], "-12.00")


class PdfTest(unittest.TestCase):
    def test_every_example_gives_a_readable_pdf(self) -> None:
        for path in EXAMPLES:
            with self.subTest(path.name):
                result = load(path)
                text = text_of(pdf_export(result, {}))
                for language in ("de", "en"):
                    self.assertIn(result["summary"][language]["headline"][:30], text)
                self.assertIn(result["file"]["name"], text)
                self.assertIn("Keine Steuerberatung.", text)
                self.assertNotIn("hängen an dieser PDF", text)  # nothing attached

    def test_kosits_reports_are_attached_byte_for_byte(self) -> None:
        reports = {"kosit-report.xml": b"<report/>\r\n", "kosit-report.html": b"<html/>"}
        reader = PdfReader(io.BytesIO(pdf_export(example("result-invalid.json"), reports)))
        self.assertEqual({name: files[0] for name, files in reader.attachments.items()}, reports)
        self.assertIn("BR-DE-15 (error)", text_of(pdf_export(example("result-invalid.json"), reports)))

    def test_many_findings_go_over_several_pages(self) -> None:
        result = example("result-invalid.json")
        result["findings"] = [{**result["findings"][0], "rule_id": f"BR-{i}"} for i in range(80)]
        pdf = pdf_export(result, {})
        self.assertGreater(len(PdfReader(io.BytesIO(pdf)).pages), 1)
        self.assertIn("BR-79 (error)", text_of(pdf))

    def test_letters_helvetica_lacks_lose_the_accent_instead_of_breaking(self) -> None:
        result = example("result-valid.json")
        result["invoice"]["seller_name"] = "Zakłady Žluťoučký – Müller & Co"
        text = text_of(pdf_export(result, {}))
        self.assertIn("Zak?ady Žlutoucký – Müller & Co", text)


if __name__ == "__main__":
    unittest.main()

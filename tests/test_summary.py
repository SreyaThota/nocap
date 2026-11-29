"""The `invoice` block of a result (backend/nocap/summary.py): copied from the parser, never guessed.

Needs pydantic + defusedxml + pypdf from backend/requirements-dev.lock.
"""

import os
import sys
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

try:
    from nocap.cii import parse_cii
    from nocap.formats import detect
    from nocap.model import Invoice, Party, Totals
    from nocap.summary import SPECIFICATIONS, invoice_summary, money, specification
    from nocap.ubl import parse_ubl
except ImportError as exc:  # pragma: no cover - only without the dev lock
    raise unittest.SkipTest(f"needs the locked dependencies (make venv): {exc}") from exc

SAMPLES = ROOT / "data" / "samples" / "xrechnung"
ZUGFERD = ROOT / "data" / "samples" / "zugferd" / "files"
MONEY = ("total_net", "total_vat", "total_gross", "amount_due")


def official_invoices() -> list[tuple[str, Invoice]]:
    files = sorted(SAMPLES.rglob("*.xml")) + sorted(ZUGFERD.rglob("*.pdf"))
    out = []
    for path in files:
        d = detect(path.read_bytes())
        if d.xml is not None and d.syntax is not None:
            out.append((path.name, (parse_ubl if d.syntax == "ubl" else parse_cii)(d.xml)))
    return out


class MoneyTest(unittest.TestCase):
    def test_exact_amounts_get_two_places(self) -> None:
        self.assertEqual(money(Decimal("336.90")), "336.90")
        self.assertEqual(money(Decimal("336.9")), "336.90")
        self.assertEqual(money(Decimal("100")), "100.00")
        self.assertEqual(money(Decimal("-5.5")), "-5.50")
        self.assertEqual(money(Decimal("0")), "0.00")
        self.assertEqual(money(Decimal("12.3400")), "12.34")

    def test_never_rounds(self) -> None:
        self.assertIsNone(money(Decimal("10.005")))
        self.assertIsNone(money(Decimal("0.001")))

    def test_missing_or_unusable(self) -> None:
        self.assertIsNone(money(None))
        self.assertIsNone(money(Decimal("NaN")))
        self.assertIsNone(money(Decimal("Infinity")))
        self.assertIsNone(money(Decimal("1" * 40)))  # beyond the decimal context: refused, not crashed

    def test_no_exponent_notation(self) -> None:
        self.assertEqual(money(Decimal("1E+3")), "1000.00")


class SpecificationTest(unittest.TestCase):
    def test_only_exact_identifiers(self) -> None:
        self.assertEqual(
            specification("urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0"), "XRechnung 3.0"
        )
        self.assertIsNone(specification("urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_2.3"))
        self.assertIsNone(specification("urn:factur-x.eu:1p0:minimum"))
        self.assertIsNone(specification(None))

    def test_every_known_identifier_occurs_in_the_official_samples(self) -> None:
        seen = {detect(p.read_bytes()).customization_id for p in SAMPLES.rglob("*.xml")}
        self.assertLessEqual(set(SPECIFICATIONS), seen)


class SummaryTest(unittest.TestCase):
    def test_copies_the_parsed_fields(self) -> None:
        invoice = Invoice(
            syntax="ubl",
            number="R-1",
            issue_date=date(2026, 1, 2),
            due_date=date(2026, 2, 1),
            currency="EUR",
            buyer_reference="991-01",
            seller=Party(name="S GmbH"),
            buyer=Party(name="B AG"),
            totals=Totals(without_vat=Decimal("100"), vat=Decimal("19"), with_vat=Decimal("119"), payable=Decimal("0")),
        )
        self.assertEqual(
            invoice_summary(invoice),
            {
                "number": "R-1",
                "issue_date": "2026-01-02",
                "due_date": "2026-02-01",
                "currency": "EUR",
                "seller_name": "S GmbH",
                "buyer_name": "B AG",
                "buyer_reference": "991-01",
                "total_net": "100.00",
                "total_vat": "19.00",
                "total_gross": "119.00",
                "amount_due": "0.00",
                "line_count": 0,
            },
        )

    def test_empty_invoice_is_all_none(self) -> None:
        s = invoice_summary(Invoice(syntax="cii"))
        self.assertEqual(s.pop("line_count"), 0)
        self.assertEqual(set(s.values()), {None})

    def test_unreadable_date_stays_none(self) -> None:
        broken = parse_ubl((ROOT / "data/broken/ubl-german-date-format.xml").read_bytes())
        self.assertIn("BT-2", broken.unreadable)
        self.assertIsNone(invoice_summary(broken)["issue_date"])

    def test_official_invoices(self) -> None:
        if not ZUGFERD.exists() and os.environ.get("NOCAP_REQUIRE_SAMPLES") == "1":
            self.fail("ZUGFeRD samples missing (run data/samples/zugferd/fetch.py)")
        invoices = official_invoices()
        self.assertGreaterEqual(len(invoices), 86)
        missing = []
        for name, invoice in invoices:
            s = invoice_summary(invoice)
            missing += [(name, key) for key in MONEY if s[key] is None]
            with self.subTest(name):
                self.assertEqual(s["number"], invoice.number)
                self.assertEqual(s["line_count"], len(invoice.lines))
        # 01.05 has no VAT total (BT-110) at all. The contract's Money is not nullable yet → Proposal 5.
        self.assertEqual(missing, [("01.05_minimal_test_uncefact.xml", "total_vat")])


if __name__ == "__main__":
    unittest.main()

"""UBL parser (backend/nocap/ubl.py) into the internal model (backend/nocap/model.py), on real files.

How we know the parser reads the right elements without trusting the parser:
- 01.01a is checked field by field against values copied by hand from the XML.
- Every official UBL sample was ACCEPTED by KoSIT, so the EN 16931 sum rules hold in it. If the parser
  read a wrong element (the BT-111 tax total, a sub-line, a line-level amount), a sum would break.
  BR-CO-16 (amount due) is not checked: KoSIT tolerates that error in some official samples.
- Each broken UBL file (data/broken, all copies of 01.01a with one edit) changes exactly the field
  its edit touched and nothing else.
- A credit note built from 01.01a (no official UBL credit note exists in the suite) is accepted by
  the pinned KoSIT (Docker test below) and parses to the same invoice, apart from type and due date.

Needs pydantic + defusedxml from backend/requirements-dev.lock; skips without them (tests/ci.py turns
a skip into a failure in CI).
"""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

try:
    from pydantic import ValidationError

    from nocap import safexml
    from nocap.kosit import IMAGE, run_kosit
    from nocap.model import Invoice, Line, Party, Totals, VatBreakdown
    from nocap.ubl import NotUbl, parse_ubl
except ImportError as exc:  # pragma: no cover - only without the dev lock
    raise unittest.SkipTest(f"needs the locked dependencies (make venv): {exc}") from exc

XRECHNUNG = ROOT / "data" / "samples" / "xrechnung"
BROKEN = ROOT / "data" / "broken"
SAMPLE_01_01A = XRECHNUNG / "standard" / "01.01a-INVOICE_ubl.xml"
CENT = Decimal("0.01")

# Copied by hand from data/samples/xrechnung/standard/01.01a-INVOICE_ubl.xml.
EXPECTED_01_01A = Invoice(
    syntax="ubl",
    customization_id="urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0",
    number="123456XX",
    issue_date=date(2016, 4, 4),
    type_code="380",
    currency="EUR",
    buyer_reference="04011000-12345-03",
    seller=Party(
        name="[Seller name]",
        trading_name="[Seller trading name]",
        vat_id="DE 123456789",
        street="[Seller address line 1]",
        city="[Seller city]",
        postcode="12345",
        country="DE",
        email="seller@email.de",
    ),
    buyer=Party(
        name="[Buyer name]", street="[Buyer address line 1]", city="[Buyer city]", postcode="12345", country="DE"
    ),
    totals=Totals(
        line_net=Decimal("314.86"),
        without_vat=Decimal("314.86"),
        vat=Decimal("22.04"),
        with_vat=Decimal("336.9"),
        payable=Decimal("336.9"),
    ),
    vat_breakdown=(
        VatBreakdown(category="S", rate=Decimal("7"), taxable_amount=Decimal("314.86"), tax_amount=Decimal("22.04")),
    ),
    lines=(
        Line(
            id="Zeitschrift [...]",
            name="Zeitschrift [...]",
            quantity=Decimal("1"),
            unit="XPP",
            net_amount=Decimal("288.79"),
            price=Decimal("288.79"),
            vat_category="S",
            vat_rate=Decimal("7"),
        ),
        Line(
            id="Porto + Versandkosten",
            name="Porto + Versandkosten",
            quantity=Decimal("1"),
            unit="XPP",
            net_amount=Decimal("26.07"),
            price=Decimal("26.07"),
            vat_category="S",
            vat_rate=Decimal("7"),
        ),
    ),
)


def changed(invoice: Invoice, **changes: object) -> Invoice:
    """`invoice` with some fields replaced. Keys are dotted paths; numbers index into lists."""
    data = invoice.model_dump(mode="json")  # tuples become lists, so they can be edited
    for key, value in changes.items():
        *path, last = key.split(".")
        target = data
        for part in path:
            target = target[int(part)] if isinstance(target, list) else target[part]
        if isinstance(target, list):
            target[int(last)] = value
        else:
            target[last] = value
    return Invoice.model_validate(data)


def edit(data: bytes, old: str, new: str) -> bytes:
    text = data.decode("utf-8")
    assert text.count(old) == 1, f"edit must match exactly once: {old!r}"
    return text.replace(old, new).encode("utf-8")


def credit_note_from_01_01a() -> bytes:
    """01.01a rewritten as a UBL CreditNote (type 381) with a payment due date (BT-9)."""
    data = SAMPLE_01_01A.read_bytes()
    ns = "urn:oasis:names:specification:ubl:schema:xsd"
    means = "<cbc:PaymentMeansCode>58</cbc:PaymentMeansCode>"
    for old, new in [
        (f'ubl:Invoice xmlns:ubl="{ns}:Invoice-2"', f'ubl:CreditNote xmlns:ubl="{ns}:CreditNote-2"'),
        ("</ubl:Invoice>", "</ubl:CreditNote>"),
        ("<cbc:InvoiceTypeCode>380</cbc:InvoiceTypeCode>", "<cbc:CreditNoteTypeCode>381</cbc:CreditNoteTypeCode>"),
        (means, means + "<cbc:PaymentDueDate>2016-05-04</cbc:PaymentDueDate>"),
    ]:
        data = edit(data, old, new)
    return data.replace(b"cac:InvoiceLine>", b"cac:CreditNoteLine>").replace(
        b"cbc:InvoicedQuantity", b"cbc:CreditedQuantity"
    )


def ubl_samples() -> list[Path]:
    return sorted(XRECHNUNG.rglob("*_ubl.xml"))


def zero(value: Decimal | None) -> Decimal:
    return value if value is not None else Decimal(0)


class OfficialSamplesTest(unittest.TestCase):
    def test_every_official_ubl_sample_parses_with_its_core_fields(self) -> None:
        files = ubl_samples()
        self.assertEqual(len(files), 45)
        for path in files:
            with self.subTest(path.relative_to(XRECHNUNG).as_posix()):
                inv = parse_ubl(path.read_bytes())
                self.assertEqual(inv.unreadable, ())
                self.assertEqual(inv.syntax, "ubl")
                # Mandatory in EN 16931 (cardinality 1..1 / 1..n), so a sample KoSIT accepted has them.
                for field in ("number", "issue_date", "type_code", "currency", "customization_id"):
                    self.assertIsNotNone(getattr(inv, field), field)
                self.assertIsNotNone(inv.seller.name)
                self.assertIsNotNone(inv.seller.country)
                self.assertIsNotNone(inv.buyer.name)
                for field in ("line_net", "without_vat", "with_vat", "payable"):
                    self.assertIsNotNone(getattr(inv.totals, field), field)
                self.assertGreater(len(inv.lines), 0)
                self.assertGreater(len(inv.vat_breakdown), 0)

    def test_en16931_sum_rules_hold_on_every_accepted_sample(self) -> None:
        for path in ubl_samples():
            with self.subTest(path.relative_to(XRECHNUNG).as_posix()):
                inv = parse_ubl(path.read_bytes())
                t = inv.totals
                allowances = [a.amount for a in inv.allowances_charges if a.is_charge is False]
                charges = [a.amount for a in inv.allowances_charges if a.is_charge is True]
                # BR-CO-10: sum of line net amounts = BT-106
                self.assertEqual(sum(zero(line.net_amount) for line in inv.lines), t.line_net)
                # BR-CO-11 / BR-CO-12: document allowances / charges = BT-107 / BT-108
                self.assertEqual(sum(map(zero, allowances)), zero(t.allowances))
                self.assertEqual(sum(map(zero, charges)), zero(t.charges))
                # BR-CO-13: BT-109 = BT-106 - BT-107 + BT-108
                self.assertEqual(zero(t.line_net) - zero(t.allowances) + zero(t.charges), t.without_vat)
                # BR-CO-14: BT-110 = sum of BT-117
                self.assertEqual(sum(zero(v.tax_amount) for v in inv.vat_breakdown), zero(t.vat))
                # BR-CO-15: BT-112 = BT-109 + BT-110, rounded to cents as the KoSIT schematron does
                self.assertEqual((zero(t.without_vat) + zero(t.vat)).quantize(CENT), zero(t.with_vat).quantize(CENT))

    def test_01_01a_field_by_field(self) -> None:
        self.assertEqual(parse_ubl(SAMPLE_01_01A.read_bytes()), EXPECTED_01_01A)

    def test_tax_currency_total_is_not_bt_110(self) -> None:
        # 02.01a has BT-6 = GBP: a second TaxTotal in GBP (BT-111) after the EUR one (BT-110).
        # Both say 2048.44, so change each in turn to see which one the parser reads.
        data = (XRECHNUNG / "standard" / "02.01a-INVOICE_ubl.xml").read_bytes()
        bt111 = '<cbc:TaxAmount currencyID="GBP">2048.44</cbc:TaxAmount>'
        # The TaxTotal's own amount, not its subtotal's; the official file keeps upstream CRLF line ends.
        bt110 = '<cac:TaxTotal>\r\n    <cbc:TaxAmount currencyID="EUR">2048.44</cbc:TaxAmount>'
        self.assertEqual(parse_ubl(data).totals.vat, Decimal("2048.44"))
        self.assertEqual(
            parse_ubl(edit(data, bt111, bt111.replace("2048.44", "9999.99"))).totals.vat, Decimal("2048.44")
        )
        self.assertEqual(
            parse_ubl(edit(data, bt110, bt110.replace("2048.44", "1111.11"))).totals.vat, Decimal("1111.11")
        )
        # Order must not matter: move the GBP total (now 9999.99) in front of the EUR one.
        gbp_total = f"<cac:TaxTotal>\r\n    {bt111}\r\n  </cac:TaxTotal>\r\n  "
        moved = edit(data, gbp_total, "")
        moved = edit(moved, "<cac:TaxTotal>", gbp_total.replace("2048.44", "9999.99") + "<cac:TaxTotal>")
        self.assertLess(moved.index(b'"GBP">9999.99'), moved.index(b'"EUR">2048.44'))
        self.assertEqual(parse_ubl(moved).totals.vat, Decimal("2048.44"))

    def test_extension_sub_lines_are_not_invoice_lines(self) -> None:
        inv = parse_ubl((XRECHNUNG / "extension" / "04.01a-INVOICE_ubl.xml").read_bytes())
        ids = [line.id for line in inv.lines]
        self.assertIn("1", ids)
        self.assertNotIn("1 1", ids)
        self.assertNotIn("1 1 1", ids)


class BrokenFilesTest(unittest.TestCase):
    """Each broken UBL file changes exactly the field its edit touched."""

    EXPECTED_CHANGES: dict[str, dict[str, object]] = {
        "ubl-no-buyer-reference": {"buyer_reference": None},
        "ubl-no-invoice-number": {"number": None},
        "ubl-german-date-format": {"issue_date": None, "unreadable": ("BT-2",)},
        "ubl-unknown-invoice-type": {"type_code": "999"},
        # BT-110 is found by currency; with BT-5 = EURO no TaxTotal matches, so the parser falls
        # back to the only TaxTotal with a breakdown. KoSIT reports the currency error, not us.
        "ubl-unknown-currency": {"currency": "EURO"},
        "ubl-no-seller-city": {"seller.city": None},
        "ubl-no-seller-email": {"seller.email": None},
        "ubl-no-seller-vat-id": {"seller.vat_id": None},
        "ubl-no-payment-instructions": {},  # payment means are not in the model
        # The parser reports what the file says, never a recomputed value.
        "ubl-line-total-mismatch": {"lines.1.net_amount": Decimal("26.08")},
        "ubl-wrong-vat-amount": {"vat_breakdown.0.tax_amount": Decimal("22.05")},
        "ubl-vat-id-without-country-code": {"seller.vat_id": "123456789"},
        "ubl-wrong-net-total": {"totals.without_vat": Decimal("314.87")},
        "ubl-exemption-reason-on-standard-rate": {},  # exemption reasons are not in the model
        "ubl-malformed-skonto": {},  # payment terms are not in the model
        "ubl-no-buyer-city": {"buyer.city": None},
        # Only the legal name (BT-27, BT-44) goes; the seller trading name (BT-28) stays.
        "ubl-no-seller-name": {"seller.name": None},
        "ubl-no-buyer-name": {"buyer.name": None},
        "ubl-negative-item-price": {"lines.1.price": Decimal("-26.07")},
        "ubl-buyer-country-three-letters": {"buyer.country": "DEU"},
        "ubl-no-payable-amount": {"totals.payable": None},
        # The parser reads currencyID only to pick the VAT total (BT-110), never on BT-115.
        "ubl-amount-without-currency": {},
        "ubl-line-with-two-notes": {},  # invoice line notes are not in the model
        # 6 base_edits make a valid K invoice, then the buyer VAT id goes again: 01.01a's buyer has
        # none, so buyer.vat_id stays None. The delivery (BT-72, BG-15) is not in the model.
        "ubl-intra-community-without-buyer-vat-id": {
            "buyer.country": "FR",
            "totals.vat": Decimal("0.00"),
            "totals.with_vat": Decimal("314.86"),
            "totals.payable": Decimal("314.86"),
            "vat_breakdown.0.category": "K",
            "vat_breakdown.0.rate": Decimal("0"),
            "vat_breakdown.0.tax_amount": Decimal("0.00"),
            "lines.0.vat_category": "K",
            "lines.0.vat_rate": Decimal("0"),
            "lines.1.vat_category": "K",
            "lines.1.vat_rate": Decimal("0"),
        },
    }
    # Built from another sample because 01.01a has no invoicing period (BG-14), no VAT category E,
    # AE, O or Z and no line price with 4 decimals. The model has neither an invoicing period nor
    # exemption reasons, so those files must parse exactly like their source; the AE, O, Z and
    # three-decimals files differ only where they were edited.
    OTHER_SOURCE = {
        "ubl-invoice-period-end-before-start": "xrechnung/standard/01.05a-INVOICE_ubl.xml",
        "ubl-exempt-without-reason": "xrechnung/standard/02.02a-INVOICE_ubl.xml",
        "ubl-reverse-charge-without-buyer-vat-id": "xrechnung/standard/01.21a-INVOICE_ubl.xml",
        "ubl-not-subject-to-vat-with-seller-vat-id": "xrechnung/standard/01.04a-INVOICE_ubl.xml",
        "ubl-zero-rated-line-with-vat-rate": "xrechnung/standard/03.06a-INVOICE_ubl.xml",
        "ubl-line-amount-with-three-decimals": "xrechnung/standard/03.01a-INVOICE_ubl.xml",
        # Sub lines of the extension are not in the model, so the file parses like 04.02a.
        "ubl-extension-subline-without-vat": "xrechnung/extension/04.02a-INVOICE_ubl.xml",
    }
    OTHER_SOURCE_CHANGES: dict[str, dict[str, object]] = {
        "ubl-reverse-charge-without-buyer-vat-id": {"buyer.vat_id": None},
        "ubl-not-subject-to-vat-with-seller-vat-id": {"seller.vat_id": "DE123456789"},
        # The third line (ID 3) is the one with VAT category Z.
        "ubl-zero-rated-line-with-vat-rate": {"lines.2.vat_rate": Decimal("19.00")},
        # The fifth line (ID 2.1): 328 kWh x 0.0405 EUR, not rounded.
        "ubl-line-amount-with-three-decimals": {"lines.4.net_amount": Decimal("13.284")},
    }

    def test_every_broken_ubl_file_is_covered(self) -> None:
        cases = json.loads((BROKEN / "cases.json").read_text(encoding="utf-8"))["cases"]
        ubl = {c["id"] for c in cases if c["id"].startswith("ubl-")}
        self.assertEqual(ubl, set(self.EXPECTED_CHANGES) | set(self.OTHER_SOURCE) | {"ubl-truncated"})
        for c in cases:
            if c["id"] in ubl:
                expected = self.OTHER_SOURCE.get(c["id"], "xrechnung/standard/01.01a-INVOICE_ubl.xml")
                self.assertEqual(c["source"], expected, c["id"])

    def test_broken_file_from_another_sample_parses_like_its_source(self) -> None:
        self.assertLessEqual(set(self.OTHER_SOURCE_CHANGES), set(self.OTHER_SOURCE))
        for case, source in self.OTHER_SOURCE.items():
            with self.subTest(case):
                original = parse_ubl((ROOT / "data" / "samples" / source).read_bytes())
                expected = changed(original, **self.OTHER_SOURCE_CHANGES.get(case, {}))
                self.assertEqual(parse_ubl((BROKEN / f"{case}.xml").read_bytes()), expected)

    def test_each_broken_file_differs_from_01_01a_only_where_it_was_edited(self) -> None:
        for case, changes in self.EXPECTED_CHANGES.items():
            with self.subTest(case):
                expected = changed(EXPECTED_01_01A, **changes)
                self.assertEqual(parse_ubl((BROKEN / f"{case}.xml").read_bytes()), expected)

    def test_truncated_file_is_not_parsed(self) -> None:
        with self.assertRaises(safexml.ParseError):
            parse_ubl((BROKEN / "ubl-truncated.xml").read_bytes())


class UnreadableAndHostileTest(unittest.TestCase):
    def test_present_but_unreadable_amount_is_none_and_named(self) -> None:
        data = SAMPLE_01_01A.read_bytes()
        for bad in ("336,90", "1e3", "NaN", "336.90 EUR", "Infinity"):
            with self.subTest(bad):
                tag = '<cbc:PayableAmount currencyID="EUR">{}</cbc:PayableAmount>'
                inv = parse_ubl(edit(data, tag.format("336.9"), tag.format(bad)))
                self.assertIsNone(inv.totals.payable)
                self.assertEqual(inv.unreadable, ("BT-115",))
        # xs:decimal forms that are fine
        for good, value in (("+336.90", "336.90"), ("336.", "336"), (".5", "0.5")):
            with self.subTest(good):
                inv = parse_ubl(edit(data, ">336.9</cbc:PayableAmount>", f">{good}</cbc:PayableAmount>"))
                self.assertEqual(inv.totals.payable, Decimal(value))
                self.assertEqual(inv.unreadable, ())

    def test_unreadable_charge_indicator_keeps_the_amount_and_names_both_bts(self) -> None:
        data = (XRECHNUNG / "standard" / "02.01a-INVOICE_ubl.xml").read_bytes()  # one charge, one allowance
        tag = "<cbc:ChargeIndicator>{}</cbc:ChargeIndicator>"
        for bad in ("nein", "False", "no", "2", "true false"):  # xs:boolean is lower case true/false/1/0 only
            with self.subTest(bad):
                inv = parse_ubl(edit(data, tag.format("false"), tag.format(bad)))
                charge, allowance = inv.allowances_charges
                self.assertIs(charge.is_charge, True)
                self.assertIsNone(allowance.is_charge)  # never guessed as allowance or charge
                self.assertEqual((allowance.amount, allowance.reason), (Decimal("0"), "Fixed long term"))
                self.assertEqual(inv.unreadable, ("BG-20/BG-21",))
        # With the indicator unreadable, a broken amount or rate names both BTs it could be.
        allowance_block = "\r\n".join(  # the official sample uses CRLF
            [
                "Fixed long term</cbc:AllowanceChargeReason>",
                "      <cbc:MultiplierFactorNumeric>0</cbc:MultiplierFactorNumeric>",
                '      <cbc:Amount currencyID="EUR">{}</cbc:Amount>',
                '      <cbc:BaseAmount currencyID="EUR">0</cbc:BaseAmount>',
                "      <cac:TaxCategory>",
                "      <cbc:ID>E</cbc:ID>",
                "          <cbc:Percent>{}</cbc:Percent>",
            ]
        )
        broken = edit(data, tag.format("false"), tag.format("nein"))
        broken = edit(broken, allowance_block.format("0", "0"), allowance_block.format("0,00", "0 %"))
        inv = parse_ubl(broken)
        self.assertIsNone(inv.allowances_charges[1].amount)
        self.assertEqual(inv.unreadable, ("BG-20/BG-21", "BT-92/BT-99", "BT-96/BT-103"))
        # xs:boolean forms that are fine; an empty element counts as missing, like every other field
        for good, value in (("0", False), ("1", True), (" false ", False), ("", None)):
            with self.subTest(good):
                inv = parse_ubl(edit(data, tag.format("false"), tag.format(good)))
                self.assertIs(inv.allowances_charges[1].is_charge, value)
                self.assertEqual(inv.unreadable, ())

    def test_impossible_or_non_iso_dates_are_unreadable(self) -> None:
        data = SAMPLE_01_01A.read_bytes()
        for bad in ("2016-02-30", "20160404", "2016-W14-1", "04.04.2016"):
            with self.subTest(bad):
                inv = parse_ubl(edit(data, ">2016-04-04</cbc:IssueDate>", f">{bad}</cbc:IssueDate>"))
                self.assertIsNone(inv.issue_date)
                self.assertEqual(inv.unreadable, ("BT-2",))

    def test_unreadable_lists_each_bt_once_in_document_order(self) -> None:
        data = SAMPLE_01_01A.read_bytes()
        data = edit(data, ">2016-04-04</cbc:IssueDate>", ">heute</cbc:IssueDate>")
        data = data.replace(b'currencyID="EUR">288.79<', b'currencyID="EUR">288,79<')  # BT-131 and BT-146
        data = data.replace(b'currencyID="EUR">26.07<', b'currencyID="EUR">26,07<')
        self.assertEqual(parse_ubl(data).unreadable, ("BT-2", "BT-131", "BT-146"))

    def test_cii_and_other_roots_are_refused(self) -> None:
        with self.assertRaises(NotUbl):
            parse_ubl((XRECHNUNG / "standard" / "01.01a-INVOICE_uncefact.xml").read_bytes())
        with self.assertRaises(NotUbl):
            parse_ubl((BROKEN / "not-an-invoice.xml").read_bytes())

    def test_hostile_xml_is_refused_before_parsing(self) -> None:
        bomb = (
            b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;">]>'
            b'<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2">&b;</Invoice>'
        )
        with self.assertRaises(safexml.DefusedXmlException):
            parse_ubl(bomb)

    def test_model_is_frozen_and_rejects_invented_fields(self) -> None:
        with self.assertRaises(ValidationError):
            Invoice(syntax="ubl", made_up="x")  # type: ignore[call-arg]  # the invented field is the point
        with self.assertRaises(ValidationError):
            EXPECTED_01_01A.number = "other"  # type: ignore[misc]  # writing to a frozen model is the point


class CreditNoteTest(unittest.TestCase):
    def test_credit_note_parses_like_the_invoice_it_was_built_from(self) -> None:
        inv = parse_ubl(credit_note_from_01_01a())
        self.assertEqual(inv, changed(EXPECTED_01_01A, type_code="381", due_date=date(2016, 5, 4)))

    def test_invoice_ignores_payment_means_due_date(self) -> None:
        # In an Invoice, BT-9 is cbc:DueDate; PaymentMeans/PaymentDueDate is a CreditNote-only path.
        data = edit(
            SAMPLE_01_01A.read_bytes(),
            "<cbc:PaymentMeansCode>58</cbc:PaymentMeansCode>",
            "<cbc:PaymentMeansCode>58</cbc:PaymentMeansCode><cbc:PaymentDueDate>2016-05-04</cbc:PaymentDueDate>",
        )
        self.assertIsNone(parse_ubl(data).due_date)


def docker_available() -> bool:
    if shutil.which("docker") is None:
        return False
    return subprocess.run(["docker", "info"], capture_output=True).returncode == 0


@unittest.skipUnless(docker_available(), "Docker is not available")
class CreditNoteKositTest(unittest.TestCase):
    """The synthetic credit note is a real one: the pinned KoSIT accepts it as a UBL CreditNote."""

    @classmethod
    def setUpClass(cls) -> None:
        subprocess.run(
            ["docker", "build", "-q", "-t", IMAGE, str(ROOT / "validator")],
            check=True,
            capture_output=True,
            timeout=600,
        )

    def test_kosit_accepts_the_synthetic_credit_note(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "credit-note.xml")
            path.write_bytes(credit_note_from_01_01a())
            run = run_kosit(path)
        self.assertEqual(run.report.scenario, "EN16931 XRechnung (UBL CreditNote)")
        self.assertEqual(run.report.assessment, "accept")
        self.assertEqual(run.report.counts["error"], 0)


if __name__ == "__main__":
    unittest.main()

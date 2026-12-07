"""CII parser (backend/nocap/cii.py) into the same model as UBL, on real files.

How we know the parser reads the right elements without trusting the parser:
- The KoSIT suite has most invoices twice, once in UBL and once in CII. The UBL parser is already
  tested, so each CII twin must parse to the same invoice. The few differences that remain are in
  the official files themselves (listed below with what the files say), not in the parsers.
- Every official CII sample was ACCEPTED by KoSIT, so the EN 16931 sum rules hold in it, as in
  tests/test_ubl.py. BR-CO-16 (amount due) is left out for the same reason as there.
- Each broken CII file (data/broken, copies of 01.01a CII with one edit) changes exactly the field
  its edit touched and nothing else; the one built from another sample parses exactly like it.
- The XML inside every pinned ZUGFeRD PDF (53 FeRD invoices + 4 MINIMUM / BASIC-WL) parses with
  nothing unreadable, and the sum rules hold in the BASIC / EN16931 / EXTENDED ones.

Needs pydantic + defusedxml + pypdf from backend/requirements-dev.lock; skips without them
(tests/ci.py turns a skip into a failure in CI). The ZUGFeRD tests need the download
(`python data/samples/zugferd/fetch.py`) and fail instead of skipping when NOCAP_REQUIRE_SAMPLES=1.
"""

import importlib.util
import json
import os
import sys
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

try:
    # The UBL test's expected 01.01a and edit helpers; test_ubl skips by itself without the dependencies.
    from test_ubl import EXPECTED_01_01A, changed, edit

    from nocap import safexml
    from nocap.cii import NotCii, parse_cii
    from nocap.formats import detect
    from nocap.model import Invoice
    from nocap.ubl import parse_ubl
except ImportError as exc:  # pragma: no cover - only without the dev lock
    raise unittest.SkipTest(f"needs the locked dependencies (make venv): {exc}") from exc

XRECHNUNG = ROOT / "data" / "samples" / "xrechnung"
BROKEN = ROOT / "data" / "broken"
ZUGFERD = ROOT / "data" / "samples" / "zugferd"
SAMPLE_01_01A = XRECHNUNG / "standard" / "01.01a-INVOICE_uncefact.xml"
CENT = Decimal("0.01")

_spec = importlib.util.spec_from_file_location("zugferd_fetch", ZUGFERD / "fetch.py")
assert _spec is not None and _spec.loader is not None
fetch = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fetch)

# 01.01a CII says the same as 01.01a UBL (checked by hand against both files).
EXPECTED_01_01A_CII = changed(EXPECTED_01_01A, syntax="cii")

# Where a UBL/CII twin pair really says different things. Each entry: field → (UBL value, CII value),
# copied from the two files. Everything not listed here must be equal.
TWIN_DIFFERENCES: dict[str, dict[str, tuple[object, object]]] = {
    # UBL seller address is "[Seller street]" / "[Seller city]", CII uses "[Street]" / "[City]".
    "standard/01.20a": {"seller.street": ("[Seller street]", "[Street]"), "seller.city": ("[Seller city]", "[City]")},
    "standard/01.21a": {"seller.vat_id": ("DE 123456789", "DE152338654")},
    # UBL has a buyer PartyName, CII no TradingBusinessName.
    "standard/03.01a": {"buyer.trading_name": ("[Buyer name]", None)},
    # UBL swaps city and post code (CityName 12345, PostalZone Testhausen); CII has them right.
    "standard/03.06a": {
        "seller.city": ("12345", "Testhausen"),
        "seller.postcode": ("Testhausen", "12345"),
        "buyer.city": ("12345", "Testhausen"),
        "buyer.postcode": ("Testhausen", "12345"),
    },
    # UBL: RegistrationName "[Buyer trading name]", PartyName "[Buyer name]"; CII the other way round.
    **{
        f"technical-cases/cius/01.0{n}_comprehensive_test": {
            "buyer.name": ("[Buyer trading name]", "[Buyer name]"),
            "buyer.trading_name": ("[Buyer name]", "[Buyer trading name]"),
        }
        for n in range(1, 5)
    },
}

# Optional totals that one syntax writes as 0 and the other leaves out; equal for the comparison.
_OPTIONAL_TOTALS = ("allowances", "charges", "vat", "prepaid", "rounding")


def cii_samples() -> list[Path]:
    return sorted(XRECHNUNG.rglob("*_uncefact.xml"))


def zero(value: Decimal | None) -> Decimal:
    return value if value is not None else Decimal(0)


def flat(data: object, prefix: str = "") -> dict[str, object]:
    """{'seller.city': ..., 'lines.0.price': ...}; Decimals stay Decimals, so 100 == 100.0000."""
    if isinstance(data, dict):
        return {k: v for key, value in data.items() for k, v in flat(value, f"{prefix}{key}.").items()}
    if isinstance(data, list | tuple):
        out: dict[str, object] = {f"{prefix}len": len(data)}
        for i, value in enumerate(data):
            out.update(flat(value, f"{prefix}{i}."))
        return out
    return {prefix[:-1]: data}


def comparable(invoice: Invoice) -> dict[str, object]:
    data = flat(invoice.model_dump(exclude={"syntax"}))
    for name in _OPTIONAL_TOTALS:
        value = data[f"totals.{name}"]
        assert value is None or isinstance(value, Decimal), (name, value)
        data[f"totals.{name}"] = zero(value)
    return data


def assert_sum_rules(test: unittest.TestCase, inv: Invoice, skip: frozenset[str] = frozenset()) -> None:
    t = inv.totals
    allowances = [a.amount for a in inv.allowances_charges if a.is_charge is False]
    charges = [a.amount for a in inv.allowances_charges if a.is_charge is True]
    rules = {
        "BR-CO-10": (sum(zero(line.net_amount) for line in inv.lines), t.line_net),
        "BR-CO-11": (sum(map(zero, allowances)), zero(t.allowances)),
        "BR-CO-12": (sum(map(zero, charges)), zero(t.charges)),
        "BR-CO-13": (zero(t.line_net) - zero(t.allowances) + zero(t.charges), t.without_vat),
        "BR-CO-14": (sum(zero(v.tax_amount) for v in inv.vat_breakdown), zero(t.vat)),
        # rounded to cents as the KoSIT schematron does
        "BR-CO-15": ((zero(t.without_vat) + zero(t.vat)).quantize(CENT), zero(t.with_vat).quantize(CENT)),
    }
    for rule, (left, right) in rules.items():
        if rule not in skip:
            test.assertEqual(left, right, rule)


class OfficialSamplesTest(unittest.TestCase):
    def test_every_official_cii_sample_parses_with_its_core_fields(self) -> None:
        files = cii_samples()
        self.assertEqual(len(files), 41)
        for path in files:
            with self.subTest(path.relative_to(XRECHNUNG).as_posix()):
                inv = parse_cii(path.read_bytes())
                self.assertEqual(inv.unreadable, ())
                self.assertEqual(inv.syntax, "cii")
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
        for path in cii_samples():
            with self.subTest(path.relative_to(XRECHNUNG).as_posix()):
                assert_sum_rules(self, parse_cii(path.read_bytes()))

    def test_01_01a_field_by_field(self) -> None:
        self.assertEqual(parse_cii(SAMPLE_01_01A.read_bytes()), EXPECTED_01_01A_CII)

    def test_ubl_and_cii_twins_parse_to_the_same_invoice(self) -> None:
        seen = set()
        for cii in cii_samples():
            ubl = cii.with_name(cii.name.replace("_uncefact", "_ubl"))
            if not ubl.exists():  # extension/04.05a exists only in CII
                continue
            key = cii.relative_to(XRECHNUNG).as_posix().removesuffix("_uncefact.xml").removesuffix("-INVOICE")
            seen.add(key)
            with self.subTest(key):
                a, b = comparable(parse_ubl(ubl.read_bytes())), comparable(parse_cii(cii.read_bytes()))
                differences = {k: (a.get(k), b.get(k)) for k in a.keys() | b.keys() if a.get(k) != b.get(k)}
                self.assertEqual(differences, TWIN_DIFFERENCES.get(key, {}))
        self.assertEqual(len(seen), 40)
        self.assertLessEqual(TWIN_DIFFERENCES.keys(), seen)  # no stale entry for a file that isn't there

    def test_tax_currency_total_is_not_bt_110(self) -> None:
        # 02.01a has BT-6 = GBP: TaxTotalAmount in EUR (BT-110) and in GBP (BT-111), both 2048.44.
        data = (XRECHNUNG / "standard" / "02.01a-INVOICE_uncefact.xml").read_bytes()
        eur = '<ram:TaxTotalAmount currencyID="EUR">2048.44</ram:TaxTotalAmount>'
        gbp = '<ram:TaxTotalAmount currencyID="GBP">2048.44</ram:TaxTotalAmount>'
        self.assertEqual(parse_cii(data).totals.vat, Decimal("2048.44"))
        self.assertEqual(parse_cii(edit(data, gbp, gbp.replace("2048.44", "9999.99"))).totals.vat, Decimal("2048.44"))
        self.assertEqual(parse_cii(edit(data, eur, eur.replace("2048.44", "1111.11"))).totals.vat, Decimal("1111.11"))
        # Order must not matter: GBP (now 9999.99) first.
        swapped = (
            edit(data, eur, "@@")
            .replace(gbp.encode(), eur.encode())
            .replace(b"@@", gbp.replace("2048.44", "9999.99").encode())
        )
        self.assertLess(swapped.index(b'"GBP">9999.99'), swapped.index(b'"EUR">2048.44'))
        self.assertEqual(parse_cii(swapped).totals.vat, Decimal("2048.44"))

    def test_lone_tax_total_without_vat_breakdown_amount_stays_missing(self) -> None:
        # cius/01.05 (KoSIT-accepted) has no TaxTotalAmount at all: BT-110 is 0..1 in EN 16931.
        inv = parse_cii((XRECHNUNG / "technical-cases" / "cius" / "01.05_minimal_test_uncefact.xml").read_bytes())
        self.assertIsNone(inv.totals.vat)
        self.assertEqual(inv.unreadable, ())


class BrokenFilesTest(unittest.TestCase):
    """Each broken CII file changes exactly the field its edit touched."""

    EXPECTED_CHANGES: dict[str, dict[str, object]] = {
        "cii-no-buyer-reference": {"buyer_reference": None},
        "cii-iso-date-format": {"issue_date": None, "unreadable": ("BT-2",)},
        # No TaxTotalAmount in EURO; the only one there is (EUR) is still read as BT-110.
        "cii-unknown-currency": {"currency": "EURO"},
        "cii-no-seller-vat-id": {"seller.vat_id": None},
        "cii-grand-total-mismatch": {"totals.with_vat": Decimal("336.99")},
        "cii-no-seller-postcode": {"seller.postcode": None},
        "cii-wrong-vat-rate": {"vat_breakdown.0.rate": Decimal("19")},
        "cii-no-buyer-postcode": {"buyer.postcode": None},
        "cii-line-period-end-before-start": {},  # line periods are not in the model
        "cii-seller-e-address-without-scheme": {},  # electronic addresses are not in the model
        # The second contact comes after the first, and the model reads the seller's first contact.
        "cii-seller-with-two-contacts": {},
        # ZUGFeRD EN 16931: BT-24 is the profile's id instead of XRechnung's, plus one value.
        "zugferd-en16931-unknown-payment-means-code": {"customization_id": "urn:cen.eu:en16931:2017"},
        "zugferd-en16931-line-period-end-before-start": {"customization_id": "urn:cen.eu:en16931:2017"},
        "zugferd-en16931-seller-with-two-contacts": {"customization_id": "urn:cen.eu:en16931:2017"},
        # The same 6 base_edits as the UBL K file, then the buyer VAT id goes again: 01.01a's buyer
        # has none, so buyer.vat_id stays None. The delivery (BT-72, BG-15) is not in the model.
        "cii-intra-community-without-buyer-vat-id": {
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
        # The same K file as ZUGFeRD EN 16931: the BT-24 edit is its 7th base_edit.
        "zugferd-en16931-intra-community-without-buyer-vat-id": {
            "customization_id": "urn:cen.eu:en16931:2017",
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

    # Built from another sample because 01.01a has no VAT category E, AE, O or Z, and no prices with
    # 4 decimals (03.01a has them). The model has no exemption reasons, so the E file must parse
    # exactly like its source; the others differ only where they were edited.
    OTHER_SOURCE = {
        "cii-exempt-without-reason": "xrechnung/standard/02.02a-INVOICE_uncefact.xml",
        "cii-reverse-charge-without-buyer-vat-id": "xrechnung/standard/01.21a-INVOICE_uncefact.xml",
        "cii-not-subject-to-vat-with-seller-vat-id": "xrechnung/standard/01.04a-INVOICE_uncefact.xml",
        "cii-zero-rated-line-with-vat-rate": "xrechnung/standard/03.06a-INVOICE_uncefact.xml",
        "cii-line-amount-with-three-decimals": "xrechnung/standard/03.01a-INVOICE_uncefact.xml",
        "zugferd-en16931-reverse-charge-without-buyer-vat-id": "xrechnung/standard/01.21a-INVOICE_uncefact.xml",
        "zugferd-en16931-not-subject-to-vat-with-seller-vat-id": "xrechnung/standard/01.04a-INVOICE_uncefact.xml",
        "zugferd-en16931-zero-rated-line-with-vat-rate": "xrechnung/standard/03.06a-INVOICE_uncefact.xml",
        "zugferd-en16931-line-amount-with-three-decimals": "xrechnung/standard/03.01a-INVOICE_uncefact.xml",
    }
    OTHER_SOURCE_CHANGES: dict[str, dict[str, object]] = {
        "cii-reverse-charge-without-buyer-vat-id": {"buyer.vat_id": None},
        "cii-not-subject-to-vat-with-seller-vat-id": {"seller.vat_id": "DE123456789"},
        # The third line (LineID 3) is the one with VAT category Z.
        "cii-zero-rated-line-with-vat-rate": {"lines.2.vat_rate": Decimal("19.00")},
        # The fifth line (LineID 2.1) is the edited one, as in UBL.
        "cii-line-amount-with-three-decimals": {"lines.4.net_amount": Decimal("13.284")},
        "zugferd-en16931-reverse-charge-without-buyer-vat-id": {
            "buyer.vat_id": None,
            "customization_id": "urn:cen.eu:en16931:2017",
        },
        "zugferd-en16931-not-subject-to-vat-with-seller-vat-id": {
            "seller.vat_id": "DE123456789",
            "customization_id": "urn:cen.eu:en16931:2017",
        },
        "zugferd-en16931-zero-rated-line-with-vat-rate": {
            "lines.2.vat_rate": Decimal("19.00"),
            "customization_id": "urn:cen.eu:en16931:2017",
        },
        "zugferd-en16931-line-amount-with-three-decimals": {
            "lines.4.net_amount": Decimal("13.284"),
            "customization_id": "urn:cen.eu:en16931:2017",
        },
    }

    def test_every_broken_cii_file_is_covered(self) -> None:
        cases = json.loads((BROKEN / "cases.json").read_text(encoding="utf-8"))["cases"]
        cii = {c["id"] for c in cases if c["id"].startswith(("cii-", "zugferd-"))}
        self.assertEqual(cii, set(self.EXPECTED_CHANGES) | set(self.OTHER_SOURCE))
        for c in cases:
            if c["id"] in cii:
                expected = self.OTHER_SOURCE.get(c["id"], "xrechnung/standard/01.01a-INVOICE_uncefact.xml")
                self.assertEqual(c["source"], expected, c["id"])

    def test_broken_file_from_another_sample_parses_like_its_source(self) -> None:
        self.assertLessEqual(set(self.OTHER_SOURCE_CHANGES), set(self.OTHER_SOURCE))
        for case, source in self.OTHER_SOURCE.items():
            with self.subTest(case):
                original = parse_cii((ROOT / "data" / "samples" / source).read_bytes())
                expected = changed(original, **self.OTHER_SOURCE_CHANGES.get(case, {}))
                self.assertEqual(parse_cii((BROKEN / f"{case}.xml").read_bytes()), expected)

    def test_each_broken_file_differs_from_01_01a_only_where_it_was_edited(self) -> None:
        for case, changes in self.EXPECTED_CHANGES.items():
            with self.subTest(case):
                expected = changed(EXPECTED_01_01A_CII, **changes)
                self.assertEqual(parse_cii((BROKEN / f"{case}.xml").read_bytes()), expected)


class DatesAndUnreadableTest(unittest.TestCase):
    ISSUE = '<udt:DateTimeString format="102">20160404</udt:DateTimeString>'

    def issue_date_edit(self, new: str) -> Invoice:
        return parse_cii(edit(SAMPLE_01_01A.read_bytes(), self.ISSUE, new))

    def test_only_format_102_dates_are_read(self) -> None:
        for bad in (
            '<udt:DateTimeString format="102">20160230</udt:DateTimeString>',  # no 30 February
            '<udt:DateTimeString format="102">2016-04-04</udt:DateTimeString>',
            '<udt:DateTimeString format="102">04.04.2016</udt:DateTimeString>',
            '<udt:DateTimeString format="203">201604041200</udt:DateTimeString>',  # other format code
            '<udt:DateTimeString format="610">201604</udt:DateTimeString>',
            "<udt:DateTimeString>20160404</udt:DateTimeString>",  # format missing
        ):
            with self.subTest(bad):
                inv = self.issue_date_edit(bad)
                self.assertIsNone(inv.issue_date)
                self.assertEqual(inv.unreadable, ("BT-2",))

    def test_due_date_is_read_from_payment_terms(self) -> None:
        terms = "<ram:Description>Zahlbar sofort ohne Abzug.</ram:Description>"
        due = (
            '<ram:DueDateDateTime><udt:DateTimeString format="102">20160504</udt:DateTimeString></ram:DueDateDateTime>'
        )
        inv = parse_cii(edit(SAMPLE_01_01A.read_bytes(), terms, terms + due))
        self.assertEqual(inv, changed(EXPECTED_01_01A_CII, due_date=date(2016, 5, 4)))

    def test_unreadable_amount_is_none_and_named(self) -> None:
        inv = parse_cii(
            edit(SAMPLE_01_01A.read_bytes(), "<ram:DuePayableAmount>336.9<", "<ram:DuePayableAmount>336,90<")
        )
        self.assertIsNone(inv.totals.payable)
        self.assertEqual(inv.unreadable, ("BT-115",))

    def test_unreadable_charge_indicator_keeps_the_amount_and_names_it(self) -> None:
        data = (XRECHNUNG / "standard" / "02.01a-INVOICE_uncefact.xml").read_bytes()  # one charge, one allowance
        tag = "<udt:Indicator>{}</udt:Indicator>"
        for bad in ("nein", "False", "2"):  # xs:boolean is lower case true/false/1/0 only
            with self.subTest(bad):
                inv = parse_cii(edit(data, tag.format("false"), tag.format(bad)))
                charge, allowance = inv.allowances_charges
                self.assertIs(charge.is_charge, True)
                self.assertIsNone(allowance.is_charge)  # never guessed as allowance or charge
                self.assertEqual((allowance.amount, allowance.reason), (Decimal("0"), "Fixed long term"))
                self.assertEqual(inv.unreadable, ("BG-20/BG-21",))
        for good, value in (("0", False), ("1", True), ("", None)):  # empty counts as missing, like every field
            with self.subTest(good):
                inv = parse_cii(edit(data, tag.format("false"), tag.format(good)))
                self.assertIs(inv.allowances_charges[1].is_charge, value)
                self.assertEqual(inv.unreadable, ())

    def test_seller_tax_number_is_scheme_fc_and_buyer_has_none(self) -> None:
        fc = '<ram:SpecifiedTaxRegistration><ram:ID schemeID="FC">123/456/7890</ram:ID></ram:SpecifiedTaxRegistration>'
        end = "</ram:SellerTradeParty>"
        data = edit(SAMPLE_01_01A.read_bytes(), end, fc + end)
        # the same FC registration on the buyer is not a buyer field
        data = data.replace(b"</ram:BuyerTradeParty>", fc.encode() + b"</ram:BuyerTradeParty>")
        inv = parse_cii(data)
        self.assertEqual(inv.seller.tax_number, "123/456/7890")
        self.assertEqual(inv.seller.vat_id, "DE 123456789")
        self.assertIsNone(inv.buyer.tax_number)
        self.assertIsNone(inv.buyer.vat_id)

    def test_electronic_address_is_not_the_contact_email(self) -> None:
        # 01.01a buyer has only URIUniversalCommunication (BT-49), no DefinedTradeContact (BT-58).
        self.assertIsNone(parse_cii(SAMPLE_01_01A.read_bytes()).buyer.email)


class RefusedTest(unittest.TestCase):
    def test_ubl_and_other_roots_are_refused(self) -> None:
        with self.assertRaises(NotCii):
            parse_cii((XRECHNUNG / "standard" / "01.01a-INVOICE_ubl.xml").read_bytes())
        with self.assertRaises(NotCii):
            parse_cii((BROKEN / "not-an-invoice.xml").read_bytes())

    def test_hostile_xml_is_refused_before_parsing(self) -> None:
        bomb = (
            b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;">]>'
            b'<rsm:CrossIndustryInvoice xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100">'
            b"&b;</rsm:CrossIndustryInvoice>"
        )
        with self.assertRaises(safexml.DefusedXmlException):
            parse_cii(bomb)


class ZugferdTest(unittest.TestCase):
    """The XML inside every pinned ZUGFeRD PDF, taken out by formats.detect as the service will."""

    # EXTENDED logistics service charges (not in EN 16931) count in BT-108 but are not document
    # charges in the model, so BR-CO-12 can't be recomputed from the model for these two files.
    LOGISTICS_CHARGES = {"X11_01_Kostenrechnung_fx.pdf", "X19_01_Warenrechnung_fx.pdf"}

    parsed: dict[str, tuple[str | None, Invoice, bytes]]

    @classmethod
    def setUpClass(cls) -> None:
        missing = fetch.problems()
        if missing:
            message = "run `python data/samples/zugferd/fetch.py` first: " + "; ".join(missing)
            if os.environ.get("NOCAP_REQUIRE_SAMPLES") == "1":
                raise AssertionError(message)
            raise unittest.SkipTest(message)
        cls.parsed = {}
        for pdf in sorted(fetch.FILES.rglob("*.pdf")):
            d = detect(pdf.read_bytes())
            if d.xml is not None:
                cls.parsed[pdf.name] = (d.profile, parse_cii(d.xml), d.xml)

    def test_every_embedded_invoice_parses(self) -> None:
        profiles = [profile for profile, _, _ in self.parsed.values()]
        self.assertEqual(len(profiles), 57)
        self.assertEqual(
            {p: profiles.count(p) for p in set(profiles)},
            {"MINIMUM": 2, "BASIC-WL": 2, "BASIC": 3, "EN16931": 25, "EXTENDED": 25},
        )
        for name, (_, inv, _) in self.parsed.items():
            with self.subTest(name):
                self.assertEqual(inv.unreadable, ())
                for field in ("number", "issue_date", "type_code", "currency"):
                    self.assertIsNotNone(getattr(inv, field), field)
                self.assertIsNotNone(inv.totals.payable)

    def test_sum_rules_hold_outside_minimum_and_basic_wl(self) -> None:
        # MINIMUM / BASIC-WL carry no lines, so there is nothing to sum.
        for name, (profile, inv, xml) in self.parsed.items():
            if profile in {"MINIMUM", "BASIC-WL"}:
                self.assertEqual(inv.lines, ())
                continue
            with self.subTest(name):
                has_logistics = b"SpecifiedLogisticsServiceCharge" in xml
                self.assertEqual(has_logistics, name in self.LOGISTICS_CHARGES)
                assert_sum_rules(self, inv, frozenset({"BR-CO-12"}) if has_logistics else frozenset())

    def test_sub_lines_are_not_invoice_lines(self) -> None:
        # X02 has groups 01 and 02, each with three DETAIL sub-lines (ParentLineID 01 / 02).
        _, inv, _ = self.parsed["X02_01_SubInvoiceLines_Buero_Material_Bsp3___fx.pdf"]
        self.assertEqual([line.id for line in inv.lines], ["01", "02"])


if __name__ == "__main__":
    unittest.main()

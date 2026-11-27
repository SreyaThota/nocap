"""UBL 2.1 Invoice / CreditNote → nocap.model.Invoice.

Element paths follow the EN 16931 UBL binding as the pinned KoSIT configuration checks it
(validator image, resources/ubl/2.1/xsl/EN16931-UBL-validation.xsl). Two places where the obvious
path is wrong:

- BT-110 is the TaxTotal whose TaxAmount is in the document currency (BT-5). An invoice with a
  separate tax currency (BT-6) has a second TaxTotal (BT-111, no breakdown); it is not BT-110.
- BT-9: an Invoice has cbc:DueDate, a CreditNote has cac:PaymentMeans/cbc:PaymentDueDate.

Lenient by design: missing → None, unreadable → None + BT in `unreadable`. Validity is KoSIT's job.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

from nocap import safexml
from nocap.fields import Fields, text
from nocap.model import AllowanceCharge, Invoice, Line, Party, Totals, VatBreakdown

_INVOICE = "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
_CREDIT_NOTE = "urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2"
NS = {
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
}


class NotUbl(ValueError):
    """The XML's root is not a UBL Invoice or CreditNote."""


def parse_ubl(data: bytes) -> Invoice:
    """Parse UBL bytes. Raises NotUbl, safexml.DefusedXmlException or safexml.ParseError."""
    root = safexml.parse(data)
    if root.tag == f"{{{_INVOICE}}}Invoice":
        credit_note = False
    elif root.tag == f"{{{_CREDIT_NOTE}}}CreditNote":
        credit_note = True
    else:
        raise NotUbl(root.tag)
    return _Parser(root, credit_note).invoice()


def _find(element: ET.Element | None, path: str) -> ET.Element | None:
    return element.find(path, NS) if element is not None else None


class _Parser:
    def __init__(self, root: ET.Element, credit_note: bool) -> None:
        self.root = root
        self.credit_note = credit_note
        self.f = Fields()

    def invoice(self) -> Invoice:
        root, f = self.root, self.f
        currency = text(_find(root, "cbc:DocumentCurrencyCode"))
        tax_total = self._tax_total(currency)
        due = "cac:PaymentMeans/cbc:PaymentDueDate" if self.credit_note else "cbc:DueDate"
        type_code = "cbc:CreditNoteTypeCode" if self.credit_note else "cbc:InvoiceTypeCode"
        line_tag = "cac:CreditNoteLine" if self.credit_note else "cac:InvoiceLine"
        subtotals = tax_total.iterfind("cac:TaxSubtotal", NS) if tax_total is not None else ()
        # Keyword arguments are evaluated left to right, so `unreadable` is read after every field.
        return Invoice(
            syntax="ubl",
            customization_id=text(_find(root, "cbc:CustomizationID")),
            number=text(_find(root, "cbc:ID")),
            issue_date=f.iso_date(_find(root, "cbc:IssueDate"), "BT-2"),
            type_code=text(_find(root, type_code)),
            currency=currency,
            due_date=f.iso_date(_find(root, due), "BT-9"),
            buyer_reference=text(_find(root, "cbc:BuyerReference")),
            seller=self._party(_find(root, "cac:AccountingSupplierParty/cac:Party"), seller=True),
            buyer=self._party(_find(root, "cac:AccountingCustomerParty/cac:Party"), seller=False),
            totals=self._totals(_find(root, "cac:LegalMonetaryTotal"), tax_total),
            vat_breakdown=tuple(self._vat(s) for s in subtotals),
            allowances_charges=tuple(self._allowance_charge(e) for e in root.iterfind("cac:AllowanceCharge", NS)),
            lines=tuple(self._line(e) for e in root.iterfind(line_tag, NS)),
            unreadable=f.unreadable,
        )

    def _tax_total(self, currency: str | None) -> ET.Element | None:
        totals = self.root.findall("cac:TaxTotal", NS)
        for total in totals:
            amount = total.find("cbc:TaxAmount", NS)
            if amount is not None and currency is not None and amount.get("currencyID") == currency:
                return total
        # No currency match (BT-5 missing or inconsistent): the one carrying the breakdown is BT-110.
        with_breakdown = [t for t in totals if t.find("cac:TaxSubtotal", NS) is not None]
        return with_breakdown[0] if len(with_breakdown) == 1 else None

    def _party(self, party: ET.Element | None, seller: bool) -> Party:
        vat_id = tax_number = None
        for scheme in party.iterfind("cac:PartyTaxScheme", NS) if party is not None else ():
            if text(_find(scheme, "cac:TaxScheme/cbc:ID")) == "VAT":
                vat_id = vat_id or text(_find(scheme, "cbc:CompanyID"))
            elif seller:
                tax_number = tax_number or text(_find(scheme, "cbc:CompanyID"))
        address = _find(party, "cac:PostalAddress")
        return Party(
            name=text(_find(party, "cac:PartyLegalEntity/cbc:RegistrationName")),
            trading_name=text(_find(party, "cac:PartyName/cbc:Name")),
            vat_id=vat_id,
            tax_number=tax_number,
            street=text(_find(address, "cbc:StreetName")),
            city=text(_find(address, "cbc:CityName")),
            postcode=text(_find(address, "cbc:PostalZone")),
            country=text(_find(address, "cac:Country/cbc:IdentificationCode")),
            email=text(_find(party, "cac:Contact/cbc:ElectronicMail")),
        )

    def _totals(self, m: ET.Element | None, tax_total: ET.Element | None) -> Totals:
        d = self.f.decimal
        return Totals(
            line_net=d(_find(m, "cbc:LineExtensionAmount"), "BT-106"),
            allowances=d(_find(m, "cbc:AllowanceTotalAmount"), "BT-107"),
            charges=d(_find(m, "cbc:ChargeTotalAmount"), "BT-108"),
            without_vat=d(_find(m, "cbc:TaxExclusiveAmount"), "BT-109"),
            vat=d(_find(tax_total, "cbc:TaxAmount"), "BT-110"),
            with_vat=d(_find(m, "cbc:TaxInclusiveAmount"), "BT-112"),
            prepaid=d(_find(m, "cbc:PrepaidAmount"), "BT-113"),
            rounding=d(_find(m, "cbc:PayableRoundingAmount"), "BT-114"),
            payable=d(_find(m, "cbc:PayableAmount"), "BT-115"),
        )

    def _vat(self, subtotal: ET.Element) -> VatBreakdown:
        d = self.f.decimal
        return VatBreakdown(
            category=text(_find(subtotal, "cac:TaxCategory/cbc:ID")),
            rate=d(_find(subtotal, "cac:TaxCategory/cbc:Percent"), "BT-119"),
            taxable_amount=d(_find(subtotal, "cbc:TaxableAmount"), "BT-116"),
            tax_amount=d(_find(subtotal, "cbc:TaxAmount"), "BT-117"),
        )

    def _allowance_charge(self, e: ET.Element) -> AllowanceCharge:
        is_charge = self.f.boolean(_find(e, "cbc:ChargeIndicator"), "BG-20/BG-21")
        if is_charge is None:  # indicator missing or unreadable: name both possible BTs
            amount_bt, rate_bt = "BT-92/BT-99", "BT-96/BT-103"
        else:
            amount_bt, rate_bt = ("BT-99", "BT-103") if is_charge else ("BT-92", "BT-96")
        return AllowanceCharge(
            is_charge=is_charge,
            amount=self.f.decimal(_find(e, "cbc:Amount"), amount_bt),
            vat_category=text(_find(e, "cac:TaxCategory/cbc:ID")),
            vat_rate=self.f.decimal(_find(e, "cac:TaxCategory/cbc:Percent"), rate_bt),
            reason=text(_find(e, "cbc:AllowanceChargeReason")),
        )

    def _line(self, e: ET.Element) -> Line:
        d = self.f.decimal
        quantity = _find(e, "cbc:CreditedQuantity" if self.credit_note else "cbc:InvoicedQuantity")
        return Line(
            id=text(_find(e, "cbc:ID")),
            name=text(_find(e, "cac:Item/cbc:Name")),
            quantity=d(quantity, "BT-129"),
            unit=quantity.get("unitCode") if quantity is not None else None,
            net_amount=d(_find(e, "cbc:LineExtensionAmount"), "BT-131"),
            price=d(_find(e, "cac:Price/cbc:PriceAmount"), "BT-146"),
            vat_category=text(_find(e, "cac:Item/cac:ClassifiedTaxCategory/cbc:ID")),
            vat_rate=d(_find(e, "cac:Item/cac:ClassifiedTaxCategory/cbc:Percent"), "BT-152"),
        )

"""UN/CEFACT CII (CrossIndustryInvoice D16B) → nocap.model.Invoice.

Used for XRechnung in CII syntax and for the XML inside a ZUGFeRD / Factur-X PDF. Element paths
follow the EN 16931 CII binding as the pinned KoSIT configuration checks it (validator image,
resources/cii/16b/xsl/EN16931-CII-validation.xsl). Where CII differs from UBL in ways that matter:

- BT-110 is the TaxTotalAmount whose currencyID is the document currency (BT-5), the same element
  BR-CO-14 checks. A second TaxTotalAmount in the tax currency is BT-111, not BT-110.
- Dates are udt:DateTimeString with format="102" (YYYYMMDD), not ISO dates.
- Seller VAT id (BT-31) and tax number (BT-32) are both SpecifiedTaxRegistration/ID, told apart by
  schemeID VA / FC (as BR-S-02 does). The party's URIUniversalCommunication is the electronic address
  (BT-34 / BT-49), not the contact e-mail (BT-43 / BT-58, under DefinedTradeContact).
- A credit note is the same root with TypeCode 381; there is no separate document type.
- Sub-lines (XRechnung extension, ZUGFeRD EXTENDED) are flat line items with a ParentLineID, not
  nested as in UBL. They are skipped, so `lines` holds only the invoice lines BT-106 sums up.
- ZUGFeRD EXTENDED logistics service charges (SpecifiedLogisticsServiceCharge, not in EN 16931) are
  not read as document charges, though EXTENDED counts them in BT-108.

Lenient by design, like the UBL parser: missing → None, unreadable → None + BT in `unreadable`.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

from nocap import safexml
from nocap.fields import Fields, text
from nocap.model import AllowanceCharge, Invoice, Line, Party, Totals, VatBreakdown

_ROOT = "{urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100}CrossIndustryInvoice"
NS = {
    "rsm": "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100",
    "ram": "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100",
    "udt": "urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100",
}


class NotCii(ValueError):
    """The XML's root is not a CII CrossIndustryInvoice."""


def parse_cii(data: bytes) -> Invoice:
    """Parse CII bytes. Raises NotCii, safexml.DefusedXmlException or safexml.ParseError."""
    root = safexml.parse(data)
    if root.tag != _ROOT:
        raise NotCii(root.tag)
    return _Parser(root).invoice()


def _find(element: ET.Element | None, path: str) -> ET.Element | None:
    return element.find(path, NS) if element is not None else None


class _Parser:
    def __init__(self, root: ET.Element) -> None:
        self.root = root
        self.f = Fields()

    def invoice(self) -> Invoice:
        root, f = self.root, self.f
        doc = _find(root, "rsm:ExchangedDocument")
        trade = _find(root, "rsm:SupplyChainTradeTransaction")
        agreement = _find(trade, "ram:ApplicableHeaderTradeAgreement")
        settlement = _find(trade, "ram:ApplicableHeaderTradeSettlement")
        currency = text(_find(settlement, "ram:InvoiceCurrencyCode"))
        breakdowns = settlement.iterfind("ram:ApplicableTradeTax", NS) if settlement is not None else ()
        allowances = settlement.iterfind("ram:SpecifiedTradeAllowanceCharge", NS) if settlement is not None else ()
        items = trade.iterfind("ram:IncludedSupplyChainTradeLineItem", NS) if trade is not None else ()
        lines = [e for e in items if _find(e, "ram:AssociatedDocumentLineDocument/ram:ParentLineID") is None]
        # Keyword arguments are evaluated left to right, so `unreadable` is read after every field.
        return Invoice(
            syntax="cii",
            customization_id=text(
                _find(root, "rsm:ExchangedDocumentContext/ram:GuidelineSpecifiedDocumentContextParameter/ram:ID")
            ),
            number=text(_find(doc, "ram:ID")),
            issue_date=f.cii_date(_find(doc, "ram:IssueDateTime/udt:DateTimeString"), "BT-2"),
            type_code=text(_find(doc, "ram:TypeCode")),
            currency=currency,
            due_date=f.cii_date(
                _find(settlement, "ram:SpecifiedTradePaymentTerms/ram:DueDateDateTime/udt:DateTimeString"), "BT-9"
            ),
            buyer_reference=text(_find(agreement, "ram:BuyerReference")),
            seller=self._party(_find(agreement, "ram:SellerTradeParty"), seller=True),
            buyer=self._party(_find(agreement, "ram:BuyerTradeParty"), seller=False),
            totals=self._totals(_find(settlement, "ram:SpecifiedTradeSettlementHeaderMonetarySummation"), currency),
            vat_breakdown=tuple(self._vat(e) for e in breakdowns),
            allowances_charges=tuple(self._allowance_charge(e) for e in allowances),
            lines=tuple(self._line(e) for e in lines),
            unreadable=f.unreadable,
        )

    def _party(self, party: ET.Element | None, seller: bool) -> Party:
        vat_id = tax_number = None
        for reg in party.iterfind("ram:SpecifiedTaxRegistration/ram:ID", NS) if party is not None else ():
            if reg.get("schemeID") == "VA":
                vat_id = vat_id or text(reg)
            elif reg.get("schemeID") == "FC" and seller:
                tax_number = tax_number or text(reg)
        address = _find(party, "ram:PostalTradeAddress")
        return Party(
            name=text(_find(party, "ram:Name")),
            trading_name=text(_find(party, "ram:SpecifiedLegalOrganization/ram:TradingBusinessName")),
            vat_id=vat_id,
            tax_number=tax_number,
            street=text(_find(address, "ram:LineOne")),
            city=text(_find(address, "ram:CityName")),
            postcode=text(_find(address, "ram:PostcodeCode")),
            country=text(_find(address, "ram:CountryID")),
            email=text(_find(party, "ram:DefinedTradeContact/ram:EmailURIUniversalCommunication/ram:URIID")),
        )

    def _tax_total(self, summation: ET.Element | None, currency: str | None) -> ET.Element | None:
        totals = summation.findall("ram:TaxTotalAmount", NS) if summation is not None else []
        for total in totals:
            if currency is not None and total.get("currencyID") == currency:
                return total
        # No currency match (BT-5 missing or inconsistent): only a lone total can be BT-110.
        return totals[0] if len(totals) == 1 else None

    def _totals(self, m: ET.Element | None, currency: str | None) -> Totals:
        d = self.f.decimal
        return Totals(
            line_net=d(_find(m, "ram:LineTotalAmount"), "BT-106"),
            allowances=d(_find(m, "ram:AllowanceTotalAmount"), "BT-107"),
            charges=d(_find(m, "ram:ChargeTotalAmount"), "BT-108"),
            without_vat=d(_find(m, "ram:TaxBasisTotalAmount"), "BT-109"),
            vat=d(self._tax_total(m, currency), "BT-110"),
            with_vat=d(_find(m, "ram:GrandTotalAmount"), "BT-112"),
            prepaid=d(_find(m, "ram:TotalPrepaidAmount"), "BT-113"),
            rounding=d(_find(m, "ram:RoundingAmount"), "BT-114"),
            payable=d(_find(m, "ram:DuePayableAmount"), "BT-115"),
        )

    def _vat(self, tax: ET.Element) -> VatBreakdown:
        d = self.f.decimal
        return VatBreakdown(
            category=text(_find(tax, "ram:CategoryCode")),
            rate=d(_find(tax, "ram:RateApplicablePercent"), "BT-119"),
            taxable_amount=d(_find(tax, "ram:BasisAmount"), "BT-116"),
            tax_amount=d(_find(tax, "ram:CalculatedAmount"), "BT-117"),
        )

    def _allowance_charge(self, e: ET.Element) -> AllowanceCharge:
        is_charge = self.f.boolean(_find(e, "ram:ChargeIndicator/udt:Indicator"), "BG-20/BG-21")
        if is_charge is None:  # indicator missing or unreadable: name both possible BTs
            amount_bt, rate_bt = "BT-92/BT-99", "BT-96/BT-103"
        else:
            amount_bt, rate_bt = ("BT-99", "BT-103") if is_charge else ("BT-92", "BT-96")
        return AllowanceCharge(
            is_charge=is_charge,
            amount=self.f.decimal(_find(e, "ram:ActualAmount"), amount_bt),
            vat_category=text(_find(e, "ram:CategoryTradeTax/ram:CategoryCode")),
            vat_rate=self.f.decimal(_find(e, "ram:CategoryTradeTax/ram:RateApplicablePercent"), rate_bt),
            reason=text(_find(e, "ram:Reason")),
        )

    def _line(self, e: ET.Element) -> Line:
        d = self.f.decimal
        quantity = _find(e, "ram:SpecifiedLineTradeDelivery/ram:BilledQuantity")
        settlement = _find(e, "ram:SpecifiedLineTradeSettlement")
        return Line(
            id=text(_find(e, "ram:AssociatedDocumentLineDocument/ram:LineID")),
            name=text(_find(e, "ram:SpecifiedTradeProduct/ram:Name")),
            quantity=d(quantity, "BT-129"),
            unit=quantity.get("unitCode") if quantity is not None else None,
            net_amount=d(
                _find(settlement, "ram:SpecifiedTradeSettlementLineMonetarySummation/ram:LineTotalAmount"), "BT-131"
            ),
            price=d(
                _find(e, "ram:SpecifiedLineTradeAgreement/ram:NetPriceProductTradePrice/ram:ChargeAmount"), "BT-146"
            ),
            vat_category=text(_find(settlement, "ram:ApplicableTradeTax/ram:CategoryCode")),
            vat_rate=d(_find(settlement, "ram:ApplicableTradeTax/ram:RateApplicablePercent"), "BT-152"),
        )

"""The `invoice` block of a check result (contract schema InvoiceSummary), built from a parsed Invoice.

It only copies what the parser read; it never fills a gap. Money goes out as a decimal string with
exactly two places, as the contract asks ("336.90"). Padding "336.9" to "336.90" loses nothing; an
amount with more places ("10.005") would need rounding, and rounding someone's invoice total is a
guess, so such an amount comes out as None, the same as a missing one.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from nocap.model import Invoice

_CENT = Decimal("0.01")

# BT-24 → specification name for the result card. Only the exact identifiers of the pinned XRechnung
# 3.0 configuration; anything else (a ZUGFeRD profile, an unknown BT-24) stays None.
SPECIFICATIONS = {
    "urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0": "XRechnung 3.0",
    "urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0"
    "#conformant#urn:xeinkauf.de:kosit:extension:xrechnung_3.0": "XRechnung 3.0 Extension",
    "urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0"
    "#compliant#urn:xeinkauf.de:kosit:xrechnung:cvd_0.9": "XRechnung 3.0 CVD",
}


def specification(customization_id: str | None) -> str | None:
    return SPECIFICATIONS.get(customization_id or "")


def money(amount: Decimal | None) -> str | None:
    """Decimal → "123.40", or None if missing or not exact to the cent."""
    if amount is None or not amount.is_finite():
        return None
    try:
        exact = amount.quantize(_CENT)
    except InvalidOperation:  # more digits than the decimal context holds: not an amount we can show
        return None
    if exact != amount:
        return None
    return f"{exact:f}"


def invoice_summary(invoice: Invoice) -> dict[str, str | int | None]:
    return {
        "number": invoice.number,  # BT-1
        "issue_date": invoice.issue_date.isoformat() if invoice.issue_date else None,  # BT-2
        "due_date": invoice.due_date.isoformat() if invoice.due_date else None,  # BT-9
        "currency": invoice.currency,  # BT-5
        "seller_name": invoice.seller.name,  # BT-27
        "buyer_name": invoice.buyer.name,  # BT-44
        "buyer_reference": invoice.buyer_reference,  # BT-10
        "total_net": money(invoice.totals.without_vat),  # BT-109
        "total_vat": money(invoice.totals.vat),  # BT-110
        "total_gross": money(invoice.totals.with_vat),  # BT-112
        "amount_due": money(invoice.totals.payable),  # BT-115
        "line_count": len(invoice.lines),
    }

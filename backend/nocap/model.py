"""NoCap's internal invoice model: one shape for UBL, CII and ZUGFeRD.

Field names are ours; each field says which EN 16931 business term (BT / BG) it holds, so a value
can always be traced back to the standard and to KoSIT's messages, which cite the same ids.

It holds only what NoCap uses: the summary card, the accountant's CSV export, and the sanity hints
(P1-05: totals, VAT plausibility, overdue, duplicate number). It is not a full EN 16931 model.

The model never decides validity, KoSIT does. So every field may be missing: a parser fills what is
there and leaves the rest None. A value that is present but cannot be read (a German date
"04.04.2016", an amount "336,90") is None too, and its BT goes into `unreadable`, so a hint can tell
"missing" from "unreadable" and never guess.

Money is Decimal (never float: 0.1 + 0.2 != 0.3), dates are dates. Models are frozen, so a shared
default like an empty Party() can't be changed by accident.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Syntax = Literal["ubl", "cii"]


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Party(_Model):
    """Seller (BG-4) or buyer (BG-7). BT numbers: seller / buyer."""

    name: str | None = Field(None, description="BT-27 / BT-44 legal name")
    trading_name: str | None = Field(None, description="BT-28 / BT-45 trading name")
    vat_id: str | None = Field(None, description="BT-31 / BT-48 VAT identifier")
    tax_number: str | None = Field(None, description="BT-32 seller tax registration (Steuernummer); buyer: None")
    street: str | None = Field(None, description="BT-35 / BT-50 address line 1")
    city: str | None = Field(None, description="BT-37 / BT-52 city")
    postcode: str | None = Field(None, description="BT-38 / BT-53 post code")
    country: str | None = Field(None, description="BT-40 / BT-55 country code")
    email: str | None = Field(None, description="BT-43 / BT-58 contact e-mail")


class Totals(_Model):
    """Document totals (BG-22), all in the document currency (BT-5)."""

    line_net: Decimal | None = Field(None, description="BT-106 sum of invoice line net amounts")
    allowances: Decimal | None = Field(None, description="BT-107 sum of document-level allowances")
    charges: Decimal | None = Field(None, description="BT-108 sum of document-level charges")
    without_vat: Decimal | None = Field(None, description="BT-109 total without VAT")
    vat: Decimal | None = Field(None, description="BT-110 total VAT in the document currency")
    with_vat: Decimal | None = Field(None, description="BT-112 total with VAT")
    prepaid: Decimal | None = Field(None, description="BT-113 paid amount")
    rounding: Decimal | None = Field(None, description="BT-114 rounding amount")
    payable: Decimal | None = Field(None, description="BT-115 amount due for payment")


class VatBreakdown(_Model):
    """One VAT breakdown (BG-23)."""

    category: str | None = Field(None, description="BT-118 VAT category code (S, Z, E, AE, K, G, O, L, M)")
    rate: Decimal | None = Field(None, description="BT-119 VAT rate in percent")
    taxable_amount: Decimal | None = Field(None, description="BT-116 taxable amount")
    tax_amount: Decimal | None = Field(None, description="BT-117 VAT amount")


class AllowanceCharge(_Model):
    """A document-level allowance (BG-20) or charge (BG-21)."""

    is_charge: bool | None = Field(None, description="True = charge (BG-21), False = allowance (BG-20)")
    amount: Decimal | None = Field(None, description="BT-92 / BT-99 amount")
    vat_category: str | None = Field(None, description="BT-95 / BT-102 VAT category code")
    vat_rate: Decimal | None = Field(None, description="BT-96 / BT-103 VAT rate")
    reason: str | None = Field(None, description="BT-97 / BT-104 reason")


class Line(_Model):
    """One invoice line (BG-25). Sub-lines of the XRechnung extension are not separate lines."""

    id: str | None = Field(None, description="BT-126 line identifier")
    name: str | None = Field(None, description="BT-153 item name")
    quantity: Decimal | None = Field(None, description="BT-129 invoiced quantity")
    unit: str | None = Field(None, description="BT-130 unit of measure code")
    net_amount: Decimal | None = Field(None, description="BT-131 line net amount")
    price: Decimal | None = Field(None, description="BT-146 item net price")
    vat_category: str | None = Field(None, description="BT-151 VAT category code")
    vat_rate: Decimal | None = Field(None, description="BT-152 VAT rate")


class Invoice(_Model):
    syntax: Syntax
    customization_id: str | None = Field(None, description="BT-24 specification identifier")
    number: str | None = Field(None, description="BT-1 invoice number")
    issue_date: date | None = Field(None, description="BT-2 issue date")
    type_code: str | None = Field(None, description="BT-3 type code (380 invoice, 381 credit note, ...)")
    currency: str | None = Field(None, description="BT-5 document currency")
    due_date: date | None = Field(None, description="BT-9 payment due date")
    buyer_reference: str | None = Field(None, description="BT-10 buyer reference (Leitweg-ID)")
    seller: Party = Field(Party(), description="BG-4 seller")
    buyer: Party = Field(Party(), description="BG-7 buyer")
    totals: Totals = Field(Totals(), description="BG-22 document totals")
    vat_breakdown: tuple[VatBreakdown, ...] = Field((), description="BG-23 VAT breakdown")
    allowances_charges: tuple[AllowanceCharge, ...] = Field((), description="BG-20 / BG-21")
    lines: tuple[Line, ...] = Field((), description="BG-25 invoice lines")
    unreadable: tuple[str, ...] = Field(
        (), description="BTs present in the XML whose value could not be read (e.g. 'BT-2'), in document order"
    )

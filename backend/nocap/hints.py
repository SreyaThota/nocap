"""Sanity hints: NoCap's own observations about an invoice, never official rules.

KoSIT decides validity, and a hint never changes its verdict. A hint is a plain fact about the dates or
the user's history that the official rules do not check, worth a second look by the person who received
the invoice. Each hint is a code, the business terms it is about, and the values it compares; the
frontend turns that into a sentence. Hints carry no rule ids, so they can never pass for a KoSIT finding.

Left out on purpose:
- Totals and VAT arithmetic. KoSIT already checks them (BR-CO-10..17, BR-S-08/09 in the pinned
  configuration); a second, home-made check could only repeat or contradict the official one.
- "Unusual VAT rate". Which rates are right is a legal statement that docs/PROBLEM.md does not make.

A missing or unreadable value never produces a hint: we do not guess.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict

from nocap.model import Invoice, Party

HintCode = Literal["payment_overdue", "due_before_issue", "issue_date_in_future", "possible_duplicate"]


class Hint(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    code: HintCode
    business_terms: tuple[str, ...]
    values: dict[str, str]


@dataclass(frozen=True)
class PreviousCheck:
    """An earlier check by the same user (from the history, Phase 4)."""

    check_id: str
    invoice: Invoice


def sanity_hints(invoice: Invoice, *, checked_on: date, previous: Iterable[PreviousCheck] = ()) -> tuple[Hint, ...]:
    """All hints for one invoice, in a fixed order.

    `checked_on` is the day of the check (the caller passes the Berlin date), so the result does not
    depend on when the test or the server happens to run.
    """
    hints = [
        _due_before_issue(invoice),
        _issue_date_in_future(invoice, checked_on),
        _payment_overdue(invoice, checked_on),
        _possible_duplicate(invoice, previous),
    ]
    return tuple(hint for hint in hints if hint is not None)


def _due_before_issue(invoice: Invoice) -> Hint | None:
    if invoice.due_date is None or invoice.issue_date is None or invoice.due_date >= invoice.issue_date:
        return None
    return Hint(
        code="due_before_issue",
        business_terms=("BT-9", "BT-2"),
        values={"due_date": invoice.due_date.isoformat(), "issue_date": invoice.issue_date.isoformat()},
    )


def _issue_date_in_future(invoice: Invoice, checked_on: date) -> Hint | None:
    if invoice.issue_date is None or invoice.issue_date <= checked_on:
        return None
    return Hint(
        code="issue_date_in_future",
        business_terms=("BT-2",),
        values={"issue_date": invoice.issue_date.isoformat(), "checked_on": checked_on.isoformat()},
    )


def _payment_overdue(invoice: Invoice, checked_on: date) -> Hint | None:
    # Nothing left to pay (or the amount is missing) means nothing can be overdue.
    payable = invoice.totals.payable
    if invoice.due_date is None or invoice.due_date >= checked_on or payable is None or payable <= 0:
        return None
    values = {
        "due_date": invoice.due_date.isoformat(),
        "checked_on": checked_on.isoformat(),
        "amount_due": str(payable),
    }
    if invoice.currency is not None:
        values["currency"] = invoice.currency
    return Hint(code="payment_overdue", business_terms=("BT-9", "BT-115"), values=values)


def _possible_duplicate(invoice: Invoice, previous: Iterable[PreviousCheck]) -> Hint | None:
    number = _normalise(invoice.number)
    if number is None:
        return None
    for earlier in previous:
        if _normalise(earlier.invoice.number) == number and _same_seller(invoice.seller, earlier.invoice.seller):
            return Hint(
                code="possible_duplicate",
                business_terms=("BT-1", "BG-4"),
                values={"number": invoice.number or "", "previous_check_id": earlier.check_id},
            )
    return None


def _same_seller(a: Party, b: Party) -> bool:
    """Compare the strongest identifier both invoices have: VAT id, then tax number, then name.

    Two sellers that share no identifier are not called the same: no hint rather than a wrong one.
    """
    for field in ("vat_id", "tax_number", "name"):
        left, right = _normalise(getattr(a, field)), _normalise(getattr(b, field))
        if left is not None and right is not None:
            return left == right
    return False


def _normalise(value: str | None) -> str | None:
    """Case and spaces don't make a different number or seller ("DE 123" == "de123")."""
    if value is None:
        return None
    folded = "".join(value.split()).casefold()
    return folded or None

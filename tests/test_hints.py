"""Sanity hints (backend/nocap/hints.py): facts the official rules don't check, never rules.

How we know the hints are right without trusting the hint code:
- Each hint is tested on hand-built invoices at its edges (same day, one day off, value missing,
  nothing left to pay), so an off-by-one or a guess on a missing value fails a test.
- On real files: every official KoSIT sample and every pinned ZUGFeRD invoice is parsed and checked
  on its own issue date. Exactly two of them have a payment due date before the issue date, and both
  were read by hand in the XML (listed below). KoSIT accepts both, which is the point of a hint.
- The UBL and CII versions of the same official invoice (01.01a) are the same invoice from the same
  seller, so the second one checked must be flagged as a possible duplicate; a different invoice
  from the same seller must not be.
- No hint ever carries a rule id, so it can't be mistaken for a KoSIT finding.

Needs pydantic + defusedxml + pypdf from backend/requirements-dev.lock; skips without them
(tests/ci.py turns a skip into a failure in CI). The ZUGFeRD part needs the download
(`python data/samples/zugferd/fetch.py`) and fails instead of skipping when NOCAP_REQUIRE_SAMPLES=1.
"""

import importlib.util
import json
import os
import sys
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import get_args

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

try:
    from test_openapi import load_spec, validator_for

    from nocap.cii import parse_cii
    from nocap.formats import detect
    from nocap.hints import Hint, HintCode, PreviousCheck, sanity_hints
    from nocap.model import Invoice, Party, Totals
    from nocap.ubl import parse_ubl
except ImportError as exc:  # pragma: no cover - only without the dev lock
    raise unittest.SkipTest(f"needs the locked dependencies (make venv): {exc}") from exc

XRECHNUNG = ROOT / "data" / "samples" / "xrechnung"
ZUGFERD = ROOT / "data" / "samples" / "zugferd"
SAMPLE_01_01A_UBL = XRECHNUNG / "standard" / "01.01a-INVOICE_ubl.xml"
SAMPLE_01_01A_CII = XRECHNUNG / "standard" / "01.01a-INVOICE_uncefact.xml"
SAMPLE_01_02A_UBL = XRECHNUNG / "standard" / "01.02a-INVOICE_ubl.xml"

_spec = importlib.util.spec_from_file_location("zugferd_fetch", ZUGFERD / "fetch.py")
assert _spec is not None and _spec.loader is not None
fetch = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fetch)

# Due date (BT-9) before issue date (BT-2), read by hand in the embedded XML:
# X05_03: IssueDateTime 20250630, SpecifiedTradePaymentTerms/DueDateDateTime 20250620.
# BASIC-WL Einfach: IssueDateTime 20191113, DueDateDateTime 20171213.
DUE_BEFORE_ISSUE = {
    "X05_03_einfach_Bau_Schlussrechnung_mit_Steuer_Zusammenstellung_fx.pdf": ("2025-06-20", "2025-06-30"),
    "zugferd_2p1_BASIC-WL_Einfach.pdf": ("2017-12-13", "2019-11-13"),
}

DAY = date(2026, 11, 29)


def invoice(**fields: object) -> Invoice:
    base: dict[str, object] = {
        "syntax": "ubl",
        "number": "R-1",
        "issue_date": date(2026, 11, 1),
        "due_date": date(2026, 11, 30),
        "currency": "EUR",
        "seller": Party(name="Muster GmbH", vat_id="DE123456789"),
        "totals": Totals(payable=Decimal("119.00")),
    }
    base.update(fields)
    return Invoice.model_validate(base)


def codes(hints: tuple[Hint, ...]) -> list[str]:
    return [h.code for h in hints]


def parse(path: Path) -> Invoice:
    d = detect(path.read_bytes())
    assert d.xml is not None and d.syntax is not None, path
    return (parse_ubl if d.syntax == "ubl" else parse_cii)(d.xml)


class DateHintTest(unittest.TestCase):
    def test_clean_invoice_has_no_hints(self) -> None:
        self.assertEqual(sanity_hints(invoice(), checked_on=DAY), ())

    def test_due_before_issue(self) -> None:
        hints = sanity_hints(invoice(due_date=date(2026, 10, 31)), checked_on=date(2026, 11, 1))
        # Due before issue is overdue from the first day, so both facts are true.
        self.assertEqual(codes(hints), ["due_before_issue", "payment_overdue"])
        self.assertEqual(hints[0].business_terms, ("BT-9", "BT-2"))
        self.assertEqual(hints[0].values, {"due_date": "2026-10-31", "issue_date": "2026-11-01"})
        # Due on the day of issue is normal ("payable immediately").
        self.assertEqual(sanity_hints(invoice(due_date=date(2026, 11, 1)), checked_on=date(2026, 11, 1)), ())

    def test_issue_date_in_future(self) -> None:
        hints = sanity_hints(invoice(issue_date=date(2026, 11, 30), due_date=None), checked_on=DAY)
        self.assertEqual(codes(hints), ["issue_date_in_future"])
        self.assertEqual(hints[0].values, {"issue_date": "2026-11-30", "checked_on": "2026-11-29"})
        self.assertEqual(sanity_hints(invoice(issue_date=DAY, due_date=None), checked_on=DAY), ())

    def test_payment_overdue(self) -> None:
        hints = sanity_hints(invoice(due_date=date(2026, 11, 28)), checked_on=DAY)
        self.assertEqual(codes(hints), ["payment_overdue"])
        self.assertEqual(hints[0].business_terms, ("BT-9", "BT-115"))
        self.assertEqual(
            hints[0].values,
            {"due_date": "2026-11-28", "checked_on": "2026-11-29", "amount_due": "119.00", "currency": "EUR"},
        )
        # Due today is not overdue yet.
        self.assertEqual(sanity_hints(invoice(due_date=DAY), checked_on=DAY), ())

    def test_nothing_to_pay_is_never_overdue(self) -> None:
        for payable in (Decimal("0.00"), Decimal("-10.00"), None):
            with self.subTest(payable=payable):
                inv = invoice(issue_date=date(2025, 12, 1), due_date=date(2026, 1, 1), totals=Totals(payable=payable))
                self.assertEqual(sanity_hints(inv, checked_on=DAY), ())

    def test_missing_or_unreadable_dates_give_no_hint(self) -> None:
        # The parser leaves an unreadable date None and lists its BT; a hint must not guess it.
        for fields in ({"issue_date": None}, {"due_date": None}, {"issue_date": None, "unreadable": ("BT-2",)}):
            with self.subTest(fields=fields):
                inv = invoice(**{"due_date": date(2026, 11, 2), **fields})
                self.assertNotIn("due_before_issue", codes(sanity_hints(inv, checked_on=date(2026, 11, 2))))

    def test_order_is_fixed(self) -> None:
        inv = invoice(issue_date=date(2026, 12, 5), due_date=date(2026, 11, 1))
        self.assertEqual(
            codes(sanity_hints(inv, checked_on=DAY)), ["due_before_issue", "issue_date_in_future", "payment_overdue"]
        )


class DuplicateHintTest(unittest.TestCase):
    def test_same_number_same_seller(self) -> None:
        earlier = PreviousCheck("c-1", invoice())
        hints = sanity_hints(invoice(due_date=None), checked_on=DAY, previous=[earlier])
        self.assertEqual(codes(hints), ["possible_duplicate"])
        self.assertEqual(hints[0].business_terms, ("BT-1", "BG-4"))
        self.assertEqual(hints[0].values, {"number": "R-1", "previous_check_id": "c-1"})

    def test_case_and_spaces_do_not_hide_a_duplicate(self) -> None:
        earlier = PreviousCheck("c-1", invoice(number=" r-1 ", seller=Party(vat_id="de 123456789")))
        self.assertEqual(
            codes(sanity_hints(invoice(due_date=None), checked_on=DAY, previous=[earlier])), ["possible_duplicate"]
        )

    def test_first_match_wins(self) -> None:
        previous = [
            PreviousCheck("other", invoice(number="R-2")),
            PreviousCheck("c-1", invoice()),
            PreviousCheck("c-2", invoice()),
        ]
        hints = sanity_hints(invoice(due_date=None), checked_on=DAY, previous=previous)
        self.assertEqual([h.values["previous_check_id"] for h in hints], ["c-1"])

    def test_strongest_shared_identifier_decides(self) -> None:
        cases = [
            # Same VAT id, different spelling of the name: same seller.
            (Party(name="Muster GmbH", vat_id="DE1"), Party(name="Muster G.m.b.H.", vat_id="DE1"), True),
            # Same name, different VAT ids: two different sellers.
            (Party(name="Muster GmbH", vat_id="DE1"), Party(name="Muster GmbH", vat_id="DE2"), False),
            # Only one side has a VAT id: fall back to the tax number, then to the name.
            (Party(name="A", vat_id="DE1", tax_number="12/345"), Party(name="B", tax_number="12/345"), True),
            (Party(name="Muster GmbH", vat_id="DE1"), Party(name="muster gmbh"), True),
            # Nothing shared: never called the same.
            (Party(vat_id="DE1"), Party(name="Muster GmbH"), False),
            (Party(), Party(), False),
        ]
        for new, old, expected in cases:
            with self.subTest(new=new, old=old):
                hints = sanity_hints(
                    invoice(due_date=None, seller=new),
                    checked_on=DAY,
                    previous=[PreviousCheck("c", invoice(seller=old))],
                )
                self.assertEqual(codes(hints), ["possible_duplicate"] if expected else [])

    def test_no_number_no_duplicate(self) -> None:
        previous = [PreviousCheck("c", invoice(number=None))]
        self.assertEqual(sanity_hints(invoice(number=None, due_date=None), checked_on=DAY, previous=previous), ())
        self.assertEqual(sanity_hints(invoice(number="  ", due_date=None), checked_on=DAY, previous=previous), ())

    def test_official_twins_are_one_invoice(self) -> None:
        ubl, cii, other = parse(SAMPLE_01_01A_UBL), parse(SAMPLE_01_01A_CII), parse(SAMPLE_01_02A_UBL)
        # Same seller, so only the number differs. The files spell the VAT id "DE 123456789" and "DE123456789".
        self.assertEqual((ubl.seller.vat_id or "").replace(" ", ""), other.seller.vat_id)
        self.assertNotEqual(ubl.number, other.number)
        checked_on = ubl.issue_date
        assert checked_on is not None
        twin = sanity_hints(cii, checked_on=checked_on, previous=[PreviousCheck("ubl-01.01a", ubl)])
        self.assertEqual(codes(twin), ["possible_duplicate"])
        self.assertEqual(twin[0].values, {"number": "123456XX", "previous_check_id": "ubl-01.01a"})
        later = sanity_hints(other, checked_on=DAY, previous=[PreviousCheck("ubl-01.01a", ubl)])
        self.assertNotIn("possible_duplicate", codes(later))


class RealFilesTest(unittest.TestCase):
    """Every official invoice NoCap can parse, checked on its own issue date."""

    parsed: dict[str, Invoice]

    @classmethod
    def setUpClass(cls) -> None:
        missing = fetch.problems()
        if missing:
            message = "run `python data/samples/zugferd/fetch.py` first: " + "; ".join(missing)
            if os.environ.get("NOCAP_REQUIRE_SAMPLES") == "1":
                raise AssertionError(message)
            raise unittest.SkipTest(message)
        cls.parsed = {}
        for path in sorted(XRECHNUNG.rglob("*.xml")) + sorted(fetch.FILES.rglob("*.pdf")):
            d = detect(path.read_bytes())
            if d.xml is not None and d.syntax is not None:
                cls.parsed[path.name] = (parse_ubl if d.syntax == "ubl" else parse_cii)(d.xml)

    def test_count(self) -> None:
        # 86 KoSIT samples + 57 ZUGFeRD invoices (the FeRD validation reports carry no XML).
        self.assertEqual(len(self.parsed), 143)

    def test_due_before_issue_exactly_where_the_files_say_so(self) -> None:
        found = {}
        for name, inv in self.parsed.items():
            assert inv.issue_date is not None, name
            for hint in sanity_hints(inv, checked_on=inv.issue_date):
                if hint.code == "due_before_issue":
                    found[name] = (hint.values["due_date"], hint.values["issue_date"])
        self.assertEqual(found, DUE_BEFORE_ISSUE)

    def test_no_official_invoice_is_dated_after_its_own_issue_date(self) -> None:
        for name, inv in self.parsed.items():
            assert inv.issue_date is not None, name
            with self.subTest(name):
                self.assertNotIn("issue_date_in_future", codes(sanity_hints(inv, checked_on=inv.issue_date)))

    def test_hints_never_carry_a_rule_id(self) -> None:
        everything = [PreviousCheck(name, inv) for name, inv in self.parsed.items()]
        for name, inv in self.parsed.items():
            previous = [p for p in everything if p.check_id != name]
            for hint in sanity_hints(inv, checked_on=DAY, previous=previous):
                dumped = json.dumps(hint.model_dump(mode="json"))
                with self.subTest(name=name, hint=hint.code):
                    self.assertNotRegex(dumped, r"\b(BR|PEPPOL|CII|UBL)-[A-Z0-9-]+")
                    self.assertTrue(all(t.startswith(("BT-", "BG-")) for t in hint.business_terms))


class ContractTest(unittest.TestCase):
    """What the engine produces is exactly what openapi.yaml's Hint schema allows (Proposal 4)."""

    def test_codes_match_the_contract(self) -> None:
        enum = load_spec()["components"]["schemas"]["Hint"]["properties"]["code"]["enum"]
        self.assertEqual(set(enum), set(get_args(HintCode)))

    def test_every_hint_the_engine_makes_fits_the_schema(self) -> None:
        schema = validator_for(load_spec(), "/components/schemas/Hint")
        made = [
            *sanity_hints(invoice(issue_date=date(2026, 12, 5), due_date=date(2026, 11, 1)), checked_on=DAY),
            *sanity_hints(invoice(due_date=date(2026, 11, 1), currency=None), checked_on=DAY),
            *sanity_hints(invoice(due_date=None), checked_on=DAY, previous=[PreviousCheck("c-1", invoice())]),
        ]
        self.assertEqual({h.code for h in made}, set(get_args(HintCode)))
        for hint in made:
            with self.subTest(hint.code, values=sorted(hint.values)):
                self.assertEqual(list(schema.iter_errors(hint.model_dump(mode="json"))), [])


if __name__ == "__main__":
    unittest.main()

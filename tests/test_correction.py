"""Proposal-only correction scaffold: no guessed data, no in-place edits, KoSIT revalidation gate."""

import json
import sys
import unittest
from datetime import UTC, date, datetime
from pathlib import Path
from typing import NoReturn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from nocap.cii import parse_cii  # noqa: E402
from nocap.correction import (  # noqa: E402
    ApprovalError,
    CorrectionProposal,
    apply_to_copy,
    proposals_for,
    render_dry_run,
    revalidate_copy,
)
from nocap.kosit import Finding, KositError, Location  # noqa: E402
from nocap.ubl import parse_ubl  # noqa: E402

BROKEN = ROOT / "data" / "broken"
NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)


def finding(rule_id: str, *, finding_id: str = "f1", severity: str = "error") -> Finding:
    return Finding(
        id=finding_id,
        step="business_rules",
        rule_id=rule_id,
        severity=severity,  # type: ignore[arg-type]  # test helper accepts arbitrary input for unknown cases
        tolerated=False,
        category="other_business_rule",
        category_source=None,
        business_terms=[],
        location=Location(xpath=None, line=None),
        kosit_message="masked",
    )


class FixtureProposalTest(unittest.TestCase):
    def test_missing_seller_city_becomes_a_question_not_a_guess(self) -> None:
        original = (BROKEN / "ubl-no-seller-city.xml").read_bytes()
        invoice = parse_ubl(original)
        self.assertIsNone(invoice.seller.city)

        proposals = proposals_for(invoice, [finding("BR-DE-3")])

        self.assertEqual(len(proposals), 1)
        proposal = proposals[0]
        self.assertEqual(proposal.field_path, "seller.city")
        self.assertIsNone(proposal.current_value)
        self.assertIsNone(proposal.proposed_value)
        self.assertTrue(proposal.needs_user_input)
        self.assertIn("Welche Stadt", proposal.question_de or "")
        self.assertIn("Which city", proposal.question_en or "")
        self.assertEqual((invoice.seller.city, (BROKEN / "ubl-no-seller-city.xml").read_bytes()), (None, original))

    def test_broken_amount_fixture_only_asks_the_user(self) -> None:
        invoice = parse_ubl((BROKEN / "ubl-wrong-vat-amount.xml").read_bytes())

        proposals = proposals_for(invoice, [finding("BR-CO-14")])

        self.assertEqual(proposals[0].field_path, "totals.vat")
        self.assertTrue(proposals[0].needs_user_input)
        self.assertIsNone(proposals[0].proposed_value)
        self.assertIn("keine Steuerbeträge", proposals[0].rationale_de)

    def test_cii_total_fixture_never_proposes_a_replacement_amount(self) -> None:
        invoice = parse_cii((BROKEN / "cii-grand-total-mismatch.xml").read_bytes())

        proposals = proposals_for(invoice, [finding("BR-CO-15"), finding("BR-CO-16", finding_id="f2")])

        self.assertEqual([proposal.field_path for proposal in proposals], ["totals.with_vat", "totals.payable"])
        self.assertTrue(all(proposal.needs_user_input for proposal in proposals))
        self.assertTrue(all(proposal.proposed_value is None for proposal in proposals))


class ProposalAndApprovalTest(unittest.TestCase):
    def setUp(self) -> None:
        self.original_bytes = (BROKEN / "ubl-no-seller-city.xml").read_bytes()
        self.parsed_invoice = parse_ubl(self.original_bytes)
        self.invoice = self.parsed_invoice.model_copy(
            update={
                "seller": self.parsed_invoice.seller.model_copy(
                    update={"name": "SENSITIVE MARKER", "city": "  Berlin  "}
                )
            }
        )
        self.proposals = proposals_for(self.invoice, [finding("BR-DE-3")])
        self.proposal = self.proposals[0]

    def test_allowlisted_trim_is_explicitly_approval_gated_and_copy_only(self) -> None:
        self.assertEqual((self.proposal.proposed_value, self.proposal.needs_user_input), ("Berlin", False))
        with self.assertRaises(ApprovalError):
            apply_to_copy(self.invoice, self.proposals, {})

        copied, audit = apply_to_copy(self.invoice, self.proposals, {self.proposal.proposal_id: True}, now=NOW)

        self.assertEqual(self.invoice.seller.city, "  Berlin  ")
        self.assertEqual(copied.seller.city, "Berlin")
        self.assertIsNot(copied, self.invoice)
        self.assertIsNone(self.parsed_invoice.seller.city)
        self.assertEqual((BROKEN / "ubl-no-seller-city.xml").read_bytes(), self.original_bytes)
        self.assertEqual((audit.approved_count, audit.rejected_count), (1, 0))
        rendered_audit = json.dumps(audit.__dict__)
        self.assertNotIn("SENSITIVE MARKER", rendered_audit)
        self.assertNotIn("Berlin", rendered_audit)
        self.assertEqual(
            audit,
            type(audit)(
                timestamp="2026-12-21T12:00:00Z",
                rule_ids=("BR-DE-3",),
                field_paths=("seller.city",),
                approved_count=1,
                rejected_count=0,
            ),
        )

    def test_explicit_rejection_returns_an_unchanged_new_copy_and_audit(self) -> None:
        copied, audit = apply_to_copy(self.invoice, self.proposals, {self.proposal.proposal_id: False}, now=NOW)

        self.assertIsNot(copied, self.invoice)
        self.assertEqual(copied.seller.city, "  Berlin  ")
        self.assertEqual((audit.approved_count, audit.rejected_count), (0, 1))

    def test_unknown_approval_and_needs_input_approval_are_refused(self) -> None:
        with self.assertRaises(ApprovalError):
            apply_to_copy(self.invoice, self.proposals, {self.proposal.proposal_id: True, "unknown": False})

        missing_invoice = parse_ubl((BROKEN / "ubl-no-seller-city.xml").read_bytes())
        needs_input = proposals_for(missing_invoice, [finding("BR-DE-3")])
        with self.assertRaises(ApprovalError):
            apply_to_copy(missing_invoice, needs_input, {needs_input[0].proposal_id: True})

    def test_unknown_rules_and_non_errors_are_ignored(self) -> None:
        self.assertEqual(proposals_for(self.invoice, [finding("BR-UNKNOWN-999")]), ())
        self.assertEqual(proposals_for(self.invoice, [finding("BR-DE-3", severity="warning")]), ())

    def test_diff_is_bilingual_and_can_redact_values(self) -> None:
        de = render_dry_run(self.proposals, "de", redact_current=True)
        en = render_dry_run(self.proposals, "en")

        self.assertIn("Vorschau", de)
        self.assertIn("[geschwärzt]", de)
        self.assertNotIn("Berlin", de)
        self.assertIn("Correction proposals", en)
        self.assertIn("  Berlin  ", en)
        self.assertIn("seller.city", en)

    def test_revalidation_is_an_explicit_serializer_hook_not_a_fake_verdict(self) -> None:
        invoice_bytes = (ROOT / "validator" / "fixtures" / "01.01a-INVOICE_ubl.xml").read_bytes()
        with self.assertRaisesRegex(NotImplementedError, "serialize the approved invoice copy"):
            revalidate_copy("copy.xml", self.invoice, checked_on=date(2026, 12, 21))

        seen: list[bytes] = []

        def validate(data: bytes) -> NoReturn:
            seen.append(data)
            raise KositError("validator unavailable")

        with self.assertRaisesRegex(KositError, "validator unavailable"):
            revalidate_copy(
                "copy.xml",
                self.invoice,
                checked_on=date(2026, 12, 21),
                serialize=lambda _: invoice_bytes,
                validate=validate,
            )

        self.assertEqual(seen, [invoice_bytes])

    def test_proposal_shape_defaults_to_human_approval(self) -> None:
        proposal = CorrectionProposal(
            proposal_id="f1:BR-DE-3:seller.city",
            rule_id="BR-DE-3",
            field_path="seller.city",
            current_value=None,
            proposed_value=None,
            needs_user_input=True,
            question_de="Welche Stadt?",
            question_en="Which city?",
            rationale_de="Fehlt.",
            rationale_en="Missing.",
            confidence="low",
            source="deterministic_rule",
            risk_level="high",
        )
        self.assertTrue(proposal.human_approval_required)


if __name__ == "__main__":
    unittest.main()

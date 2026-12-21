"""Deterministic, approval-gated correction proposals for an invoice copy.

This scaffold never decides legal or tax correctness. It uses a small rule allowlist to suggest
only surrounding-whitespace normalisation; all other supported findings ask the user what to do.
KoSIT remains the only source of a validation verdict.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Literal

from nocap.kosit import Finding
from nocap.model import Invoice
from nocap.result import Checked, Explainer, Validate, check_file, validate_with_kosit

Risk = Literal["low", "high"]
Language = Literal["de", "en"]


@dataclass(frozen=True)
class _Rule:
    field_path: str
    label_de: str
    label_en: str
    question_de: str
    question_en: str
    rationale_de: str
    rationale_en: str


@dataclass(frozen=True)
class CorrectionProposal:
    """A redaction-friendly proposal; current/proposed values are display data, not audit data."""

    proposal_id: str
    rule_id: str
    field_path: str
    current_value: str | None
    proposed_value: str | None
    needs_user_input: bool
    question_de: str | None
    question_en: str | None
    rationale_de: str
    rationale_en: str
    confidence: Literal["high", "low"]
    source: Literal["deterministic_rule"]
    risk_level: Risk
    human_approval_required: bool = True


@dataclass(frozen=True)
class AuditRecord:
    """Metadata only: never includes invoice/proposal values, names, ids or XML."""

    timestamp: str
    rule_ids: tuple[str, ...]
    field_paths: tuple[str, ...]
    approved_count: int
    rejected_count: int


class ApprovalError(ValueError):
    """The approval decisions do not exactly cover a safe set of proposals."""


_RULES: dict[str, _Rule] = {
    "BR-DE-3": _Rule(
        "seller.city",
        "Ort des Verkäufers",
        "seller's city",
        "Welche Stadt soll für den Verkäufer eingetragen werden?",
        "Which city should be entered for the seller?",
        "Die Validator-Regel meldet, dass die Stadt des Verkäufers fehlt. "
        "NoCap kann sie nicht aus anderen Angaben ableiten.",
        "The validator rule reports that the seller's city is missing. NoCap cannot derive it from other invoice data.",
    ),
    "BR-DE-7": _Rule(
        "seller.email",
        "E-Mail-Adresse des Verkäufers",
        "seller's email address",
        "Welche E-Mail-Adresse des Verkäufers soll eingetragen werden?",
        "Which seller email address should be entered?",
        "Die Validator-Regel meldet, dass die E-Mail-Adresse des Verkäufers fehlt.",
        "The validator rule reports that the seller's email address is missing.",
    ),
    "BR-DE-15": _Rule(
        "buyer_reference",
        "Käuferreferenz",
        "buyer's reference",
        "Welche Käuferreferenz soll eingetragen werden?",
        "Which buyer reference should be entered?",
        "Die Validator-Regel meldet, dass die Käuferreferenz fehlt.",
        "The validator rule reports that the buyer's reference is missing.",
    ),
    "BR-CL-01": _Rule(
        "type_code",
        "Rechnungstyp",
        "invoice type",
        "Welcher Rechnungstyp trifft auf dieses Dokument zu?",
        "Which invoice type applies to this document?",
        "Der vorhandene Rechnungstyp wird von der Regel beanstandet; NoCap wählt keinen Ersatzcode.",
        "The existing invoice type is flagged by the rule; NoCap will not choose a replacement code.",
    ),
    "BR-CL-04": _Rule(
        "currency",
        "Rechnungswährung",
        "invoice currency",
        "Welcher Währungscode ist auf der Rechnung gemeint?",
        "Which currency code is intended on the invoice?",
        "Der vorhandene Währungscode wird beanstandet; NoCap leitet keine Währung ab.",
        "The existing currency code is flagged; NoCap does not infer a currency.",
    ),
    "BR-DE-16": _Rule(
        "seller.vat_id",
        "Umsatzsteuer-ID des Verkäufers",
        "seller's VAT identifier",
        "Welche Verkäufer-Steuerkennung soll eingetragen werden (USt-IdNr., Steuernummer oder Steuervertretung)?",
        "Which seller tax identifier should be entered (VAT ID, tax number or tax representative)?",
        "Die Regel verlangt eine Verkäufer-Steuerkennung, legt aber nicht fest, "
        "welche fehlende Kennung einzutragen ist.",
        "The rule requires a seller tax identifier but does not determine which missing identifier to enter.",
    ),
    "BR-S-02": _Rule(
        "seller.vat_id",
        "Umsatzsteuer-ID des Verkäufers",
        "seller's VAT identifier",
        "Welche Verkäufer-Steuerkennung soll eingetragen werden?",
        "Which seller tax identifier should be entered?",
        "Die Regel beanstandet die fehlende Verkäufer-Steuerkennung. NoCap erfindet keine Kennung.",
        "The rule flags a missing seller tax identifier. NoCap will not invent an identifier.",
    ),
    "BR-CO-10": _Rule(
        "totals.line_net",
        "Nettosumme der Rechnungszeilen",
        "invoice line net total",
        "Bitte prüfen Sie die Nettobeträge der Rechnungszeilen und deren Summe. Welcher Wert ist beabsichtigt?",
        "Please check the invoice line net amounts and their sum. Which value is intended?",
        "Die Regel meldet eine Abweichung bei der Summe der Zeilen-Nettobeträge. NoCap ändert keine Beträge.",
        "The rule reports an inconsistency in the sum of line net amounts. NoCap does not change amounts.",
    ),
    "BR-CO-13": _Rule(
        "totals.without_vat",
        "Nettogesamtbetrag",
        "total amount without VAT",
        "Bitte prüfen Sie Zeilen, Zu- und Abschläge sowie den Nettogesamtbetrag. Welcher Wert ist beabsichtigt?",
        "Please check the lines, charges/allowances and total without VAT. Which value is intended?",
        "Die Regel meldet eine Abweichung im Nettogesamtbetrag. NoCap ändert keine Beträge.",
        "The rule reports an inconsistency in the total without VAT. NoCap does not change amounts.",
    ),
    "BR-CO-14": _Rule(
        "totals.vat",
        "Umsatzsteuerbetrag",
        "VAT amount",
        "Bitte prüfen Sie Umsatzsteuer-Aufschlüsselung und Gesamtsteuerbetrag. Welcher Wert ist beabsichtigt?",
        "Please check the VAT breakdown and total VAT amount. Which value is intended?",
        "Die Regel meldet eine Abweichung bei der Umsatzsteuer. NoCap berechnet oder ändert keine Steuerbeträge.",
        "The rule reports a VAT inconsistency. NoCap does not calculate or change tax amounts.",
    ),
    "BR-CO-15": _Rule(
        "totals.with_vat",
        "Bruttogesamtbetrag",
        "total amount with VAT",
        "Bitte prüfen Sie Netto-, Steuer- und Bruttogesamtbetrag. Welcher Wert ist beabsichtigt?",
        "Please check the net, VAT and gross totals. Which value is intended?",
        "Die Regel meldet eine Abweichung zwischen Netto-, Steuer- und Bruttogesamtbetrag. NoCap ändert keine Beträge.",
        "The rule reports an inconsistency between net, VAT and gross totals. NoCap does not change amounts.",
    ),
    "BR-CO-16": _Rule(
        "totals.payable",
        "Zahlbetrag",
        "amount due",
        "Bitte prüfen Sie Gesamtbetrag, Vorauszahlungen, Rundung und Zahlbetrag. Welcher Wert ist beabsichtigt?",
        "Please check the total, prepayments, rounding and amount due. Which value is intended?",
        "Die Regel meldet eine Abweichung beim Zahlbetrag. NoCap ändert keine Beträge.",
        "The rule reports an inconsistency in the amount due. NoCap does not change amounts.",
    ),
}

_NORMALIZE_FIELDS = frozenset(
    {"seller.city", "seller.email", "buyer_reference", "type_code", "currency", "seller.vat_id"}
)


def _read(invoice: Invoice, field_path: str) -> object:
    value: object = invoice
    for part in field_path.split("."):
        value = getattr(value, part)
    return value


def _display(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, date | datetime):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, str):
        return value
    return str(value)


def proposals_for(invoice: Invoice, findings: Sequence[Finding]) -> tuple[CorrectionProposal, ...]:
    """Create proposals only for explicit, supported error rules; unknown rules are ignored."""
    proposals: list[CorrectionProposal] = []
    for finding in findings:
        if finding.severity != "error":
            continue
        rule = _RULES.get(finding.rule_id)
        if rule is None:
            continue
        current = _read(invoice, rule.field_path)
        safe_value = current.strip() if isinstance(current, str) else None
        can_normalize = (
            rule.field_path in _NORMALIZE_FIELDS
            and isinstance(current, str)
            and bool(safe_value)
            and safe_value != current
        )
        proposals.append(
            CorrectionProposal(
                proposal_id=f"{finding.id}:{finding.rule_id}:{rule.field_path}",
                rule_id=finding.rule_id,
                field_path=rule.field_path,
                current_value=_display(current),
                proposed_value=safe_value if can_normalize else None,
                needs_user_input=not can_normalize,
                question_de=None if can_normalize else rule.question_de,
                question_en=None if can_normalize else rule.question_en,
                rationale_de=(
                    "Es wird nur umgebender Leerraum entfernt; der Textinhalt bleibt unverändert."
                    if can_normalize
                    else rule.rationale_de
                ),
                rationale_en=(
                    "Only surrounding whitespace is removed; the text content remains unchanged."
                    if can_normalize
                    else rule.rationale_en
                ),
                confidence="high" if can_normalize else "low",
                source="deterministic_rule",
                risk_level="low" if can_normalize else "high",
                human_approval_required=True,
            )
        )
    return tuple(proposals)


def render_dry_run(proposals: Sequence[CorrectionProposal], language: Language, *, redact_current: bool = False) -> str:
    """Render a read-only diff in German or English, optionally masking existing values."""
    if language not in ("de", "en"):
        raise ValueError("language must be 'de' or 'en'")
    if not proposals:
        return "Keine Korrekturvorschläge." if language == "de" else "No correction proposals."

    lines = [
        "Korrekturvorschläge (Vorschau, noch nicht angewendet):"
        if language == "de"
        else "Correction proposals (preview, not applied):"
    ]
    for proposal in proposals:
        current = (
            "[geschwärzt]"
            if redact_current and proposal.current_value is not None
            else (proposal.current_value if proposal.current_value is not None else "—")
        )
        if redact_current and not proposal.needs_user_input:
            next_step = "[geschwärzt]" if language == "de" else "[redacted]"
        elif proposal.needs_user_input:
            next_step = (proposal.question_de or "") if language == "de" else (proposal.question_en or "")
        else:
            next_step = proposal.proposed_value or ""
        labels = (
            ("Regel", "Feld", "Aktuell", "Nächster Schritt", "Begründung")
            if language == "de"
            else ("Rule", "Field", "Current", "Next step", "Rationale")
        )
        rule = _RULES.get(proposal.rule_id)
        field_label = (
            (rule.label_de if language == "de" else rule.label_en) if rule is not None else proposal.field_path
        )
        rationale = proposal.rationale_de if language == "de" else proposal.rationale_en
        lines.extend(
            (
                f"- {labels[0]}: {proposal.rule_id}",
                f"  {labels[1]}: {field_label} ({proposal.field_path})",
                f"  {labels[2]}: {current}",
                f"  {labels[3]}: {next_step}",
                f"  {labels[4]}: {rationale}",
            )
        )
    return "\n".join(lines)


def _write(invoice: Invoice, field_path: str, new_value: str) -> Invoice:
    parts = field_path.split(".")
    if len(parts) == 1:
        return invoice.model_copy(update={parts[0]: new_value})
    if len(parts) != 2:
        raise ApprovalError("proposal field path is not allowlisted")
    parent_name, child_name = parts
    parent = getattr(invoice, parent_name, None)
    if parent is None or not hasattr(parent, "model_copy") or not hasattr(parent, child_name):
        raise ApprovalError("proposal field path is not allowlisted")
    return invoice.model_copy(update={parent_name: parent.model_copy(update={child_name: new_value})})


def _validate_proposal(invoice: Invoice, proposal: CorrectionProposal) -> None:
    rule = _RULES.get(proposal.rule_id)
    if (
        rule is None
        or proposal.field_path != rule.field_path
        or proposal.source != "deterministic_rule"
        or proposal.human_approval_required is not True
    ):
        raise ApprovalError("unknown or non-allowlisted proposal")
    current = _read(invoice, rule.field_path)
    if _display(current) != proposal.current_value:
        raise ApprovalError("proposal is stale for this invoice copy")
    if proposal.needs_user_input:
        if proposal.proposed_value is not None or not proposal.question_de or not proposal.question_en:
            raise ApprovalError("needs-input proposal has an invalid shape")
    elif (
        not isinstance(current, str)
        or proposal.proposed_value != current.strip()
        or proposal.proposed_value == proposal.current_value
    ):
        raise ApprovalError("proposed value is not an allowlisted normalisation")


def apply_to_copy(
    invoice: Invoice,
    proposals: Sequence[CorrectionProposal],
    approvals: Mapping[str, bool],
    *,
    now: datetime | None = None,
) -> tuple[Invoice, AuditRecord]:
    """Apply explicitly approved safe proposals to a new immutable Invoice, never the input."""
    ids = [proposal.proposal_id for proposal in proposals]
    if len(ids) != len(set(ids)):
        raise ApprovalError("duplicate proposal ids are not allowed")
    if set(approvals) != set(ids):
        raise ApprovalError("provide exactly one explicit decision for every proposal")
    if any(type(approvals[proposal_id]) is not bool for proposal_id in ids):
        raise ApprovalError("each proposal decision must be true or false")

    copied = invoice.model_copy(deep=True)
    approved = 0
    rejected = 0
    for proposal in proposals:
        _validate_proposal(invoice, proposal)
        if approvals[proposal.proposal_id]:
            if proposal.human_approval_required is not True:
                raise ApprovalError("proposal approval requirement is invalid")
            if proposal.needs_user_input:
                raise ApprovalError("a needs-input proposal cannot be applied")
            if proposal.proposed_value is None:
                raise ApprovalError("approved proposal has no proposed value")
            copied = _write(copied, proposal.field_path, proposal.proposed_value)
            approved += 1
        else:
            rejected += 1

    moment = now or datetime.now(UTC)
    if moment.tzinfo is None:
        raise ValueError("audit timestamps must carry a time zone")
    audit = AuditRecord(
        timestamp=moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        rule_ids=tuple(proposal.rule_id for proposal in proposals),
        field_paths=tuple(proposal.field_path for proposal in proposals),
        approved_count=approved,
        rejected_count=rejected,
    )
    return copied, audit


Serializer = Callable[[Invoice], bytes]


def revalidate_copy(
    name: str,
    copied_invoice: Invoice,
    *,
    checked_on: date,
    serialize: Serializer | None = None,
    validate: Validate = validate_with_kosit,
    explainer: Explainer | None = None,
) -> Checked:
    """Serialize a copy and run the existing result/KoSIT path; serialization is not implemented yet.

    TODO(Phase G): add an XML serializer that preserves syntax and only serializes the approved copy.
    No verdict is fabricated: with a serializer, check_file delegates to the configured KoSIT validator.
    """
    if serialize is None:
        raise NotImplementedError("TODO(Phase G): serialize the approved invoice copy before revalidation")
    data = serialize(copied_invoice)
    if not isinstance(data, bytes):
        raise TypeError("invoice serializer must return bytes")
    return check_file(name, data, checked_on=checked_on, validate=validate, explainer=explainer)

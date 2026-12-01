"""One uploaded file → the check result of the contract (contracts/openapi.yaml, schema CheckResult).

The steps, in order: detect the format → ask KoSIT, unless the file was already decided before it
(pre-KoSIT reasons, Proposal 3; a ZUGFeRD profile KoSIT's rule set does not cover, Proposal 7) → read
the invoice summary from the XML → headline from the verdict (nocap.headline, Proposal 6; a fixed
template, no model) → explain each error → sanity hints → JSON.

KoSIT decides validity; this module only copies its verdict. Explanations come from an Explainer.
With the API off (ApiOff, the default) every error's explanation is `unavailable` and the UI shows
KoSIT's own message; everything else in the result is the same. An explainer that fails also gives
`unavailable`: an explanation is help on top of the result, so it can never cost the user the result.

Sanity hints (nocap.hints, Proposal 4) sit next to the findings and never change the colour. They
depend on the day of the check, so the caller passes that day; a file decided before KoSIT gets none
(it is not an e-invoice or could not be checked, so its due date is not the point).

Not here yet: storing the upload and report and the history behind `possible_duplicate` (Phase 4),
and the retention period behind `delete_after` (Sreya's decision).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import tempfile
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Protocol

from nocap import headline
from nocap.cii import parse_cii
from nocap.explanation import Explanation
from nocap.formats import Detected, PreKositReason, detect
from nocap.hints import PreviousCheck, sanity_hints
from nocap.kosit import Finding, KositRun, run_kosit
from nocap.model import Invoice
from nocap.summary import invoice_summary, specification
from nocap.ubl import parse_ubl

logger = logging.getLogger("nocap.result")


class Explainer(Protocol):
    def explain(self, finding: Finding) -> Explanation: ...


class ApiOff:
    """No API key: nothing leaves NoCap, and every error is shown with KoSIT's own message."""

    def explain(self, finding: Finding) -> Explanation:
        return Explanation.unavailable()


def explainer_from_env(env: Mapping[str, str] = os.environ) -> Explainer:
    """ANTHROPIC_API_KEY set → Claude (model from NOCAP_MODEL); not set → ApiOff. Nothing else turns it on.

    The SDK is imported only here, after the key check, so a NoCap without a key never loads it.
    Claude comes with the explanation cache (file from NOCAP_EXPLANATION_CACHE, nocap.cache) and
    logs one cost line per request (nocap.costs).
    """
    key = env.get("ANTHROPIC_API_KEY", "").strip()
    if not key:
        return ApiOff()
    from nocap.cache import ExplanationCache
    from nocap.claude import DEFAULT_MODEL, ClaudeExplainer
    from nocap.costs import log_call

    model = env.get("NOCAP_MODEL", "").strip() or DEFAULT_MODEL
    return ClaudeExplainer.from_key(key, model=model, cache=ExplanationCache.from_env(env), on_call=log_call)


Validate = Callable[[bytes], KositRun]


def validate_with_kosit(xml: bytes) -> KositRun:
    """The real validator: the pinned KoSIT image in Docker (nocap.kosit.run_kosit)."""
    with tempfile.TemporaryDirectory(prefix="nocap-upload-") as tmp:
        path = Path(tmp, "invoice.xml")
        path.write_bytes(xml)
        return run_kosit(path)


@dataclass(frozen=True)
class Checked:
    """Everything a check produced: the result body, and KoSIT's report files if it was asked."""

    body: dict[str, Any]  # file, format, invoice, validation, summary, findings, hints
    kosit: KositRun | None


def check_file(
    name: str,
    data: bytes,
    *,
    checked_on: date,
    previous: Iterable[PreviousCheck] = (),
    validate: Validate = validate_with_kosit,
    explainer: Explainer | None = None,
) -> Checked:
    """Check one upload. Raises KositError if the validator itself fails (the check then failed).

    `checked_on` is the day of the check in Berlin; `previous` are the user's earlier checks.
    """
    explainer = explainer or ApiOff()
    detected = detect(data)
    reason = detected.pre_kosit_reason
    if reason is not None or not detected.profile_covered:
        return Checked(body=_not_checked(name, data, detected, reason), kosit=None)
    if detected.xml is None:  # only unsafe XML has none, and that never reaches this point
        raise ValueError("no XML to validate")

    run = validate(detected.xml)
    report = run.report
    invoice = _parse(detected)
    hints = sanity_hints(invoice, checked_on=checked_on, previous=previous) if invoice is not None else ()
    body = {
        "file": _file(name, data, detected),
        "format": _format(detected),
        "invoice": invoice_summary(invoice) if invoice is not None else None,
        "validation": {
            "engine": report.engine,
            "configuration": report.configuration,
            "scenario": report.scenario,
            "assessment": report.assessment,
            "outcome": report.outcome,
            "invalid_reason": report.invalid_reason,
            "counts": report.counts,
        },
        "summary": headline.summary(report.outcome, report.invalid_reason, report.counts),
        "findings": [{**asdict(f), "explanation": _explain(explainer, f)} for f in report.findings],
        "hints": [h.model_dump(mode="json") for h in hints],
    }
    return Checked(body=body, kosit=run)


def result_document(
    check_id: str, created_at: datetime, completed_at: datetime, delete_after: datetime, checked: Checked
) -> dict[str, Any]:
    """The full CheckResult as GET /v1/checks/{id}/result returns it."""
    base = f"/v1/checks/{check_id}"
    asked = checked.kosit is not None
    return {
        "id": check_id,
        "status": "done",
        "created_at": _timestamp(created_at),
        "completed_at": _timestamp(completed_at),
        "delete_after": _timestamp(delete_after),
        **checked.body,
        "links": {
            "self": base,
            "result": f"{base}/result",
            "report_xml": f"{base}/report?format=xml" if asked else None,
            "report_html": f"{base}/report?format=html" if asked else None,
            "export_csv": f"{base}/export?format=csv",
            "export_pdf": f"{base}/export?format=pdf",
        },
    }


def _not_checked(name: str, data: bytes, detected: Detected, reason: PreKositReason | None) -> dict[str, Any]:
    """A file decided before KoSIT: no verdict from KoSIT, so `assessment` is null, never "reject".

    With a reason the outcome is invalid (red). Without one the profile is BASIC or EXTENDED, which the
    rule set does not cover: outcome not_covered, neither red nor green, and no invalid_reason.
    """
    outcome: headline.ResultOutcome = "invalid" if reason is not None else "not_covered"
    return {
        "file": _file(name, data, detected),
        "format": _format(detected),
        # A ZUGFeRD file with a profile we don't send has readable XML, and its summary tells the user
        # which invoice this is (and, for MINIMUM/BASIC-WL, which sender to ask for a real e-invoice).
        # The other reasons have no XML to read.
        "invoice": _summary(detected) if reason in ("profile_not_allowed", None) else None,
        "validation": {
            "engine": None,
            "configuration": None,
            "scenario": None,
            "assessment": None,
            "outcome": outcome,
            "invalid_reason": reason,
            "counts": {"error": 0, "warning": 0, "information": 0},
        },
        "summary": headline.summary(outcome, reason, {}),
        "findings": [],
        "hints": [],
    }


def _explain(explainer: Explainer, finding: Finding) -> dict[str, Any] | None:
    if finding.severity != "error":
        return None  # the contract explains errors only
    try:
        explanation = explainer.explain(finding)
    except Exception as exc:  # noqa: BLE001 - whatever went wrong, the user still gets KoSIT's message
        # Logged, not swallowed: class name only, never the message (it may hold request data).
        line = {"event": "explainer_failed", "rule_id": finding.rule_id, "error": type(exc).__name__}
        logger.warning(json.dumps(line, sort_keys=True))
        explanation = Explanation.unavailable()
    return explanation.model_dump(mode="json")


def _file(name: str, data: bytes, detected: Detected) -> dict[str, Any]:
    return {
        "name": name,
        "size_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "media_type": "application/pdf" if detected.container == "pdf" else "application/xml",
    }


def _format(detected: Detected) -> dict[str, Any]:
    return {
        "syntax": detected.syntax,
        "container": detected.container,
        "specification": specification(detected.customization_id),
        "profile": detected.profile,
        "customization_id": detected.customization_id,
    }


def _parse(detected: Detected) -> Invoice | None:
    if detected.xml is None or detected.syntax is None:
        return None
    parse = parse_ubl if detected.syntax == "ubl" else parse_cii
    return parse(detected.xml)


def _summary(detected: Detected) -> dict[str, str | int | None] | None:
    invoice = _parse(detected)
    return invoice_summary(invoice) if invoice is not None else None


def _timestamp(moment: datetime) -> str:
    if moment.tzinfo is None:
        raise ValueError("timestamps must carry a time zone")
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

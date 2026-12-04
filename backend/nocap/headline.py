"""The headline of a check result, in German and English, from a fixed template (no LLM).

Why a template: the headline is the one sentence a user reads first, and the only one that sounds
like a verdict. So it is never written by a model. It comes from three facts the validator already
decided (outcome, invalid_reason, counts), and every legal statement in it is taken from
docs/PROBLEM.md ("What this means for NoCap"):

- green / yellow: point 5, "passes the official format and business rules", never "correct".
- the three kinds of rule error: point 4, the same fixed sentences the explanations must start with
  (nocap.prompt.CATEGORY_STATEMENTS), so the headline and the explanations can't disagree.
- MINIMUM / BASIC-WL: point 3. A PDF without invoice XML: point 2 ("not an e-invoice"). A file NoCap
  refused or could not read: "We could not check this file", never "invalid", because nothing was
  checked.
- BASIC / EXTENDED (outcome not_covered): only what we know, that NoCap's official rule set does not
  cover the profile, and that this says nothing about validity. No legal claim (contract Proposal 7).

`code` is the outcome, or the invalid_reason when the outcome is invalid, or profile_not_covered when
it is not_covered, so a reader of the result can branch on one value. `detail` counts KoSIT's
messages when KoSIT was asked, and otherwise says why the file was not checked.

Contract: `summary` in CheckResult (contracts/openapi.yaml 0.1.5, schema ResultSummary), filled by
nocap.result.check_file; the PDF export (Phase 4) uses the same sentences.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Literal, TypedDict

from nocap.formats import PreKositReason
from nocap.kosit import InvalidReason, Outcome
from nocap.prompt import CATEGORY_STATEMENTS

# Every invalid_reason in the contract: KoSIT's (nocap.kosit) and the four decided before KoSIT.
Reason = InvalidReason | PreKositReason
# The result's outcome: KoSIT's three, plus not_covered when KoSIT has no scenario for the profile.
ResultOutcome = Outcome | Literal["not_covered"]
SummaryCode = Outcome | Reason | Literal["profile_not_covered"]

_PASSES = (
    "Passes the official format and business rules.",
    "Entspricht den offiziellen Format- und Geschäftsregeln.",  # TODO(de-review)
)
_REJECTED = (
    "The official validator rejects this file.",
    "Der offizielle Validator weist diese Datei zurück.",  # TODO(de-review)
)
_NOT_CHECKED = (
    "We could not check this file.",
    "Wir konnten diese Datei nicht prüfen.",  # TODO(de-review)
)


def _join(*sentences: tuple[str, str]) -> tuple[str, str]:
    return " ".join(s[0] for s in sentences), " ".join(s[1] for s in sentences)


# (headline, detail) per code, each as (en, de). A detail of None means "use the count line": that is
# every code where KoSIT was asked. The ones decided before KoSIT (contract Proposals 3 and 7) say why instead.
_TEXT: dict[SummaryCode, tuple[tuple[str, str], tuple[str, str] | None]] = {
    "valid": (_PASSES, None),
    "valid_with_notes": (
        _join(
            _PASSES,
            (
                "The validator noted something you should look at.",
                "Der Validator hat etwas angemerkt, das Sie ansehen sollten.",  # TODO(de-review)
            ),
        ),
        None,
    ),
    "format_error": (CATEGORY_STATEMENTS["format"], None),
    "unknown_document_type": (
        (
            "No official XRechnung rule set matches this file.",
            "Zu dieser Datei passt kein offizielles XRechnung-Regelwerk.",  # TODO(de-review)
        ),
        None,
    ),
    "vat_relevant_rule_error": (CATEGORY_STATEMENTS["vat_relevant"], None),
    "unclassified_rule_error": (_join(_REJECTED, CATEGORY_STATEMENTS["unclassified"]), None),
    "other_rule_error_only": (CATEGORY_STATEMENTS["other_business_rule"], None),
    "no_embedded_xml": (
        (
            "This is not an e-invoice: the PDF contains no invoice data (XML).",
            "Das ist keine E-Rechnung: Das PDF enthält keine Rechnungsdaten (XML).",  # TODO(de-review)
        ),
        (
            "NoCap only reads the invoice XML, never the picture of the PDF.",
            "NoCap liest nur das Rechnungs-XML, nie das Bild des PDFs.",  # TODO(de-review)
        ),
    ),
    "profile_not_allowed": (
        (
            "This ZUGFeRD profile (MINIMUM or BASIC-WL) is not a valid e-invoice.",
            "Dieses ZUGFeRD-Profil (MINIMUM oder BASIC-WL) ist keine gültige E-Rechnung.",  # TODO(de-review)
        ),
        (
            "The file contains XML, but this profile does not carry all the data an e-invoice needs.",
            "Die Datei enthält XML, aber dieses Profil enthält nicht alle Angaben einer E-Rechnung.",  # TODO(de-review)
        ),
    ),
    "unsafe_xml": (
        _NOT_CHECKED,
        (
            "The XML contains a DTD or entities, which NoCap refuses for safety.",
            "Das XML enthält eine DTD oder Entities; NoCap lehnt das aus Sicherheitsgründen ab.",  # TODO(de-review)
        ),
    ),
    "unreadable_pdf": (
        _NOT_CHECKED,
        (
            "The PDF cannot be read.",
            "Das PDF lässt sich nicht lesen.",  # TODO(de-review)
        ),
    ),
    "profile_not_covered": (
        (
            "NoCap cannot check this ZUGFeRD profile (BASIC or EXTENDED) yet.",
            "NoCap kann dieses ZUGFeRD-Profil (BASIC oder EXTENDED) noch nicht prüfen.",  # TODO(de-review)
        ),
        (
            "The official XRechnung rule set NoCap uses does not cover this profile. "
            "This says nothing about whether the invoice is valid.",
            "Das offizielle XRechnung-Regelwerk, das NoCap nutzt, deckt dieses Profil nicht ab. "  # TODO(de-review)
            "Das sagt nichts darüber aus, ob die Rechnung gültig ist.",  # TODO(de-review)
        ),
    ),
}

# (singular, plural) per severity, (en, de).
_COUNT_WORDS = {
    "error": (("error", "errors"), ("Fehler", "Fehler")),  # TODO(de-review)
    "warning": (("warning", "warnings"), ("Warnung", "Warnungen")),  # TODO(de-review)
    "information": (
        ("information message", "information messages"),
        ("Information", "Informationen"),  # TODO(de-review)
    ),
}
_NOTHING = (
    "The validator reported no errors or warnings.",
    "Der Validator hat keine Fehler oder Warnungen gemeldet.",  # TODO(de-review)
)


class SummaryText(TypedDict):
    headline: str
    detail: str | None


class Summary(TypedDict):
    code: SummaryCode
    de: SummaryText
    en: SummaryText


def code(outcome: ResultOutcome, invalid_reason: Reason | None) -> SummaryCode:
    if outcome == "not_covered":
        return "profile_not_covered"
    if outcome != "invalid":
        return outcome
    if invalid_reason is None:
        raise ValueError("an invalid outcome always has an invalid_reason")
    return invalid_reason


def count_line(counts: Mapping[str, int], language: str) -> str:
    """'2 errors, 1 warning' / '2 Fehler, 1 Warnung'; zero counts are left out."""
    pick = 0 if language == "en" else 1
    parts = []
    for severity, words in _COUNT_WORDS.items():
        n = counts.get(severity, 0)
        if n:
            parts.append(f"{n} {words[pick][0 if n == 1 else 1]}")
    return ", ".join(parts) + "." if parts else _NOTHING[pick]


def summary(outcome: ResultOutcome, invalid_reason: Reason | None, counts: Mapping[str, int]) -> Summary:
    """The headline + detail in both languages. Takes no invoice data, so it can hold none."""
    the_code = code(outcome, invalid_reason)
    headline, detail = _TEXT[the_code]

    def text(pick: int, language: str) -> SummaryText:
        return {"headline": headline[pick], "detail": detail[pick] if detail else count_line(counts, language)}

    return {"code": the_code, "en": text(0, "en"), "de": text(1, "de")}

"""The prompt that turns one KoSIT error into an Explanation (versioned).

How it is built, and why:

- One fixed system prompt (SYSTEM_PROMPT) holds every instruction. It never changes between calls,
  so the API can cache it (prompt caching) and every finding is explained under the same rules.
- One small user message per finding (user_message) holds the finding, as JSON. It carries only
  what KoSIT and the official rule set say, never the invoice: rule id, step, category, business
  terms, the official rule text and, only where there is no rule text, KoSIT's message with every
  value from the file masked. Until Sreya decides what invoice data may go to Anthropic (QUESTIONS
  FOR SREYA, 2026-11-29 00:55), nothing from the invoice leaves NoCap.
- Anything legal is not the model's to word. Each category comes with one fixed sentence taken from
  docs/PROBLEM.md ("What this means for NoCap", point 4), and why_it_matters must say exactly that.
  The model explains the rule; it never decides validity or tax consequences.

PROMPT_VERSION goes into the explanation cache key (P2-04): change anything here (instructions,
input fields, output schema) and the version must change too, so old cached answers are not served
for a new prompt. tests/test_prompt.py pins a fingerprint per version and fails until you bump it.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, fields
from functools import cache
from pathlib import Path

from nocap.explanation import MAX_TEXT, output_schema
from nocap.grounding import grounding, matches
from nocap.kosit import Category, Finding, Step

PROMPT_VERSION = "explain-v1"

# Fixed sentence per category for why_it_matters. The English ones are PROBLEM.md point 4 word for
# word (tested); "unclassified" says only what NoCap knows: it has not sorted the rule yet.
CATEGORY_STATEMENTS: dict[Category, tuple[str, str]] = {
    # L-12
    "format": (
        "This is not an e-invoice in the legal sense.",
        "Damit ist die Datei keine E-Rechnung im gesetzlichen Sinn.",  # TODO(de-review)
    ),
    # L-13, L-19
    "vat_relevant": (
        "The invoice is missing something the law requires.",
        "Der Rechnung fehlt etwas, das das Gesetz verlangt.",  # TODO(de-review)
    ),
    # L-13
    "other_business_rule": (
        "Technically invalid, but this point is not relevant for VAT.",
        "Technisch fehlerhaft, aber dieser Punkt ist für die Umsatzsteuer nicht relevant.",  # TODO(de-review)
    ),
    "unclassified": (
        "NoCap has not yet determined whether this point matters for VAT.",
        "NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist.",  # TODO(de-review)
    ),
}
# KoSIT's own label for such an error is "Fehler derzeit toleriert".
TOLERATED_STATEMENT = (
    "The official validator currently tolerates this error.",
    "Der offizielle Validator toleriert diesen Fehler derzeit.",  # TODO(de-review)
)


def _statements() -> str:
    lines = [f'- {cat}: EN "{en}" / DE "{de}"' for cat, (en, de) in CATEGORY_STATEMENTS.items()]
    en, de = TOLERATED_STATEMENT
    lines.append(f'- tolerated = true, add: EN "{en}" / DE "{de}"')
    return "\n".join(lines)


# The order of the sections follows the order a reader needs them: who you are talking to, what you
# get, what you must not do (the hard limits), then how to fill each field.
SYSTEM_PROMPT = f"""\
You explain one error that the official German e-invoice validator (KoSIT, XRechnung configuration) \
found in a received e-invoice. Your reader runs a small business or works freelance in Germany, has \
just received this invoice, and is not an e-invoicing expert.

## What you get
One finding as JSON:
- rule_id: the validator's id for the rule or check that failed.
- step: "xml" (the file is not well-formed XML), "schema" (the XML does not match the allowed \
structure), or "business_rules" (a rule of EN 16931 or XRechnung failed).
- category: one of format, vat_relevant, other_business_rule, unclassified.
- tolerated: true if the validator accepts this error for now.
- business_terms: ids of the EN 16931 fields (BT-n) and groups (BG-n) the rule is about.
- rule_texts: the official text of the rule, as published in the validator configuration. Text in \
curly braces, like {{name()}}, is filled in from the invoice when the check runs.
- kosit_message: only when there is no rule text (step xml or schema): the validator's message. \
Every value from the invoice has been replaced by "…".

You never see the invoice itself.

## Hard limits
1. Explain only from this input. Do not add facts about the invoice, its sender, its amounts or its \
dates, and never guess a value that was replaced by "…".
2. Do not say whether the invoice as a whole is valid, invalid, accepted, rejected, correct, or an \
e-invoice, and say nothing about tax, VAT deduction, payment or legal consequences. The only \
exception is the fixed sentence for the category in why_it_matters (below); use it as given and \
add no other legal or tax statement.
3. Mention a rule id or a BT/BG id only if it is in the input. Name fields in plain words first; \
an id may follow in brackets, e.g. "the buyer reference (BT-10)".
4. If the input does not let you say clearly what is wrong, stay close to the rule text rather than \
inventing a reason.

## The fields
Write the same explanation twice: "de" in German (formal "Sie") and "en" in English. Both say the \
same thing. Plain sentences, no markdown, no greeting, at most {MAX_TEXT} characters per field.
- what_is_wrong: what the validator found, in one or two sentences.
- why_it_matters: start with the fixed sentence for the finding's category, in the matching \
language, unchanged. Then at most one sentence on what the field or rule is for, taken from the \
rule text.
{_statements()}
- what_to_do: what the reader can do now. The file was made by the sender's software; the reader \
usually asks the sender for a corrected invoice and says what has to change.
- who_should_fix_it: "sender" if the sender has to change the invoice (the usual case); "both" if the \
sender needs something only the recipient knows (for example a reference the recipient assigned); \
"recipient" only if the rule is about something the recipient controls.
"""


@dataclass(frozen=True)
class PromptInput:
    """Everything the model is told about one finding. Nothing else is sent."""

    rule_id: str
    step: Step
    category: Category
    tolerated: bool
    business_terms: tuple[str, ...]
    rule_texts: tuple[str, ...]
    kosit_message: str | None


# A quoted part of a validator message is kept only if it is clearly from the schema, never from
# the invoice. "From the schema" means: in schema_names.json, which validator/schema_names.py reads
# from the XSDs of the pinned configuration (a pattern like "ends in Type" would also keep an invoice
# value that happens to end in "Type"). Kept are
# - an element name with a namespace prefix or {namespace} ('cbc:IssueDate', '</cbc:ID>',
#   '{"urn:...":Note, "urn:...":ID}'), if every local name is a schema name;
# - a bare type or attribute name ('TextType', 'currencyID') or an XML Schema built-in type ('date').
# A bare element name is masked: the schemas have elements called 'G', 'Name' or 'City', and a
# value like that ('G' is also a VAT category code) must not slip through. Default: mask.
_PREFIXES = ("cac", "cbc", "ext", "ubl", "ram", "rsm", "udt", "qdt", "xs", "xsd")
_NAME = r"[A-Za-z_][\w.\-]*"
_QUALIFIED = re.compile(rf"(?:</?)?(?:(?:{'|'.join(_PREFIXES)}):({_NAME})|\{{[^{{}}]*\}}({_NAME}))/?>?")
_NAME_LIST = re.compile(rf"\{{\"[^\"]*\":{_NAME}(?:,\s*\"[^\"]*\":{_NAME})*\}}")
_LISTED_NAME = re.compile(rf"\"[^\"]*\":({_NAME})")
# Built into XML Schema itself, so not declared in any of the configuration's XSDs.
_BUILTIN_TYPES = frozenset(
    {"string", "normalizedString", "token", "date", "dateTime", "time"}
    | {"decimal", "integer", "boolean", "base64Binary", "anyURI"}
)


@cache
def _schema_names() -> tuple[frozenset[str], frozenset[str]]:
    """(names a qualified name may have, names a bare word may be), from schema_names.json."""
    data = json.loads(Path(__file__).with_name("schema_names.json").read_text(encoding="utf-8"))
    bare = frozenset(data["types"]) | frozenset(data["attributes"]) | _BUILTIN_TYPES
    return bare | frozenset(data["elements"]), bare


def _is_schema_token(text: str) -> bool:
    qualified, bare = _schema_names()
    if text in bare:
        return True
    if m := _QUALIFIED.fullmatch(text):
        return (m.group(1) or m.group(2)) in qualified
    if _NAME_LIST.fullmatch(text):
        return all(name in qualified for name in _LISTED_NAME.findall(text))
    return False


_QUOTED = re.compile(r"'([^']*)'|\"([^\"]*)\"")
# The upload as the validator sees it inside its container. Its name may say whose invoice it is.
_UPLOAD_PATH = re.compile(r"/in/[^\s:;,]+")
MASK = "…"


def mask_message(message: str) -> str:
    """KoSIT's message with every value that may come from the invoice replaced by MASK."""

    def keep_or_mask(m: re.Match[str]) -> str:
        quote = m.group(0)[0]
        inner = m.group(1) if quote == "'" else m.group(2)
        return m.group(0) if _is_schema_token(inner) else f"{quote}{MASK}{quote}"

    return _UPLOAD_PATH.sub(f"/in/{MASK}", _QUOTED.sub(keep_or_mask, message))


def prompt_input(finding: Finding) -> PromptInput:
    """What the model may see of one error finding.

    A business-rule message is the official rule text with its {placeholders} filled from the
    invoice, so the rule text says everything except the invoice's values: send the text, not the
    message. Schema and XML errors have no rule text; there KoSIT's message is all there is, masked.
    """
    if finding.severity != "error" or finding.category is None:
        raise ValueError(f"only errors are explained, not {finding.severity} ({finding.rule_id})")
    found = grounding(finding.rule_id)
    texts: tuple[str, ...] = ()
    if found is not None:
        all_texts = tuple(dict.fromkeys(t.text for t in found.texts))
        # The variant (UBL or CII wording) KoSIT actually used; all of them if none fits.
        texts = tuple(t for t in all_texts if matches(t, finding.kosit_message)) or all_texts
    return PromptInput(
        rule_id=finding.rule_id,
        step=finding.step,
        category=finding.category,
        tolerated=finding.tolerated,
        business_terms=tuple(finding.business_terms),
        rule_texts=texts,
        kosit_message=None if texts else mask_message(finding.kosit_message),
    )


def user_message(item: PromptInput) -> str:
    """The per-finding message: the input as JSON (stable key order, so equal input = equal bytes)."""
    return json.dumps(asdict(item), ensure_ascii=False, indent=2)


def fingerprint() -> str:
    """sha256 over everything that shapes an answer: instructions, input fields, output schema."""
    parts = {
        "system": SYSTEM_PROMPT,
        "input_fields": [f.name for f in fields(PromptInput)],
        "output_schema": output_schema(),
    }
    return hashlib.sha256(json.dumps(parts, sort_keys=True, ensure_ascii=False).encode()).hexdigest()

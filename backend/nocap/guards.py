"""Checks on the model's draft before it may be shown. A draft that fails any check is not used.

The prompt (nocap.prompt) tells the model its hard limits; this module checks them, because a
prompt is a request, not a guarantee. Each check matches one limit:

1. fixed_sentence: why_it_matters starts with the fixed sentence for the finding's category (and
   contains the "tolerated" sentence if KoSIT tolerates the error), word for word, per language.
   Those sentences are the only legal statements NoCap makes, taken from docs/PROBLEM.md.
2. unknown_id: every rule id and BT/BG id in the text was in the input. An id the model made up
   would send the reader to the wrong rule.
3. verdict: no sentence about the invoice as a whole (valid, invalid, accepted, rejected, compliant,
   not an e-invoice) and no tax consequence (input tax, deduction, legal effect). KoSIT decides
   validity, and PROBLEM.md holds the only tax facts. The fixed sentences are taken out first: they
   say "Technically invalid" on purpose.
4. language: "de" reads as German and "en" as English (more of that language's common short words
   than of the other's). A draft that answers twice in English has missed a language.

When in doubt, reject: the cost is one explanation shown as `unavailable` (the UI then shows KoSIT's
own message); the cost of letting a wrong verdict through is a user who trusts it. The checks are
plain word lists and patterns, so every rejection can be read and explained.

GUARDS_VERSION goes into the explanation cache key (nocap.cache), next to PROMPT_VERSION: a cached
answer was passed by the guards as they were then, so a stricter guard must not be handed an old
answer it never checked. Change any rule here (a pattern, a word list, the code in check) and the
version must change too; tests/test_guards.py pins a fingerprint per version and fails until you bump
it. Comments, docstrings and blank lines are not part of the fingerprint.
"""

from __future__ import annotations

import ast
import hashlib
import io
import json
import re
import tokenize
from pathlib import Path

from nocap.explanation import DraftText, ExplanationDraft
from nocap.prompt import CATEGORY_STATEMENTS, TOLERATED_STATEMENT, PromptInput

GUARDS_VERSION = "guards-v1"

# The id families in the pinned rule set (rule_texts.json: BR-*, UBL-*, CII-*, PEPPOL-*), the
# EN 16931 business terms and groups, and XML Schema error codes (cvc-*).
_ID = re.compile(
    r"\b(?:(?:BR|UBL|CII|PEPPOL)-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*|B[TG]-\d+)\b|\bcvc-[\w.-]*\w",
)

# Statements about the whole invoice or its tax effect. Lower case; matched on lower-cased text.
_VERDICT_EN = (
    r"\b(?:in)?valid (?:e-)?invoice",
    r"\b(?:e-)?invoice (?:is|was|remains|becomes|would be|will be) (?:not |therefore |still )?(?:in)?valid\b",
    r"\b(?:non-)?compliant\b",
    r"\b(?:accept|reject)(?:s|ed|ing)?\b",
    r"\bnot an e-invoice\b",
    r"\blegal(?:ly)?\b",
    r"\binput tax\b",
    r"\bdeduct",
)
_VERDICT_DE = (
    r"\b(?:un)?gültige[nrs]? (?:e-)?rechnung",
    r"\b(?:e-)?rechnung (?:ist|war|bleibt|wird|wäre) (?:damit |daher |also |trotzdem |nicht )*(?:un)?gültig",
    r"\bist (?:die|diese) (?:e-)?rechnung (?:damit |daher |also |trotzdem |nicht )*(?:un)?gültig",
    r"\brechts(?:gültig|wirksam|kräftig)",
    r"\bordnungs(?:gemäß|mäßig)",
    r"\b(?:akzeptiert|abgelehnt|zurückgewiesen)\b",
    r"\bkeine e-rechnung\b",
    r"\bvorsteuer",
    r"\babzug|\babzieh|\babzugsfähig",
)
_VERDICT = {"en": re.compile("|".join(_VERDICT_EN)), "de": re.compile("|".join(_VERDICT_DE))}

# Short words that are common in one language and (almost) never words in the other.
_WORDS = {
    "de": frozenset(
        ("der", "die", "das", "den", "dem", "des", "und", "ist", "sind", "nicht", "ein", "eine", "einen")
        + ("einem", "einer", "zu", "mit", "für", "von", "sie", "im", "auf", "bitte", "oder", "wenn", "muss")
        + ("fehlt", "diese", "dieser", "dieses", "wird", "werden", "auch", "kein", "keine")
    ),
    "en": frozenset(
        ("the", "and", "is", "are", "not", "a", "an", "to", "of", "for", "with", "you", "your", "this")
        + ("that", "please", "or", "if", "must", "missing", "these", "it", "be", "has", "have", "no")
    ),
}
_WORD = re.compile(r"[a-zäöüß]+")


def _fixed(language: str, item: PromptInput) -> tuple[str, list[str]]:
    """The sentence why_it_matters must start with, and the ones it must contain."""
    pick = 1 if language == "de" else 0
    first = CATEGORY_STATEMENTS[item.category][pick]
    return first, [first, TOLERATED_STATEMENT[pick]] if item.tolerated else [first]


def _texts(text: DraftText) -> list[str]:
    return [text.what_is_wrong, text.why_it_matters, text.what_to_do]


def check(draft: ExplanationDraft, item: PromptInput) -> tuple[str, ...]:
    """Why the draft may not be shown (codes like "verdict:de"), or () if it passes every check."""
    reasons: list[str] = []
    given = {item.rule_id, *item.business_terms}
    for source in (*item.rule_texts, item.kosit_message or ""):
        given.update(_ID.findall(source))

    for language, text in (("de", draft.de), ("en", draft.en)):
        first, required = _fixed(language, item)
        if not text.why_it_matters.startswith(first) or not all(s in text.why_it_matters for s in required):
            reasons.append(f"fixed_sentence:{language}")
        unknown = sorted({found for t in _texts(text) for found in _ID.findall(t)} - given)
        reasons.extend(f"unknown_id:{language}:{found}" for found in unknown)
        free = " ".join(_texts(text))
        for sentence in required:
            free = free.replace(sentence, " ")
        if _VERDICT[language].search(free.lower()):
            reasons.append(f"verdict:{language}")
        words = _WORD.findall(" ".join(_texts(text)).lower())
        own = sum(w in _WORDS[language] for w in words)
        other = sum(w in _WORDS["en" if language == "de" else "de"] for w in words)
        if own <= other:
            reasons.append(f"language:{language}")
    return tuple(reasons)


def fingerprint(source: str | None = None) -> str:
    """sha256 over this module's code: its tokens without comments, blank lines, docstrings and the
    GUARDS_VERSION line. Tokens by name, not the syntax tree or token numbers: both differ between
    Python versions (3.12 in CI, 3.13 on a laptop), and the pin must hold on both.

    The fixed sentences come from nocap.prompt and are covered by PROMPT_VERSION. `source` lets the
    tests fingerprint an edited copy of this file.
    """
    text = source if source is not None else Path(__file__).read_text(encoding="utf-8")
    skip = _skipped_lines(ast.parse(text))
    kept = [
        [tokenize.tok_name[token.type], "" if token.type == tokenize.INDENT else token.string]
        for token in tokenize.generate_tokens(io.StringIO(text).readline)
        if token.type not in (tokenize.COMMENT, tokenize.NL) and token.start[0] not in skip
    ]
    return hashlib.sha256(json.dumps(kept).encode()).hexdigest()


def _skipped_lines(tree: ast.Module) -> set[int]:
    """Line numbers of every docstring and of the GUARDS_VERSION assignment."""
    lines: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.FunctionDef | ast.ClassDef) and node.body:
            first = node.body[0]
            if (
                isinstance(first, ast.Expr)
                and isinstance(first.value, ast.Constant)
                and isinstance(first.value.value, str)
            ):
                lines.update(range(first.lineno, (first.end_lineno or first.lineno) + 1))
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "GUARDS_VERSION" for t in node.targets
        ):
            lines.update(range(node.lineno, (node.end_lineno or node.lineno) + 1))
    return lines

"""Official rule texts: the only words the AI layer may explain a KoSIT finding from.

rule_texts.json is generated from the pinned validator configuration by validator/rule_texts.py and
never edited by hand. A text may contain a placeholder like {name()}: KoSIT fills it at run time
with something from the invoice, so a report message is the template with that gap filled.

Schema errors (cvc-*) and the XML parser's message have no entry: they come from the XML schema and
the parser, not from a rule, and KoSIT's message is all the official text there is.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Literal

Layer = Literal["en16931", "xrechnung"]
_PLACEHOLDER = re.compile(r"\{[^{}]*\}")


@dataclass(frozen=True)
class RuleText:
    text: str
    flag: str
    files: tuple[str, ...]


@dataclass(frozen=True)
class Grounding:
    rule_id: str
    layer: Layer
    texts: tuple[RuleText, ...]
    business_terms: tuple[str, ...]


@cache
def _rules() -> dict[str, Grounding]:
    data = json.loads(Path(__file__).with_name("rule_texts.json").read_text(encoding="utf-8"))
    return {
        rule_id: Grounding(
            rule_id=rule_id,
            layer=entry["layer"],
            texts=tuple(RuleText(t["text"], t["flag"], tuple(t["files"])) for t in entry["texts"]),
            business_terms=tuple(entry["business_terms"]),
        )
        for rule_id, entry in data["rules"].items()
    }


def grounding(rule_id: str) -> Grounding | None:
    """The official texts for a rule id, or None if the configuration has no such rule."""
    return _rules().get(rule_id)


def matches(template: str, message: str) -> bool:
    """True if KoSIT's message is this rule text with its placeholders filled.

    Whitespace is ignored entirely: KoSIT's report breaks lines differently, and an empty value
    leaves a double space where the placeholder was.
    """
    pieces = ["".join(p.split()) for p in _PLACEHOLDER.split(template)]
    pattern = ".*?".join(re.escape(p) for p in pieces)
    return re.fullmatch(pattern, "".join(message.split()), re.DOTALL) is not None

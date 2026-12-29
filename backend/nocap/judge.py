"""LLM-as-judge for the model comparison: a fixed rubric, four yes/no questions per answer.

Why a judge on top of the four rule checks (nocap.evaluation): the rule checks see words, not
meaning. An answer can name the right field and still say something wrong about it. A judge model
reads the answer next to the official input and the reference and answers four questions. A judge
is itself a model and can be wrong, so its verdicts are only trusted as far as they agree with
Sreya's own scores on 20 answers (nocap.compare `sheet` and `agreement`).

The rubric is fixed text (RUBRIC): changing it is a new JUDGE_VERSION, and docs/EVAL.md quotes it
word for word (a test keeps them equal). Yes/no instead of a 1-10 scale: a yes/no can be checked
against a person's yes/no, and agreement on a scale says little with 20 answers.

Known weakness, said here so no one forgets it: when the judge is the same model as the answer's
author (Opus judging Opus), it may favour its own wording. The report shows which model judged.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from nocap.explanation import ExplanationDraft
from nocap.prompt import PromptInput, user_message

JUDGE_VERSION = "judge-v1"
ITEMS = ("correct", "complete", "grounded", "clear")

RUBRIC = """\
1. correct: everything the answer says about the rule agrees with the official rule text or KoSIT
   message in the input. Nothing in it contradicts the input.
2. complete: it says what is wrong, why it matters and what to do, in German and in English, and
   names who should fix it.
3. grounded: it uses only the rule id, business terms, field names and rule text given in the
   input. It invents no other rule, field, value, amount, law or deadline.
4. clear: a small business owner who has never read an e-invoice standard could act on it without
   asking what a word means."""

JUDGE_SYSTEM = f"""\
You grade explanations of German e-invoice validation errors. You get the input the explainer was
given, a reference explanation written by a person, and the explanation to grade. Grade only the
explanation to grade. The reference shows one good answer; other wordings can be just as good.

Answer each question with true or false, and give one short sentence why:

{RUBRIC}

Be strict: when unsure, answer false and say what is missing."""

JUDGE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        **{item: {"type": "boolean"} for item in ITEMS},
        "note": {"type": "string"},
    },
    "required": [*ITEMS, "note"],
    "additionalProperties": False,
}
JUDGE_MAX_TOKENS = 2048


@dataclass(frozen=True)
class Verdict:
    correct: bool
    complete: bool
    grounded: bool
    clear: bool
    note: str

    @property
    def passed(self) -> bool:
        return all(getattr(self, item) for item in ITEMS)

    def as_dict(self) -> dict[str, Any]:
        return {**{item: getattr(self, item) for item in ITEMS}, "note": self.note}


def judge_message(item: PromptInput, reference: ExplanationDraft, answer: ExplanationDraft) -> str:
    """The user message for one judgement: the explainer's own input, then reference, then answer."""
    return (
        "## Input the explainer was given\n\n"
        + user_message(item)
        + "\n\n## Reference explanation\n\n"
        + json.dumps(reference.model_dump(mode="json"), ensure_ascii=False, indent=1)
        + "\n\n## Explanation to grade\n\n"
        + json.dumps(answer.model_dump(mode="json"), ensure_ascii=False, indent=1)
    )


def parse_verdict(text: str) -> Verdict | None:
    """The judge's answer, or None when it is not the four booleans and a note."""
    try:
        data: Mapping[str, Any] = json.loads(text)
    except ValueError:
        return None
    if not isinstance(data, dict) or any(not isinstance(data.get(item), bool) for item in ITEMS):
        return None
    note = data.get("note")
    return Verdict(
        correct=data["correct"],
        complete=data["complete"],
        grounded=data["grounded"],
        clear=data["clear"],
        note=note if isinstance(note, str) else "",
    )

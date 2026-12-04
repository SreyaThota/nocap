"""Written explanations: a hand-checked reference instead of a model answer (Proposal 8, task P2-81).

With the API off (or when the model gives `unavailable`), an error is shown with KoSIT's own
message. For the rule inputs the eval has a reference for (data/eval/references.json), a person
has written the same three paragraphs the model would, from the same input. Once Sreya has checked
one (ticked its box in docs/EVAL_REVIEW.md), the user may see it instead of KoSIT's message, with
`source: reference` so the UI can say it is a written explanation, not AI.

A reference is used only if all of this holds, otherwise the result is `unavailable`, as before:

1. Its case id is in `checked` in references.json. `python -m nocap.review_sheet` writes that list
   from the ticked boxes; nothing else does. Empty today, so no unchecked text reaches anyone.
2. It is a business rule (step `business_rules`). Schema and XML errors (cvc-*, generic-error) are
   explained from KoSIT's masked message, which names the elements of one particular file, so a
   reference written for one file can be wrong for another with the same code.
3. The finding's whole model input (nocap.prompt.prompt_input: rule id, step, category, tolerated,
   business terms, official rule text, masked message) is equal to the reference's input. The rule
   text comes from the pinned configuration, so a configuration bump that changes it means no match.
4. It passes guards.check against that input, on every use, exactly like a model answer. A stricter
   guard can never be passed by an old reference.

Nothing here changes the assessment: KoSIT decides validity, this only picks a text to show.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Protocol

from nocap.evaluation import REFERENCES, Case, load_references
from nocap.explanation import Explanation, ExplanationDraft
from nocap.guards import check
from nocap.kosit import Finding
from nocap.prompt import PromptInput, prompt_input

logger = logging.getLogger("nocap.written")

# The only step whose input is the same for every file that breaks the rule (point 2 above).
STEP = "business_rules"


class _Model(Protocol):
    """nocap.result.Explainer (result.py imports this module, so it is not imported here)."""

    def explain(self, finding: Finding) -> Explanation: ...


def load_checked(path: Path = REFERENCES) -> frozenset[str]:
    """The case ids Sreya has ticked (written by nocap.review_sheet)."""
    checked: list[str] = json.loads(path.read_text(encoding="utf-8"))["checked"]
    return frozenset(checked)


def usable(cases: Iterable[Case], checked: Iterable[str]) -> dict[PromptInput, ExplanationDraft]:
    """Model input → reference, for the checked business-rule cases."""
    ticked = set(checked)
    return {c.input: c.reference for c in cases if c.id in ticked and c.input.step == STEP}


class ReferenceExplainer:
    """Explains a finding with its checked reference, or gives `unavailable`. Never calls a model."""

    def __init__(self, references: Mapping[PromptInput, ExplanationDraft]) -> None:
        self.references = dict(references)

    @classmethod
    def from_file(cls, path: Path = REFERENCES) -> ReferenceExplainer:
        return cls(usable(load_references(path), load_checked(path)))

    def explain(self, finding: Finding) -> Explanation:
        if finding.severity != "error" or finding.category is None:
            return Explanation.unavailable()
        item = prompt_input(finding)
        reference = self.references.get(item)
        if reference is None:
            return Explanation.unavailable()
        rejected = check(reference, item)
        if rejected:
            # A checked reference that fails today's guards: the guards changed after the tick.
            line = {"event": "reference_rejected", "rule_id": finding.rule_id, "reasons": list(rejected)}
            logger.warning(json.dumps(line, sort_keys=True))
            return Explanation.unavailable()
        return reference.ready(source="reference")


class ModelThenReference:
    """API on: the model first; its reference only when the model gives `unavailable` (or fails).

    Model first so the eval keeps measuring what users actually get from the model.
    """

    def __init__(self, model: _Model, written: ReferenceExplainer) -> None:
        self.model = model
        self.written = written

    def explain(self, finding: Finding) -> Explanation:
        try:
            explanation = self.model.explain(finding)
        except Exception as exc:  # noqa: BLE001 - same as nocap.result: a failed model costs only its answer
            line = {"event": "explainer_failed", "rule_id": finding.rule_id, "error": type(exc).__name__}
            logger.warning(json.dumps(line, sort_keys=True))
            explanation = Explanation.unavailable()
        if explanation.status == "unavailable":
            return self.written.explain(finding)
        return explanation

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

Schema and XML errors get a template instead (task P2-89, data/eval/templates.json): one
hand-written text per code with {placeholders} for the names KoSIT's masked message prints, e.g.
"Das Element {element} ...". A template is used only if all of this holds, otherwise `unavailable`:

1. Its id (`template:<code>`) is in `checked`, ticked in docs/EVAL_REVIEW.md like a reference.
2. The finding has the template's rule id and step (`schema` or `xml`, never `business_rules`).
3. The whole masked message matches the template's pattern (fullmatch: the validator prints these
   codes in one fixed form). generic-error is matched only as SXXP0003, an XML parser error; other
   failures share that code, and one fixed text would be wrong for them.
4. Every fill-in is a name from the pinned XML schemas (schema_names.json; for {type} also an XML
   Schema built-in type such as `date`; {attribute} only an attribute name, task P2-93). A masked
   `…` or any other word gives `unavailable`. So the only words copied from a message are names the
   schema defines, never an invoice value.
5. The filled text passes guards.check against the finding's input, on every use.

Nothing here changes the assessment: KoSIT decides validity, this only picks a text to show.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Protocol

from nocap.evaluation import EVAL_DIR, LANGUAGES, REFERENCES, Case, load_references
from nocap.explanation import Explanation, ExplanationDraft
from nocap.guards import check
from nocap.kosit import Finding
from nocap.prompt import BUILTIN_TYPES, PromptInput, prompt_input

logger = logging.getLogger("nocap.written")

# The only step whose input is the same for every file that breaks the rule (point 2 above).
STEP = "business_rules"
TEMPLATES = EVAL_DIR / "templates.json"
# The steps a template may explain (template point 2).
TEMPLATE_STEPS = frozenset({"schema", "xml"})
FIELDS = ("what_is_wrong", "why_it_matters", "what_to_do")
_PLACEHOLDER = re.compile(r"\{(\w+)\}")
# How the validator prints an element: `cbc:IssueDate`, or `{"urn:...":IssueDate, "urn:...":ID}`.
_NAME = r"[A-Za-z_][\w.\-]*"
_PREFIXED = re.compile(rf"[a-z]+:({_NAME})")
_LISTED = re.compile(rf'\{{"[^"]*":{_NAME}(?:, "[^"]*":{_NAME})*\}}')
_LISTED_NAME = re.compile(rf'"[^"]*":({_NAME})')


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


@cache
def _schema_names() -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    """(element, type, attribute names) of the pinned XML schemas; the types with XML Schema's built-ins."""
    data = json.loads(Path(__file__).with_name("schema_names.json").read_text(encoding="utf-8"))
    return frozenset(data["elements"]), frozenset(data["types"]) | BUILTIN_TYPES, frozenset(data["attributes"])


def fill_in(placeholder: str, printed: str) -> str | None:
    """What goes into {placeholder} for the text the validator printed there, or None if nothing may.

    {type}: the type name as printed. {attribute}: the attribute name as printed (`currencyID`).
    Any other placeholder is an element: `cbc:IssueDate` as printed, a `{"urn":Name, ...}` list as
    its local names ("ProfileExecutionID, ID"). Every name must be in the schemas (template point 4),
    so a masked `…` never fills a placeholder.
    """
    elements, types, attributes = _schema_names()
    if placeholder == "type":
        return printed if printed in types else None
    if placeholder == "attribute":
        return printed if printed in attributes else None
    if (m := _PREFIXED.fullmatch(printed)) and m.group(1) in elements:
        return printed
    if _LISTED.fullmatch(printed):
        names = _LISTED_NAME.findall(printed)
        return ", ".join(names) if all(n in elements for n in names) else None
    return None


@dataclass(frozen=True)
class Template:
    id: str  # template:<rule id>, the id of its box in docs/EVAL_REVIEW.md
    rule_id: str
    step: str
    pattern: re.Pattern[str]
    text: ExplanationDraft  # with {placeholders}
    example_source: str  # the data/broken file the example message came from
    example_message: str  # a real masked KoSIT message the pattern matches

    def placeholders(self) -> set[str]:
        texts = (getattr(getattr(self.text, lang), field) for lang in LANGUAGES for field in FIELDS)
        return {name for text in texts for name in _PLACEHOLDER.findall(text)}

    def filled(self, masked_message: str) -> ExplanationDraft | None:
        """The text for this masked message, or None if the message doesn't fit (points 3 and 4)."""
        m = self.pattern.fullmatch(masked_message)
        if m is None:
            return None
        values = {}
        for name, printed in m.groupdict().items():
            value = fill_in(name, printed)
            if value is None:
                return None
            values[name] = value

        def fill(text: str) -> str:
            return _PLACEHOLDER.sub(lambda p: values[p.group(1)], text)

        texts = {lang: {f: fill(getattr(getattr(self.text, lang), f)) for f in FIELDS} for lang in LANGUAGES}
        return ExplanationDraft.model_validate({"who_should_fix_it": self.text.who_should_fix_it, **texts})


def load_templates(path: Path = TEMPLATES) -> list[Template]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [
        Template(
            id=t["id"],
            rule_id=t["rule_id"],
            step=t["step"],
            pattern=re.compile(t["pattern"]),
            text=ExplanationDraft.model_validate(t["reference"]),
            example_source=t["example"]["source"],
            example_message=t["example"]["kosit_message"],
        )
        for t in data["templates"]
    ]


class TemplateExplainer:
    """Explains a schema or XML error with its checked template, or gives `unavailable`."""

    def __init__(self, templates: Iterable[Template], checked: Iterable[str]) -> None:
        ticked = set(checked)
        self.templates = {t.rule_id: t for t in templates if t.id in ticked and t.step in TEMPLATE_STEPS}

    @classmethod
    def from_file(cls, path: Path = TEMPLATES, references: Path = REFERENCES) -> TemplateExplainer:
        return cls(load_templates(path), load_checked(references))

    def explain(self, finding: Finding) -> Explanation:
        if finding.severity != "error" or finding.category is None:
            return Explanation.unavailable()
        template = self.templates.get(finding.rule_id)
        if template is None or finding.step != template.step:
            return Explanation.unavailable()
        item = prompt_input(finding)
        draft = template.filled(item.kosit_message or "")
        if draft is None:
            return Explanation.unavailable()
        rejected = check(draft, item)
        if rejected:
            line = {"event": "template_rejected", "rule_id": finding.rule_id, "reasons": list(rejected)}
            logger.warning(json.dumps(line, sort_keys=True))
            return Explanation.unavailable()
        return draft.ready(source="reference")


class Written:
    """Every written text: a reference for a business rule, else a template for a schema/XML error.

    The two never cover the same finding (business_rules vs schema/xml). Both give `source:
    reference`: hand-written and hand-checked, not AI (Proposal 8).
    """

    def __init__(self, references: ReferenceExplainer, templates: TemplateExplainer) -> None:
        self.references = references
        self.templates = templates

    @classmethod
    def from_file(cls, references: Path = REFERENCES, templates: Path = TEMPLATES) -> Written:
        return cls(ReferenceExplainer.from_file(references), TemplateExplainer.from_file(templates, references))

    def explain(self, finding: Finding) -> Explanation:
        explanation = self.references.explain(finding)
        return explanation if explanation.status == "ready" else self.templates.explain(finding)


class ModelThenReference:
    """API on: the model first; its written text only when the model gives `unavailable` (or fails).

    Model first so the eval keeps measuring what users actually get from the model.
    """

    def __init__(self, model: _Model, written: _Model) -> None:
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

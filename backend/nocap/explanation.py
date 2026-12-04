"""Plain-language explanation of one KoSIT error: the contract schema `Explanation`, in Pydantic.

Two shapes live here, on purpose:

- `Explanation` is what the API sends (contracts/openapi.yaml, schema Explanation). It mirrors the
  contract exactly, including its one rule: `ready` comes with source + who_should_fix_it + de + en,
  and `pending` / `unavailable` come with none of them. tests/test_explanation.py checks both agree.
  `source` says who wrote a ready text: `model` (Claude, after our checks) or `reference` (a
  hand-checked written explanation, nocap.written), so the UI can say which one it shows.
- `ExplanationDraft` is what the model must hand back: who_should_fix_it + de + en, no `status`.
  The model never sets the status; our code does, after checking the draft. A draft is stricter
  than the contract (no blank text, short enough for a phone screen), because it is untrusted input.

The explanation never changes the assessment: nothing here can see or touch validity.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Status = Literal["pending", "ready", "unavailable"]
Source = Literal["model", "reference"]
WhoShouldFixIt = Literal["sender", "recipient", "both"]

# Longest text per field. A finding is read on a phone, under KoSIT's own message; three short
# paragraphs per language is plenty. The model is told this limit; a longer draft is rejected.
MAX_TEXT = 400

_DraftText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_TEXT)]


class ExplanationText(BaseModel):
    """One language of an explanation (contract schema ExplanationText)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    what_is_wrong: str = Field(min_length=1)
    why_it_matters: str = Field(min_length=1)
    what_to_do: str = Field(min_length=1)


class Explanation(BaseModel):
    """The `explanation` of one error finding (contract schema Explanation)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    status: Status
    source: Source | None
    who_should_fix_it: WhoShouldFixIt | None
    de: ExplanationText | None
    en: ExplanationText | None

    @model_validator(mode="after")
    def _texts_only_when_ready(self) -> Explanation:
        parts = (self.source, self.who_should_fix_it, self.de, self.en)
        if self.status == "ready" and any(p is None for p in parts):
            raise ValueError("a ready explanation needs source, who_should_fix_it, de and en")
        if self.status != "ready" and any(p is not None for p in parts):
            raise ValueError(f"a {self.status} explanation has no source, who_should_fix_it, de or en")
        return self

    @classmethod
    def pending(cls) -> Explanation:
        return cls(status="pending", source=None, who_should_fix_it=None, de=None, en=None)

    @classmethod
    def unavailable(cls) -> Explanation:
        """AI off, failed or rejected: the UI shows KoSIT's own message instead."""
        return cls(status="unavailable", source=None, who_should_fix_it=None, de=None, en=None)


class DraftText(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    what_is_wrong: _DraftText
    why_it_matters: _DraftText
    what_to_do: _DraftText


class ExplanationDraft(BaseModel):
    """The model's answer, before our checks. Becomes an Explanation only through ready()."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    who_should_fix_it: WhoShouldFixIt
    de: DraftText
    en: DraftText

    def ready(self, source: Source = "model") -> Explanation:
        # A written reference (nocap.written) has the same shape and becomes ready with source="reference".
        return Explanation(
            status="ready",
            source=source,
            who_should_fix_it=self.who_should_fix_it,
            de=ExplanationText(**self.de.model_dump()),
            en=ExplanationText(**self.en.model_dump()),
        )


# JSON Schema keywords the API's strict structured output does not accept. Lengths are checked by
# Pydantic on our side instead (ExplanationDraft.model_validate), so nothing is lost by dropping them.
_UNSUPPORTED = {"minLength", "maxLength", "pattern", "minimum", "maximum", "multipleOf"}


def output_schema() -> dict[str, Any]:
    """ExplanationDraft as a strict JSON schema: every object closed, every property required."""

    def clean(node: Any) -> Any:
        if isinstance(node, dict):
            return {k: clean(v) for k, v in node.items() if k not in _UNSUPPORTED}
        if isinstance(node, list):
            return [clean(v) for v in node]
        return node

    schema: dict[str, Any] = clean(ExplanationDraft.model_json_schema())
    return schema

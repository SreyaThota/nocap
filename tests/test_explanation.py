"""The explanation schema (backend/nocap/explanation.py) against the contract it implements.

1. Same as the contract: every explanation in contracts/examples loads into the Pydantic model and
   dumps back unchanged, and for a table of good and bad explanations the Pydantic model and the
   OpenAPI schema give the same verdict. If one of them changes alone, this fails.
2. The model's draft is stricter than the contract (blank, too long, a status of its own: rejected),
   and a good draft becomes a `ready` explanation the contract accepts.
3. The draft schema we will send to the API is strict: every object closed, every field required,
   no keyword the API's structured output does not support.
"""

import json
import sys
import unittest
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

from test_openapi import EXAMPLES, load_spec, validator_for  # noqa: E402

from nocap.explanation import MAX_TEXT, Explanation, ExplanationDraft, output_schema  # noqa: E402

TEXT = {"what_is_wrong": "a", "why_it_matters": "b", "what_to_do": "c"}
READY = {"status": "ready", "source": "model", "who_should_fix_it": "sender", "de": TEXT, "en": TEXT}
EMPTY = {"source": None, "who_should_fix_it": None, "de": None, "en": None}

# (case, explanation, contract accepts it)
CASES: list[tuple[str, dict[str, Any], bool]] = [
    ("ready", READY, True),
    ("ready, recipient", {**READY, "who_should_fix_it": "recipient"}, True),
    ("ready, both", {**READY, "who_should_fix_it": "both"}, True),
    ("ready, written reference", {**READY, "source": "reference"}, True),
    ("pending", {"status": "pending", **EMPTY}, True),
    ("unavailable", {"status": "unavailable", **EMPTY}, True),
    ("ready without de", {**READY, "de": None}, False),
    ("ready without en", {**READY, "en": None}, False),
    ("ready without who", {**READY, "who_should_fix_it": None}, False),
    ("ready without source", {**READY, "source": None}, False),
    ("ready, source missing", {k: v for k, v in READY.items() if k != "source"}, False),
    ("unknown source", {**READY, "source": "human"}, False),
    ("unavailable with source", {"status": "unavailable", **EMPTY, "source": "reference"}, False),
    ("pending with text", {"status": "pending", **EMPTY, "en": TEXT}, False),
    ("unavailable with who", {"status": "unavailable", **EMPTY, "who_should_fix_it": "sender"}, False),
    ("unknown status", {"status": "done", **EMPTY}, False),
    ("unknown who", {**READY, "who_should_fix_it": "accountant"}, False),
    ("extra field", {**READY, "confidence": 0.9}, False),
    ("extra text field", {**READY, "de": {**TEXT, "source": "x"}}, False),
    ("empty text", {**READY, "en": {**TEXT, "what_to_do": ""}}, False),
    ("missing text field", {**READY, "en": {"what_is_wrong": "a", "why_it_matters": "b"}}, False),
    ("missing status", {"source": "model", "who_should_fix_it": "sender", "de": TEXT, "en": TEXT}, False),
]


def explanations(node: Any) -> Iterator[dict[str, Any]]:
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "explanation" and value is not None:
                yield value
            else:
                yield from explanations(value)
    elif isinstance(node, list):
        for value in node:
            yield from explanations(value)


def pydantic_accepts(data: dict[str, Any]) -> bool:
    try:
        Explanation.model_validate(data)
    except ValidationError:
        return False
    return True


class SameAsContractTest(unittest.TestCase):
    contract: Draft202012Validator

    @classmethod
    def setUpClass(cls) -> None:
        cls.contract = validator_for(load_spec(), "/components/schemas/Explanation")

    def test_every_example_explanation_round_trips(self) -> None:
        seen = set()
        for path in sorted(EXAMPLES.glob("*.json")):
            for data in explanations(json.loads(path.read_text(encoding="utf-8"))):
                with self.subTest(path.name):
                    self.assertEqual(Explanation.model_validate(data).model_dump(mode="json"), data)
                    seen.add(data["status"])
        # No result example is mid-explanation yet; `pending` is covered by the case table below.
        self.assertEqual(seen, {"ready", "unavailable"})

    def test_pydantic_and_contract_agree(self) -> None:
        for name, data, accepted in CASES:
            with self.subTest(name):
                self.assertEqual(self.contract.is_valid(data), accepted, "case table is wrong about the contract")
                self.assertEqual(pydantic_accepts(data), accepted)

    def test_constructors_follow_the_contract(self) -> None:
        for explanation in (Explanation.pending(), Explanation.unavailable()):
            with self.subTest(explanation.status):
                self.contract.validate(explanation.model_dump(mode="json"))


class DraftTest(unittest.TestCase):
    def test_good_draft_becomes_a_ready_explanation(self) -> None:
        draft = ExplanationDraft.model_validate(
            {"who_should_fix_it": "sender", "de": {**TEXT, "what_is_wrong": "  a  "}, "en": TEXT}
        )
        ready = draft.ready().model_dump(mode="json")
        validator_for(load_spec(), "/components/schemas/Explanation").validate(ready)
        self.assertEqual(ready, READY)  # surrounding blanks are stripped; source defaults to model

    def test_a_written_reference_says_so(self) -> None:
        draft = ExplanationDraft.model_validate({"who_should_fix_it": "sender", "de": TEXT, "en": TEXT})
        ready = draft.ready(source="reference").model_dump(mode="json")
        validator_for(load_spec(), "/components/schemas/Explanation").validate(ready)
        self.assertEqual(ready, {**READY, "source": "reference"})

    def test_bad_drafts_are_rejected(self) -> None:
        good = {"who_should_fix_it": "sender", "de": TEXT, "en": TEXT}
        bad = {
            "blank text": {**good, "de": {**TEXT, "what_to_do": "   "}},
            "too long": {**good, "en": {**TEXT, "why_it_matters": "x" * (MAX_TEXT + 1)}},
            "one language": {"who_should_fix_it": "sender", "de": TEXT},
            "no who": {"de": TEXT, "en": TEXT},
            "who is null": {**good, "who_should_fix_it": None},
            "model sets the status": {**good, "status": "ready"},
            "extra text field": {**good, "en": {**TEXT, "rule_id": "BR-01"}},
        }
        for name, data in bad.items():
            with self.subTest(name), self.assertRaises(ValidationError):
                ExplanationDraft.model_validate(data)
        ExplanationDraft.model_validate({**good, "en": {**TEXT, "what_to_do": "x" * MAX_TEXT}})


class OutputSchemaTest(unittest.TestCase):
    UNSUPPORTED = {"minLength", "maxLength", "pattern", "minimum", "maximum", "multipleOf"}

    def objects(self, node: Any) -> Iterator[dict[str, Any]]:
        if isinstance(node, dict):
            if node.get("type") == "object":
                yield node
            for value in node.values():
                yield from self.objects(value)
        elif isinstance(node, list):
            for value in node:
                yield from self.objects(value)

    def test_every_object_is_closed_and_fully_required(self) -> None:
        objects = list(self.objects(output_schema()))
        self.assertEqual(len(objects), 2)  # the draft and its text
        for obj in objects:
            with self.subTest(obj.get("title")):
                self.assertIs(obj["additionalProperties"], False)
                self.assertEqual(sorted(obj["required"]), sorted(obj["properties"]))

    def test_no_unsupported_keywords(self) -> None:
        text = json.dumps(output_schema())
        for keyword in self.UNSUPPORTED:
            self.assertNotIn(f'"{keyword}"', text)

    def test_schema_matches_the_model(self) -> None:
        from jsonschema import Draft202012Validator

        schema = Draft202012Validator(output_schema())
        good = {"who_should_fix_it": "both", "de": TEXT, "en": TEXT}
        self.assertTrue(schema.is_valid(good))
        self.assertFalse(schema.is_valid({**good, "status": "ready"}))
        self.assertFalse(schema.is_valid({**good, "who_should_fix_it": "accountant"}))
        self.assertFalse(schema.is_valid({"who_should_fix_it": "both", "de": TEXT}))


if __name__ == "__main__":
    unittest.main()

"""Written explanations (backend/nocap/written.py, Proposal 8). Offline, no API, no Docker.

1. Gate: a reference reaches a user only if its case id is ticked (`checked`), it is a business rule,
   the finding's whole model input equals the reference's, and it passes the guards today.
   Anything else → `unavailable`, as without this module.
2. Today nothing is ticked, so merging changes nothing a user sees: every error stays `unavailable`.
3. Order: API off → reference; API on → model first, the reference only when the model gives
   `unavailable` or fails.
4. The contract mock with `source: reference` copies the reference text word for word.
"""

import io
import json
import sys
import unittest
from contextlib import nullcontext, redirect_stderr
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

from test_example_sources import REPORTS  # noqa: E402
from test_example_sources import SOURCES as KOSIT_SOURCES  # noqa: E402
from test_openapi import EXAMPLES, load_spec, validator_for  # noqa: E402

from nocap.evaluation import load_references  # noqa: E402
from nocap.explanation import Explanation  # noqa: E402
from nocap.guards import check  # noqa: E402
from nocap.kosit import Finding, parse_report  # noqa: E402
from nocap.prompt import prompt_input  # noqa: E402
from nocap.result import ApiOff, explainer_from_env  # noqa: E402
from nocap.written import STEP, ModelThenReference, ReferenceExplainer, load_checked, usable  # noqa: E402

CASES = load_references()
BY_INPUT = {c.input: c for c in CASES}
_, REPORT = KOSIT_SOURCES["result-invalid-vat-relevant.json"]
FINDINGS = parse_report((REPORTS / REPORT).read_bytes()).findings
ERRORS = [f for f in FINDINGS if f.severity == "error"]
# BR-S-02 from the vat-relevant mock: a business rule with a reference.
FINDING = next(f for f in ERRORS if f.rule_id == "BR-S-02")
CASE = BY_INPUT[prompt_input(FINDING)]
ALL_IDS = [c.id for c in CASES]


def everything_ticked() -> ReferenceExplainer:
    return ReferenceExplainer(usable(CASES, ALL_IDS))


class Fixed:
    """A fake model that always answers the same (or raises it)."""

    def __init__(self, answer: Explanation | Exception) -> None:
        self.answer = answer
        self.calls = 0

    def explain(self, finding: Finding) -> Explanation:
        self.calls += 1
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


MODEL_ANSWER = CASE.reference.ready(source="model")


class GateTest(unittest.TestCase):
    def test_a_ticked_match_is_shown_as_a_written_explanation(self) -> None:
        got = everything_ticked().explain(FINDING)
        self.assertEqual(got, CASE.reference.ready(source="reference"))
        validator_for(load_spec(), "/components/schemas/Explanation").validate(got.model_dump(mode="json"))

    def test_unticked_is_unavailable(self) -> None:
        others = [i for i in ALL_IDS if i != CASE.id]
        self.assertEqual(ReferenceExplainer(usable(CASES, others)).explain(FINDING), Explanation.unavailable())

    def test_only_the_28_business_rule_cases_can_ever_be_used(self) -> None:
        used = usable(CASES, ALL_IDS)
        self.assertEqual(len(used), 28)
        self.assertEqual({i.step for i in used}, {STEP})
        left_out = sorted(c.id for c in CASES if c.input not in used)
        self.assertEqual(
            left_out, ["cvc-complex-type.2.2", "cvc-complex-type.2.4.a", "cvc-datatype-valid.1.2.1", "generic-error"]
        )

    def test_a_changed_rule_text_means_no_match(self) -> None:
        # What a configuration bump that rewords the rule looks like: the reference's input no longer
        # equals the finding's, so the old text is not shown.
        old = replace(CASE.input, rule_texts=("The rule as it was worded before.",))
        explainer = ReferenceExplainer({old: CASE.reference})
        self.assertEqual(explainer.explain(FINDING), Explanation.unavailable())

    def test_every_field_of_the_input_must_match(self) -> None:
        item = CASE.input
        changed = {
            "tolerated": replace(item, tolerated=not item.tolerated),
            "category": replace(item, category="other_business_rule"),
            "business_terms": replace(item, business_terms=(*item.business_terms, "BT-1")),
            "kosit_message": replace(item, kosit_message="something else"),
        }
        for field, key in changed.items():
            with self.subTest(field=field):
                self.assertNotEqual(key, item)
                explainer = ReferenceExplainer({key: CASE.reference})
                self.assertEqual(explainer.explain(FINDING), Explanation.unavailable())

    def test_a_reference_the_guards_reject_today_is_not_shown(self) -> None:
        bad_de = CASE.reference.de.model_copy(update={"why_it_matters": "Das ist wichtig."})
        bad = CASE.reference.model_copy(update={"de": bad_de})
        with self.assertLogs("nocap.written", "WARNING") as logs:
            got = ReferenceExplainer({CASE.input: bad}).explain(FINDING)
        self.assertEqual(got, Explanation.unavailable())
        line = json.loads(logs.records[0].getMessage())
        self.assertEqual(line["event"], "reference_rejected")
        self.assertIn("fixed_sentence:de", line["reasons"])

    def test_warnings_get_no_explanation(self) -> None:
        warning = replace(FINDING, severity="warning")
        self.assertEqual(everything_ticked().explain(warning), Explanation.unavailable())

    def test_every_reference_passes_the_guards_against_its_own_input(self) -> None:
        for item, reference in usable(CASES, ALL_IDS).items():
            with self.subTest(rule=item.rule_id):
                self.assertEqual(check(reference, item), ())


class NothingTickedTodayTest(unittest.TestCase):
    """Merging P2-81 changes nothing a user sees: `checked` is empty until Sreya ticks a box."""

    def test_checked_is_empty_and_lists_only_known_cases(self) -> None:
        self.assertEqual(load_checked(), frozenset())
        self.assertLessEqual(load_checked(), set(ALL_IDS))

    def test_api_off_still_gives_unavailable_for_every_error(self) -> None:
        with redirect_stderr(io.StringIO()):
            off = explainer_from_env({})
        self.assertIsInstance(off, ApiOff)
        for finding in ERRORS:
            with self.subTest(rule=finding.rule_id):
                self.assertEqual(off.explain(finding), Explanation.unavailable())


class OrderTest(unittest.TestCase):
    def test_api_off_uses_the_reference(self) -> None:
        self.assertEqual(ApiOff(everything_ticked()).explain(FINDING).source, "reference")
        self.assertEqual(ApiOff().explain(FINDING), Explanation.unavailable())

    def test_api_on_asks_the_model_first(self) -> None:
        model = Fixed(MODEL_ANSWER)
        got = ModelThenReference(model, everything_ticked()).explain(FINDING)
        self.assertEqual(got, MODEL_ANSWER)
        self.assertEqual(got.source, "model")
        self.assertEqual(model.calls, 1)

    def test_reference_only_when_the_model_gives_none(self) -> None:
        for answer in (Explanation.unavailable(), RuntimeError("model down")):
            with self.subTest(answer=type(answer).__name__):
                model = Fixed(answer)
                with self.assertLogs("nocap.written", "WARNING") if isinstance(answer, Exception) else nullcontext():
                    got = ModelThenReference(model, everything_ticked()).explain(FINDING)
                self.assertEqual(got, CASE.reference.ready(source="reference"))
                self.assertEqual(model.calls, 1)

    def test_no_model_answer_and_no_reference_is_unavailable(self) -> None:
        nothing = ReferenceExplainer({})
        got = ModelThenReference(Fixed(Explanation.unavailable()), nothing).explain(FINDING)
        self.assertEqual(got, Explanation.unavailable())

    def test_a_pending_model_answer_is_kept(self) -> None:
        got = ModelThenReference(Fixed(Explanation.pending()), everything_ticked()).explain(FINDING)
        self.assertEqual(got, Explanation.pending())


class MockTest(unittest.TestCase):
    def test_reference_explanations_in_the_mock_are_the_references_word_for_word(self) -> None:
        example = json.loads((EXAMPLES / "result-invalid-vat-relevant.json").read_text(encoding="utf-8"))
        written = [f for f in example["findings"] if f["explanation"] and f["explanation"]["source"] == "reference"]
        self.assertEqual(sorted({f["rule_id"] for f in written}), ["BR-DE-16", "BR-S-02"])
        by_rule = {f.rule_id: f for f in ERRORS}
        for f in written:
            with self.subTest(rule=f["rule_id"]):
                case = BY_INPUT[prompt_input(by_rule[f["rule_id"]])]
                expected = case.reference.ready(source="reference").model_dump(mode="json")
                self.assertEqual(f["explanation"], expected)


if __name__ == "__main__":
    unittest.main()

"""Written explanations (backend/nocap/written.py, Proposal 8). Offline, no API, no Docker.

1. Gate: a reference reaches a user only if its case id is ticked (`checked`), it is a business rule,
   the finding's whole model input equals the reference's, and it passes the guards today.
   Anything else → `unavailable`, as without this module.
2. Today nothing is ticked, so merging changes nothing a user sees: every error stays `unavailable`.
3. Order: API off → reference; API on → model first, the reference only when the model gives
   `unavailable` or fails.
4. The contract mock with `source: reference` copies the reference text word for word.
5. Templates (P2-89, P2-93) for the 6 schema/XML codes: used only when ticked, for their own rule id
   and step, on a whole-message match, with every fill-in a schema name (a masked or unknown name
   gives `unavailable`; {attribute} only an attribute name), and only if the filled text passes the
   guards. A template's example is the real masked KoSIT message the eval case for that code was
   written from; the 2 codes with no eval case (P2-90's files) have KoSIT's message pinned in
   tests/test_api_off.py instead.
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
from nocap.written import (  # noqa: E402
    STEP,
    TEMPLATE_STEPS,
    ModelThenReference,
    ReferenceExplainer,
    TemplateExplainer,
    Written,
    _schema_names,
    fill_in,
    load_checked,
    load_templates,
    usable,
)

CASES = load_references()
BY_INPUT = {c.input: c for c in CASES}
_, REPORT = KOSIT_SOURCES["result-invalid-vat-relevant.json"]
FINDINGS = parse_report((REPORTS / REPORT).read_bytes()).findings
ERRORS = [f for f in FINDINGS if f.severity == "error"]
# BR-S-02 from the vat-relevant mock: a business rule with a reference.
FINDING = next(f for f in ERRORS if f.rule_id == "BR-S-02")
CASE = BY_INPUT[prompt_input(FINDING)]
ALL_IDS = [c.id for c in CASES]
TEMPLATES = load_templates()
TEMPLATE_IDS = [t.id for t in TEMPLATES]
# The schema/XML errors of the 5 broken files as KoSIT reports them: ubl-truncated from its real
# report, the others with the raw messages their eval cases were masked from (the last two have no
# case and no value in the message: raw = masked, pinned against real KoSIT in test_api_off).
GENERIC = parse_report((REPORTS / "ubl-truncated-report.xml").read_bytes()).findings[0]
RAW = {
    "cvc-complex-type.2.2": "Element 'cbc:IssueDate' must have no element [children], and the value must be valid.",
    "cvc-complex-type.2.4.a": next(c for c in CASES if c.id == "cvc-complex-type.2.4.a").input.kosit_message or "",
    "cvc-datatype-valid.1.2.1": "'04.04.2016' is not a valid value for 'date'.",
    "cvc-complex-type.2.4.b": next(t for t in TEMPLATES if t.id == "template:cvc-complex-type.2.4.b").example_message,
    "cvc-complex-type.4": "Attribute 'currencyID' must appear on element 'cbc:PayableAmount'.",
}
# Schema codes with a template but no eval case (P2-93): no reference, so nothing to check against.
TEMPLATE_ONLY = {"cvc-complex-type.2.4.b": "ubl-no-payable-amount", "cvc-complex-type.4": "ubl-amount-without-currency"}
SCHEMA = {r: replace(GENERIC, step="schema", rule_id=r, kosit_message=m) for r, m in RAW.items()}
SCHEMA_AND_XML = {**SCHEMA, "generic-error": GENERIC}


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

    def test_only_the_42_business_rule_cases_can_ever_be_used(self) -> None:
        used = usable(CASES, ALL_IDS)
        self.assertEqual(len(used), 42)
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
        self.assertLessEqual(load_checked(), set(ALL_IDS) | set(TEMPLATE_IDS))

    def test_api_off_gives_unavailable_for_the_schema_and_xml_errors_too(self) -> None:
        with redirect_stderr(io.StringIO()):
            off = explainer_from_env({})
        for rule, finding in SCHEMA_AND_XML.items():
            with self.subTest(rule=rule):
                self.assertEqual(off.explain(finding), Explanation.unavailable())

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


def templates_ticked() -> TemplateExplainer:
    return TemplateExplainer(TEMPLATES, TEMPLATE_IDS)


class TemplateTest(unittest.TestCase):
    def test_one_template_per_schema_eval_case_its_example_the_real_masked_message(self) -> None:
        schema_cases = {c.input.rule_id: c for c in CASES if c.input.step != STEP}
        self.assertFalse(set(schema_cases) & set(TEMPLATE_ONLY))
        self.assertEqual(sorted(t.rule_id for t in TEMPLATES), sorted([*schema_cases, *TEMPLATE_ONLY]))
        for t in TEMPLATES:
            with self.subTest(t.id):
                self.assertEqual(t.id, f"template:{t.rule_id}")
                self.assertIn(t.step, TEMPLATE_STEPS)
                self.assertEqual(t.placeholders(), set(t.pattern.groupindex))
                example = t.filled(t.example_message)
                assert example is not None
                if t.rule_id in TEMPLATE_ONLY:
                    item = prompt_input(SCHEMA[t.rule_id])
                    self.assertEqual((t.step, t.example_source), ("schema", TEMPLATE_ONLY[t.rule_id]))
                    self.assertEqual(t.example_message, item.kosit_message)
                    self.assertEqual(check(example, item), ())
                    self.assertEqual(example.who_should_fix_it, "sender")
                    continue
                case = schema_cases[t.rule_id]
                self.assertEqual((t.step, t.example_source), (case.input.step, case.sources[0]))
                self.assertEqual(t.example_message, case.input.kosit_message)
                self.assertEqual(check(example, case.input), ())
                self.assertEqual(example.who_should_fix_it, case.reference.who_should_fix_it)

    def test_the_5_broken_files_get_their_filled_template_once_ticked(self) -> None:
        expected = {
            "cvc-complex-type.2.2": ("Das Element cbc:IssueDate enthält", "The element cbc:IssueDate does"),
            "cvc-complex-type.2.4.a": (
                "Elements IssueDate hat der Validator eines dieser Elemente erwartet: ProfileExecutionID, ID.",
                "where the element IssueDate is, the validator expected one of these elements: ProfileExecutionID, ID.",
            ),
            "cvc-datatype-valid.1.2.1": ("für den Datentyp date verlangt", "for the data type date."),
            "generic-error": ("Die Datei lässt sich nicht als XML lesen", "The file cannot be read as XML"),
            "cvc-complex-type.2.4.b": (
                "Das Element cac:LegalMonetaryTotal ist nicht vollständig",
                "expected one of these elements: AllowanceTotalAmount, ChargeTotalAmount, PrepaidAmount,"
                " PayableRoundingAmount, PayableAmount.",
            ),
            "cvc-complex-type.4": (
                "Am Element cbc:PayableAmount fehlt das Attribut currencyID.",
                "The element cbc:PayableAmount is missing the attribute currencyID.",
            ),
        }
        schema = validator_for(load_spec(), "/components/schemas/Explanation")
        for rule, finding in SCHEMA_AND_XML.items():
            with self.subTest(rule=rule):
                got = templates_ticked().explain(finding)
                self.assertEqual((got.status, got.source), ("ready", "reference"))
                schema.validate(got.model_dump(mode="json"))
                assert got.de is not None and got.en is not None
                de, en = expected[rule]
                self.assertIn(de, got.de.what_is_wrong)
                self.assertIn(en, got.en.what_is_wrong)
                for text in (got.de, got.en):
                    self.assertNotRegex(" ".join(text.model_dump().values()), r"[{}]")
                self.assertNotIn("04.04.2016", got.model_dump_json())  # the type, never the value

    def test_unticked_is_unavailable(self) -> None:
        for rule, finding in SCHEMA_AND_XML.items():
            with self.subTest(rule=rule):
                others = [i for i in TEMPLATE_IDS if i != f"template:{rule}"]
                self.assertEqual(TemplateExplainer(TEMPLATES, others).explain(finding), Explanation.unavailable())
                # Ticking the eval case of the same code is not ticking its template.
                self.assertEqual(TemplateExplainer(TEMPLATES, ALL_IDS).explain(finding), Explanation.unavailable())

    def test_only_its_own_rule_and_step_never_business_rules(self) -> None:
        finding = SCHEMA["cvc-complex-type.2.2"]
        for other in (
            replace(finding, step="business_rules"),
            replace(finding, step="xml"),
            replace(finding, rule_id="cvc-complex-type.2.3"),
            replace(finding, severity="warning"),
        ):
            with self.subTest(step=other.step, rule=other.rule_id, severity=other.severity):
                self.assertEqual(templates_ticked().explain(other), Explanation.unavailable())
        # A template file that claimed a business rule step would not be loaded at all.
        as_business_rule = TemplateExplainer([replace(t, step=STEP) for t in TEMPLATES], TEMPLATE_IDS)
        self.assertEqual(as_business_rule.templates, {})

    def test_a_message_that_does_not_match_as_a_whole_is_unavailable(self) -> None:
        messages = {
            "cvc-complex-type.2.2": RAW["cvc-complex-type.2.2"] + " And something else.",
            "cvc-complex-type.2.4.a": (
                "Invalid content was found starting with element 'cbc:Note'."
                " No child element is expected at this point."
            ),
            "cvc-datatype-valid.1.2.1": "Value is not valid for 'date'.",
            # A generic-error that is not an XML parser error (no SXXP0003): another failure, no text.
            "generic-error": "IOException while reading resource /in/x.xml: Something else went wrong",
        }
        for rule, message in messages.items():
            with self.subTest(rule=rule):
                finding = replace(SCHEMA_AND_XML[rule], kosit_message=message)
                self.assertEqual(templates_ticked().explain(finding), Explanation.unavailable())

    def test_a_masked_or_unknown_name_is_never_filled_in(self) -> None:
        elements, _, attributes = _schema_names()
        self.assertNotIn("TextType", elements)  # a type: mask_message keeps it, a template does not
        listed_type = (
            "Invalid content was found starting with element '{\"urn:x\":IssueDate}'."
            " One of '{\"urn:x\":TextType}' is expected."
        )
        messages = {
            "cvc-complex-type.2.2": [
                "Element 'Name' must have no element [children], and the value must be valid.",  # bare: masked
                "Element 'cbc:NoSuchElement' must have no element [children], and the value must be valid.",
            ],
            "cvc-complex-type.2.4.a": [listed_type],
            "cvc-datatype-valid.1.2.1": ["'04.04.2016' is not a valid value for 'NoSuchType'."],
            "cvc-complex-type.4": [
                "Attribute '…' must appear on element 'cbc:PayableAmount'.",  # masked
                "Attribute 'PayableAmount' must appear on element 'cbc:PayableAmount'.",  # an element, not an attribute
                "Attribute 'currencyID' must appear on element '…'.",
            ],
            "cvc-complex-type.2.4.b": [
                "The content of element 'cac:LegalMonetaryTotal' is not complete."
                " One of '{\"urn:x\":TextType}' is expected."
            ],
        }
        self.assertNotIn("PayableAmount", attributes)
        for rule, wrong in messages.items():
            for message in wrong:
                with self.subTest(message=message):
                    finding = replace(SCHEMA[rule], kosit_message=message)
                    self.assertEqual(templates_ticked().explain(finding), Explanation.unavailable())

    def test_fill_in_takes_only_schema_names(self) -> None:
        self.assertEqual(fill_in("element", "cbc:IssueDate"), "cbc:IssueDate")
        self.assertEqual(fill_in("expected", '{"urn:a":ProfileExecutionID, "urn:a":ID}'), "ProfileExecutionID, ID")
        self.assertEqual(fill_in("type", "date"), "date")
        self.assertEqual(fill_in("attribute", "currencyID"), "currencyID")
        for placeholder, printed in [
            ("element", "…"),
            ("element", "IssueDate"),
            ("element", "cbc:NoSuchElement"),
            ("element", '{"urn:a":ID, "urn:a":NoSuchElement}'),
            ("element", "date"),
            ("type", "…"),
            ("type", "04.04.2016"),
            ("type", "cbc:IssueDate"),
            ("attribute", "…"),
            ("attribute", "PayableAmount"),
            ("attribute", "cbc:currencyID"),
            ("element", "currencyID"),
        ]:
            with self.subTest(placeholder=placeholder, printed=printed):
                self.assertIsNone(fill_in(placeholder, printed))

    def test_a_filled_text_the_guards_reject_is_not_shown(self) -> None:
        t = next(t for t in TEMPLATES if t.rule_id == "cvc-complex-type.2.2")
        bad_en = t.text.en.model_copy(update={"what_is_wrong": "The element {element} makes this a valid invoice."})
        bad = replace(t, text=t.text.model_copy(update={"en": bad_en}))
        with self.assertLogs("nocap.written", "WARNING") as logs:
            got = TemplateExplainer([bad], [t.id]).explain(SCHEMA["cvc-complex-type.2.2"])
        self.assertEqual(got, Explanation.unavailable())
        line = json.loads(logs.records[0].getMessage())
        self.assertEqual((line["event"], line["reasons"]), ("template_rejected", ["verdict:en"]))

    def test_written_uses_references_for_business_rules_and_templates_for_the_rest(self) -> None:
        written = Written(everything_ticked(), templates_ticked())
        self.assertEqual(written.explain(FINDING), CASE.reference.ready(source="reference"))
        for finding in SCHEMA_AND_XML.values():
            self.assertEqual(written.explain(finding), templates_ticked().explain(finding))
        only_references = Written(everything_ticked(), TemplateExplainer(TEMPLATES, []))
        self.assertEqual(only_references.explain(GENERIC), Explanation.unavailable())

    def test_api_on_falls_back_to_the_template_when_the_model_gives_none(self) -> None:
        written = Written(ReferenceExplainer({}), templates_ticked())
        got = ModelThenReference(Fixed(Explanation.unavailable()), written).explain(GENERIC)
        self.assertEqual(got, templates_ticked().explain(GENERIC))
        self.assertEqual(ApiOff(written).explain(GENERIC).source, "reference")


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

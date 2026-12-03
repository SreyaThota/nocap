"""Checks contracts/openapi.yaml against contracts/examples/*.json, the mocks the frontend builds on.

Every response in openapi.yaml links its examples with `externalValue`. This test validates each
linked file against the schema of the response that links it, and fails if an example is linked
nowhere or a link points at a missing file. The schemas forbid unknown fields, so a field the
backend adds without a contract change (or the frontend expects without one) shows up here.

OpenAPI 3.1 schemas are JSON Schema 2020-12, so plain `jsonschema` validates them. Needs PyYAML and
jsonschema from backend/requirements-dev.lock; skips without them (tests/ci.py turns a skip into a
failure in CI).
"""

import json
import unittest
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

try:
    import yaml  # type: ignore[import-untyped]  # no hints in PyYAML; types-PyYAML not locked
    from jsonschema import Draft202012Validator  # type: ignore[import-untyped]  # types-jsonschema not locked
    from referencing import Registry, Resource
    from referencing.jsonschema import DRAFT202012
except ImportError as exc:  # pragma: no cover - only without the dev lock
    raise unittest.SkipTest(f"needs the dev dependencies (make venv): {exc}") from exc

CONTRACTS = Path(__file__).resolve().parents[1] / "contracts"
SPEC_FILE = CONTRACTS / "openapi.yaml"
EXAMPLES = CONTRACTS / "examples"
SPEC_URI = "urn:nocap:openapi"

# Proposal 1 (accepted 2026-11-27 20:42): exactly these operations, nothing more.
OPERATIONS = {
    ("post", "/v1/checks"),
    ("get", "/v1/checks"),
    ("get", "/v1/checks/{check_id}"),
    ("delete", "/v1/checks/{check_id}"),
    ("get", "/v1/checks/{check_id}/result"),
    ("get", "/v1/checks/{check_id}/report"),
    ("get", "/v1/checks/{check_id}/export"),
}
HTTP_METHODS = {"get", "put", "post", "delete", "patch", "head", "options", "trace"}


def load_spec() -> dict[str, Any]:
    spec = yaml.safe_load(SPEC_FILE.read_text(encoding="utf-8"))
    assert isinstance(spec, dict)
    return spec


def pointer(*parts: str) -> str:
    return "/" + "/".join(p.replace("~", "~0").replace("/", "~1") for p in parts)


def resolve(spec: dict[str, Any], ref: str) -> Any:
    node: Any = spec
    for part in ref.removeprefix("#/").split("/"):
        node = node[part.replace("~1", "/").replace("~0", "~")]
    return node


def validator_for(spec: dict[str, Any], schema_pointer: str) -> Draft202012Validator:
    registry: Registry[Any] = Registry().with_resource(
        SPEC_URI, Resource.from_contents(spec, default_specification=DRAFT202012)
    )
    return Draft202012Validator(
        {"$ref": f"{SPEC_URI}#{schema_pointer}"},
        registry=registry,
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )


def linked_examples(spec: dict[str, Any]) -> Iterator[tuple[str, str, str]]:
    """Yields (where, schema pointer, example file name) for every externalValue in a response."""
    for path, item in spec["paths"].items():
        for method, op in item.items():
            if method not in HTTP_METHODS:
                continue
            for status, response in op["responses"].items():
                base = ("paths", path, method, "responses", status)
                if "$ref" in response:
                    base = tuple(response["$ref"].removeprefix("#/").split("/"))
                    response = resolve(spec, response["$ref"])
                for media, content in response.get("content", {}).items():
                    for example in content.get("examples", {}).values():
                        if "externalValue" in example:
                            yield (
                                f"{method.upper()} {path} {status} {media}",
                                pointer(*base, "content", media, "schema"),
                                example["externalValue"].removeprefix("examples/"),
                            )


def all_refs(node: Any) -> Iterator[str]:
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "$ref" and isinstance(value, str):
                yield value
            else:
                yield from all_refs(value)
    elif isinstance(node, list):
        for value in node:
            yield from all_refs(value)


def load_example(name: str) -> Any:
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


class OpenApiDocumentTest(unittest.TestCase):
    spec: dict[str, Any]

    @classmethod
    def setUpClass(cls) -> None:
        cls.spec = load_spec()

    def test_version_and_operations(self) -> None:
        self.assertEqual(self.spec["openapi"], "3.1.0")
        self.assertEqual(self.spec["info"]["version"], "0.1.4")
        operations = {
            (method, path) for path, item in self.spec["paths"].items() for method in item if method in HTTP_METHODS
        }
        self.assertEqual(operations, OPERATIONS)

    def test_operation_ids_are_unique(self) -> None:
        ids = [op["operationId"] for item in self.spec["paths"].values() for m, op in item.items() if m in HTTP_METHODS]
        self.assertEqual(len(ids), len(set(ids)))

    def test_every_ref_resolves(self) -> None:
        for ref in all_refs(self.spec):
            with self.subTest(ref):
                self.assertTrue(ref.startswith("#/"), "only local refs")
                resolve(self.spec, ref)

    def test_component_schemas_are_valid_json_schema(self) -> None:
        for name, schema in self.spec["components"]["schemas"].items():
            with self.subTest(name):
                Draft202012Validator.check_schema(schema)

    def test_every_json_response_has_an_example(self) -> None:
        linked = {where.rsplit(" ", 1)[0] for where, _, _ in linked_examples(self.spec)}
        for path, item in self.spec["paths"].items():
            for method, op in item.items():
                if method not in HTTP_METHODS:
                    continue
                for status, response in op["responses"].items():
                    if "$ref" in response:
                        response = resolve(self.spec, response["$ref"])
                    for media in response.get("content", {}):
                        if media.endswith("json"):
                            with self.subTest(f"{method} {path} {status}"):
                                self.assertIn(f"{method.upper()} {path} {status}", linked)


class ExamplesMatchSchemaTest(unittest.TestCase):
    spec: dict[str, Any]

    @classmethod
    def setUpClass(cls) -> None:
        cls.spec = load_spec()

    def test_every_linked_example_validates(self) -> None:
        for where, schema_pointer, name in linked_examples(self.spec):
            with self.subTest(f"{name} as {where}"):
                self.assertTrue((EXAMPLES / name).is_file(), f"missing file {name}")
                errors = [
                    f"{'/'.join(map(str, e.absolute_path)) or '(root)'}: {e.message}"
                    for e in validator_for(self.spec, schema_pointer).iter_errors(load_example(name))
                ]
                self.assertEqual(errors, [])

    def test_every_example_file_is_linked(self) -> None:
        linked = {name for _, _, name in linked_examples(self.spec)}
        on_disk = {p.name for p in EXAMPLES.glob("*.json")}
        self.assertEqual(on_disk - linked, set(), "example files no response links to")


class SchemaIsStrictTest(unittest.TestCase):
    """The schemas must reject what the contract forbids, not only accept the examples."""

    spec: dict[str, Any]
    result: Draft202012Validator
    status: Draft202012Validator

    @classmethod
    def setUpClass(cls) -> None:
        cls.spec = load_spec()
        cls.result = validator_for(cls.spec, "/components/schemas/CheckResult")
        cls.status = validator_for(cls.spec, "/components/schemas/CheckStatus")

    def assert_rejected(self, validator: Draft202012Validator, document: Any) -> None:
        self.assertFalse(validator.is_valid(document))

    def test_rejects_an_invented_field(self) -> None:
        r = load_example("result-invalid.json")
        r["findings"][0]["confidence"] = 0.9
        self.assert_rejected(self.result, r)
        r = load_example("result-valid.json")
        r["validation"]["ai_verdict"] = "valid"
        self.assert_rejected(self.result, r)

    def test_rejects_an_outcome_that_contradicts_kosit(self) -> None:
        r = load_example("result-invalid.json")
        r["validation"]["outcome"] = "valid_with_notes"  # KoSIT said reject
        r["validation"]["invalid_reason"] = None
        self.assert_rejected(self.result, r)
        r = load_example("result-valid.json")
        r["validation"]["invalid_reason"] = "format_error"  # a reason on a green result
        self.assert_rejected(self.result, r)

    def test_rejects_a_kosit_reason_without_a_kosit_verdict(self) -> None:
        r = load_example("result-unknown-document-type.json")
        r["validation"]["assessment"] = None  # KoSIT's reason, but "KoSIT not asked"
        self.assert_rejected(self.result, r)
        r = load_example("result-invalid.json")
        r["validation"]["assessment"] = "accept"  # accepted but red
        self.assert_rejected(self.result, r)

    def test_rejects_a_pre_kosit_reason_with_a_kosit_verdict(self) -> None:
        r = load_example("result-unknown-document-type.json")
        r["validation"]["invalid_reason"] = "no_embedded_xml"  # KoSIT rejected, but "never asked"
        self.assert_rejected(self.result, r)

    def test_rejects_kosit_data_when_kosit_was_not_asked(self) -> None:
        source = load_example("result-unknown-document-type.json")
        for change in ("engine", "scenario", "counts", "finding", "report", "green"):
            with self.subTest(change):
                r = load_example("result-no-embedded-xml.json")
                if change == "engine":
                    r["validation"]["engine"] = source["validation"]["engine"]
                elif change == "scenario":
                    r["validation"]["scenario"] = "EN16931 XRechnung (UBL Invoice)"
                elif change == "counts":
                    r["validation"]["counts"]["error"] = 1
                elif change == "finding":
                    r["findings"] = load_example("result-invalid.json")["findings"]
                elif change == "report":
                    r["links"]["report_xml"] = r["links"]["self"] + "/report?format=xml"
                else:
                    r["validation"]["outcome"], r["validation"]["invalid_reason"] = "valid", None
                self.assert_rejected(self.result, r)

    def test_rejects_a_not_covered_result_that_claims_more(self) -> None:
        # Proposal 7: not_covered means KoSIT was not asked and nothing is wrong or right; the code says why.
        rejected: dict[str, Callable[[Any], object]] = {
            "a KoSIT verdict": lambda r: r["validation"].update(assessment="accept"),
            "a reject": lambda r: r["validation"].update(assessment="reject"),
            "an invalid_reason": lambda r: r["validation"].update(invalid_reason="unknown_document_type"),
            "an engine": lambda r: r["validation"].update(engine="KoSIT Validator 1.6.3"),
            "an error count": lambda r: r["validation"]["counts"].update(error=1),
            "a finding": lambda r: r.update(findings=load_example("result-invalid.json")["findings"]),
            "a report link": lambda r: r["links"].update(report_xml=r["links"]["self"] + "/report?format=xml"),
            "a green code": lambda r: r["summary"].update(code="valid"),
            "a red code": lambda r: r["summary"].update(code="unknown_document_type"),
        }
        for name in ("result-profile-not-covered-basic.json", "result-profile-not-covered-extended.json"):
            self.assertTrue(self.result.is_valid(load_example(name)))
            for what, change in rejected.items():
                with self.subTest(f"{name}: {what}"):
                    r = load_example(name)
                    change(r)
                    self.assert_rejected(self.result, r)

    def test_rejects_the_not_covered_code_on_a_kosit_result(self) -> None:
        for name in ("result-valid.json", "result-invalid.json", "result-profile-not-allowed.json"):
            with self.subTest(name):
                r = load_example(name)
                r["summary"]["code"] = "profile_not_covered"
                self.assert_rejected(self.result, r)
        r = load_example("result-valid.json")
        r["validation"]["outcome"] = "not_covered"  # KoSIT accepted, so it was asked
        self.assert_rejected(self.result, r)
        r["summary"]["code"] = "profile_not_covered"  # even with a matching code: KoSIT ran
        self.assert_rejected(self.result, r)

    def test_rejects_a_missing_report_link_when_kosit_ran(self) -> None:
        r = load_example("result-invalid.json")
        r["links"]["report_html"] = None
        self.assert_rejected(self.result, r)

    def test_rejects_an_unknown_profile(self) -> None:
        r = load_example("result-profile-not-allowed.json")
        r["format"]["profile"] = "XRECHNUNG"  # unknown BT-24 gives null, never a guessed name
        self.assert_rejected(self.result, r)

    def test_rejects_money_as_a_number(self) -> None:
        r = load_example("result-valid.json")
        r["invoice"]["total_gross"] = 336.9
        self.assert_rejected(self.result, r)
        r["invoice"]["total_gross"] = "336.9"  # always two places
        self.assert_rejected(self.result, r)

    def test_accepts_missing_money(self) -> None:
        # Proposal 5: official sample 01.05 has no BT-110. Missing is null, still present (required).
        r = load_example("result-valid.json")
        for key in ("total_net", "total_vat", "total_gross", "amount_due"):
            with self.subTest(key):
                r["invoice"][key] = None
                self.assertTrue(self.result.is_valid(r))
        del r["invoice"]["total_vat"]
        self.assert_rejected(self.result, r)

    def test_rejects_a_half_written_explanation(self) -> None:
        r = load_example("result-invalid.json")
        r["findings"][0]["explanation"]["en"] = None  # ready but no English text
        self.assert_rejected(self.result, r)
        r = load_example("result-invalid-format.json")
        r["findings"][0]["explanation"]["who_should_fix_it"] = "sender"  # pending must be empty
        self.assert_rejected(self.result, r)

    def test_rejects_hints_that_are_not_in_the_contract(self) -> None:
        def with_hint(change: dict[str, Any]) -> Any:
            r = load_example("result-valid-with-hints.json")
            r["hints"][0].update(change)
            return r

        self.assertTrue(self.result.is_valid(with_hint({})))
        values = load_example("result-valid-with-hints.json")["hints"][0]["values"]
        rejected: dict[str, dict[str, Any]] = {
            "a sentence": {"message": "Payment is overdue"},
            "an unknown code": {"code": "unusual_vat_rate"},
            "a rule id": {"business_terms": ["BR-DE-15"]},
            "no business term": {"business_terms": []},
            "a number value": {"values": {**values, "amount_due": 45.22}},
            "an invented value": {"values": {**values, "days_overdue": "4855"}},
            "a missing value": {"values": {k: v for k, v in values.items() if k != "due_date"}},
            "another code's values": {"code": "due_before_issue"},
        }
        for what, change in rejected.items():
            with self.subTest(what):
                self.assert_rejected(self.result, with_hint(change))

    def test_rejects_a_summary_that_is_not_the_fixed_template_shape(self) -> None:
        # Proposal 6: one headline + detail per language, nothing else (no score, no free verdict).
        rejected: dict[str, Callable[[Any], object]] = {
            "missing": lambda r: r.pop("summary"),
            "an invented field": lambda r: r["summary"].update(verdict="ok"),
            "an invented text field": lambda r: r["summary"]["en"].update(tip="Ask the sender."),
            "one language only": lambda r: r["summary"].pop("de"),
            "an empty headline": lambda r: r["summary"]["de"].update(headline=""),
            "a null detail": lambda r: r["summary"]["en"].update(detail=None),
            "no detail": lambda r: r["summary"]["en"].pop("detail"),
            "an unknown code": lambda r: r["summary"].update(code="invalid"),
        }
        for what, change in rejected.items():
            with self.subTest(what):
                r = load_example("result-valid.json")
                change(r)
                self.assert_rejected(self.result, r)

    def test_rejects_a_summary_code_that_contradicts_the_verdict(self) -> None:
        # The headline follows the verdict: code = outcome, or invalid_reason when invalid.
        for name, code in [
            ("result-valid.json", "valid_with_notes"),
            ("result-valid-with-notes.json", "valid"),
            ("result-valid.json", "vat_relevant_rule_error"),
            ("result-invalid.json", "valid"),
            ("result-invalid.json", "vat_relevant_rule_error"),
            ("result-no-embedded-xml.json", "profile_not_allowed"),
            ("result-unsafe-xml.json", "unreadable_pdf"),
        ]:
            with self.subTest(f"{name} as {code}"):
                r = load_example(name)
                self.assertTrue(self.result.is_valid(r))
                r["summary"]["code"] = code
                self.assert_rejected(self.result, r)

    def test_rejects_steps_out_of_order(self) -> None:
        s = load_example("check-status-validating.json")
        s["steps"] = list(reversed(s["steps"]))
        self.assert_rejected(self.status, s)


if __name__ == "__main__":
    unittest.main()

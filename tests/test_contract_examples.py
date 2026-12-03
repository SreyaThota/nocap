"""Checks contracts/examples/*.json, the mocks the frontend builds on.

The examples are the contract until openapi.yaml has the endpoints, so they must be internally
consistent. Most importantly, the colour (outcome) is derived from KoSIT's assessment and never
decided separately: these rules are written down here once and the backend must follow them.
"""

import json
import re
import unittest
from pathlib import Path
from typing import Any

EXAMPLES = Path(__file__).resolve().parents[1] / "contracts" / "examples"

CHECK_STATUSES = {"queued", "reading", "validating", "explaining", "done", "failed"}
STEP_KEYS = ["read", "validate", "explain"]
STEP_STATES = {"pending", "active", "done", "skipped", "failed"}
SEVERITIES = {"error", "warning", "information"}
CATEGORIES = {"format", "vat_relevant", "other_business_rule", "unclassified"}
EXPLANATION_STATUSES = {"pending", "ready", "unavailable"}
WHO = {"sender", "recipient", "both"}
DECIMAL = re.compile(r"^-?\d+\.\d{2}$")
# Proposal 3: decided before KoSIT runs, so KoSIT gave no verdict (assessment null).
PRE_KOSIT_REASONS = {"no_embedded_xml", "profile_not_allowed", "unsafe_xml", "unreadable_pdf"}
HINT_CODES = {"payment_overdue", "due_before_issue", "issue_date_in_future", "possible_duplicate"}
BUSINESS_TERM = re.compile(r"^B[TG]-\d+$")


def load(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((EXAMPLES / name).read_text(encoding="utf-8"))
    return data


def names(prefix: str) -> list[str]:
    return sorted(p.name for p in EXAMPLES.glob(f"{prefix}*.json"))


def derive_outcome(assessment: str, findings: list[dict[str, Any]]) -> str:
    """Red only if KoSIT rejects. Yellow if KoSIT accepts but reports an error or warning.

    Proposal 4 (b): NoCap's hints are not an argument. Only KoSIT decides the colour.
    """
    if assessment == "reject":
        return "invalid"
    if any(f["severity"] in ("error", "warning") for f in findings):
        return "valid_with_notes"
    return "valid"


def derive_invalid_reason(findings: list[dict[str, Any]], scenario: str | None) -> str:
    """Worst category wins; an unmapped rule is never silently treated as harmless.

    Proposal 2: well-formed XML for which KoSIT has no XRechnung scenario is
    `unknown_document_type`, but a format finding wins (a truncated file has no scenario either).
    """
    categories = {f["category"] for f in findings if f["severity"] == "error" and not f["tolerated"]}
    if "format" in categories:
        return "format_error"
    if scenario is None:
        return "unknown_document_type"
    for category, reason in (("vat_relevant", "vat_relevant_rule_error"), ("unclassified", "unclassified_rule_error")):
        if category in categories:
            return reason
    return "other_rule_error_only"


class ExampleFilesTest(unittest.TestCase):
    def test_every_example_is_valid_json(self) -> None:
        files = names("")
        self.assertGreater(len(files), 0)
        for name in files:
            with self.subTest(name):
                load(name)


class ResultExamplesTest(unittest.TestCase):
    def test_outcome_and_reason_follow_from_kosit(self) -> None:
        for name in names("result-"):
            with self.subTest(name):
                r = load(name)
                v = r["validation"]
                if v["assessment"] is None:
                    continue  # KoSIT was not asked: test_not_asked_means_nothing_from_kosit
                self.assertIn(v["assessment"], {"accept", "reject"})
                self.assertNotIn(v["invalid_reason"], PRE_KOSIT_REASONS)
                self.assertIsNotNone(r["links"]["report_xml"])
                self.assertIsNotNone(r["links"]["report_html"])
                self.assertEqual(v["outcome"], derive_outcome(v["assessment"], r["findings"]))
                expected_reason = (
                    derive_invalid_reason(r["findings"], v["scenario"]) if v["outcome"] == "invalid" else None
                )
                self.assertEqual(v["invalid_reason"], expected_reason)
                counts = {s: sum(f["severity"] == s for f in r["findings"]) for s in SEVERITIES}
                self.assertEqual(v["counts"], counts)
                self.assertTrue(v["engine"].startswith("KoSIT Validator"))

    def test_not_asked_means_nothing_from_kosit(self) -> None:
        not_asked = [n for n in names("result-") if load(n)["validation"]["assessment"] is None]
        self.assertEqual(len(not_asked), len(PRE_KOSIT_REASONS) + 2)  # + not_covered BASIC and EXTENDED
        for name in not_asked:
            with self.subTest(name):
                r = load(name)
                v = r["validation"]
                if v["outcome"] == "not_covered":
                    # Proposal 7: an allowed profile the rule set has no scenario for. Not red, no reason.
                    self.assertIsNone(v["invalid_reason"])
                    self.assertIn(r["format"]["profile"], {"BASIC", "EXTENDED"})
                else:
                    self.assertIn(v["invalid_reason"], PRE_KOSIT_REASONS)
                    self.assertEqual(v["outcome"], "invalid")
                self.assertEqual((v["engine"], v["configuration"], v["scenario"]), (None, None, None))
                self.assertEqual(v["counts"], {"error": 0, "warning": 0, "information": 0})
                self.assertEqual(r["findings"], [])
                self.assertEqual((r["links"]["report_xml"], r["links"]["report_html"]), (None, None))
                # Only a ZUGFeRD PDF with a profile we don't send has readable invoice XML to summarise.
                if v["invalid_reason"] == "profile_not_allowed" or v["outcome"] == "not_covered":
                    self.assertIsNotNone(r["invoice"])
                else:
                    self.assertIsNone(r["invoice"])

    def test_findings_are_well_formed(self) -> None:
        for name in names("result-"):
            r = load(name)
            accepted = r["validation"]["assessment"] == "accept"
            for f in r["findings"]:
                with self.subTest(f"{name} {f['id']}"):
                    self.assertIn(f["severity"], SEVERITIES)
                    self.assertIn(f["step"], {"xml", "schema", "business_rules"})
                    self.assertEqual(f["tolerated"], f["severity"] == "error" and accepted)
                    if f["severity"] == "error":
                        self.assertIn(f["category"], CATEGORIES)
                        self.assertEqual(f["category"] == "format", f["step"] in ("xml", "schema"))
                    else:
                        self.assertIsNone(f["category"])
                    # A category other than "unclassified" needs a sourced fact from docs/PROBLEM.md.
                    if f["category"] in {"format", "vat_relevant", "other_business_rule"}:
                        self.assertRegex(f["category_source"] or "", r"^L-\d{2}$")
                    else:
                        self.assertIsNone(f["category_source"])
                    # KoSIT's not-well-formed message (step xml) has neither (Proposal 2a).
                    if f["step"] != "xml":
                        self.assertTrue(f["location"]["xpath"] or f["location"]["line"])
                    self.assertTrue(f["kosit_message"])
                    self.assert_explanation(f)

    def assert_explanation(self, f: dict[str, Any]) -> None:
        e = f["explanation"]
        if f["severity"] != "error":
            self.assertIsNone(e)
            return
        self.assertIn(e["status"], EXPLANATION_STATUSES)
        if e["status"] == "ready":
            self.assertIn(e["who_should_fix_it"], WHO)
            for lang in ("de", "en"):
                self.assertEqual(set(e[lang]), {"what_is_wrong", "why_it_matters", "what_to_do"})
                self.assertTrue(all(e[lang].values()))
        else:
            self.assertEqual((e["who_should_fix_it"], e["de"], e["en"]), (None, None, None))

    def test_money_is_a_decimal_string_or_null(self) -> None:
        # Proposal 5: null = not in the file (or not exact to the cent); never 0.00, never a number.
        for name in names("result-"):
            invoice = load(name)["invoice"]
            if invoice is None:
                continue
            for key in ("total_net", "total_vat", "total_gross", "amount_due"):
                with self.subTest(f"{name} {key}"):
                    if invoice[key] is not None:
                        self.assertRegex(invoice[key], DECIMAL)

    def test_hints_are_observations_not_rules(self) -> None:
        for name in names("result-"):
            for hint in load(name)["hints"]:
                with self.subTest(f"{name} {hint['code']}"):
                    self.assertEqual(set(hint), {"code", "business_terms", "values"})
                    self.assertIn(hint["code"], HINT_CODES)
                    self.assertTrue(all(BUSINESS_TERM.match(t) for t in hint["business_terms"]))
                    self.assertTrue(all(isinstance(v, str) for v in hint["values"].values()))

    def test_a_hint_does_not_change_the_colour(self) -> None:
        # The example the UI builds the "Notes" section on is green although it has a hint.
        r = load("result-valid-with-hints.json")
        self.assertGreater(len(r["hints"]), 0)
        self.assertEqual((r["validation"]["assessment"], r["validation"]["outcome"]), ("accept", "valid"))
        self.assertEqual(derive_outcome("accept", []), "valid")

    def test_examples_cover_every_outcome_and_reason(self) -> None:
        results = [load(n)["validation"] for n in names("result-")]
        self.assertEqual({v["outcome"] for v in results}, {"valid", "valid_with_notes", "invalid", "not_covered"})
        reasons = {v["invalid_reason"] for v in results}
        self.assertLessEqual(
            {"format_error", "vat_relevant_rule_error", "other_rule_error_only", "unknown_document_type"}, reasons
        )
        self.assertLessEqual(PRE_KOSIT_REASONS, reasons)

    def test_summary_follows_the_verdict(self) -> None:
        # Proposal 6: the headline's code is the outcome, or the invalid_reason when invalid, and both
        # languages carry a headline and a detail. The sentences come from the backend (nocap.headline).
        for name in names("result-"):
            with self.subTest(name):
                r = load(name)
                v, s = r["validation"], r["summary"]
                expected = {"invalid": v["invalid_reason"], "not_covered": "profile_not_covered"}.get(v["outcome"])
                self.assertEqual(s["code"], expected or v["outcome"])
                for language in ("de", "en"):
                    self.assertEqual(set(s[language]), {"headline", "detail"})
                    self.assertTrue(s[language]["headline"] and s[language]["detail"])
                self.assertNotEqual(s["de"]["headline"], s["en"]["headline"])

    def test_unknown_document_type_has_no_scenario_and_no_findings(self) -> None:
        for name in names("result-"):
            r = load(name)
            if r["validation"]["invalid_reason"] == "unknown_document_type":
                with self.subTest(name):
                    self.assertIsNone(r["validation"]["scenario"])
                    self.assertEqual((r["findings"], r["invoice"]), ([], None))

    def test_format_error_wins_over_missing_scenario(self) -> None:
        truncated = {"step": "xml", "severity": "error", "tolerated": False, "category": "format"}
        self.assertEqual(derive_invalid_reason([truncated], scenario=None), "format_error")
        self.assertEqual(derive_invalid_reason([], scenario=None), "unknown_document_type")


class StatusExamplesTest(unittest.TestCase):
    def test_status_shape(self) -> None:
        for name in names("check-"):
            with self.subTest(name):
                s = load(name)
                self.assertIn(s["status"], CHECK_STATUSES)
                self.assertEqual([step["key"] for step in s["steps"]], STEP_KEYS)
                self.assertTrue(all(step["state"] in STEP_STATES for step in s["steps"]))
                self.assertEqual(s["links"]["result"] is not None, s["status"] == "done")
                self.assertEqual(s["error"] is not None, s["status"] == "failed")

    def test_status_agrees_with_its_result(self) -> None:
        # Same id = same check: the status the UI polls must tell the same story as the result.
        results = {load(n)["id"]: load(n) for n in names("result-")}
        done = [n for n in names("check-status-") if load(n)["status"] == "done"]
        self.assertGreater(len(done), 0)
        for name in done:
            with self.subTest(name):
                s = load(name)
                r = results[s["id"]]
                self.assertEqual(s["file"], {"name": r["file"]["name"], "size_bytes": r["file"]["size_bytes"]})
                self.assertEqual((s["created_at"], s["updated_at"]), (r["created_at"], r["completed_at"]))
                states = {step["key"]: step["state"] for step in s["steps"]}
                kosit_asked = r["validation"]["assessment"] is not None
                # KoSIT not asked → validate skipped ("done" would claim the official check ran).
                self.assertEqual(states["validate"], "done" if kosit_asked else "skipped")
                has_errors = any(f["severity"] == "error" for f in r["findings"])
                self.assertEqual(states["explain"], "done" if has_errors else "skipped")

    def test_running_status_names_a_known_file(self) -> None:
        results = {load(n)["id"]: load(n) for n in names("result-")}
        for name in names("check-status-"):
            s = load(name)
            if s["status"] in ("done", "failed"):
                continue
            with self.subTest(name):
                r = results[s["id"]]
                self.assertEqual(s["file"], {"name": r["file"]["name"], "size_bytes": r["file"]["size_bytes"]})

    def test_history_agrees_with_results(self) -> None:
        results = {load(n)["id"]: load(n) for n in names("result-")}
        items = load("checks-list.json")["items"]
        self.assertEqual([i["created_at"] for i in items], sorted((i["created_at"] for i in items), reverse=True))
        for item in items:
            with self.subTest(item["file_name"]):
                r = results[item["id"]]
                self.assertEqual(
                    (item["file_name"], item["created_at"], item["outcome"], item["error_count"]),
                    (
                        r["file"]["name"],
                        r["created_at"],
                        r["validation"]["outcome"],
                        # KoSIT not asked → nothing was counted, so the list says null, not 0
                        # (a red row with "0 errors" reads like red for no reason).
                        None if r["validation"]["assessment"] is None else r["validation"]["counts"]["error"],
                    ),
                )

    def test_history_shows_every_not_asked_case(self) -> None:
        # The list must show the UI each kind of check KoSIT was never asked about, red and neutral.
        results = {load(n)["id"]: load(n) for n in names("result-")}
        not_asked = {
            r["validation"]["invalid_reason"] or r["validation"]["outcome"]
            for r in results.values()
            if r["validation"]["assessment"] is None
        }
        listed = {
            results[i["id"]]["validation"]["invalid_reason"] or i["outcome"]
            for i in load("checks-list.json")["items"]
            if i["error_count"] is None
        }
        self.assertEqual(listed, not_asked)

    def test_history_items_point_to_checks(self) -> None:
        listing = load("checks-list.json")
        for item in listing["items"]:
            self.assertEqual(item["links"]["self"], f"/v1/checks/{item['id']}")
            self.assertIn(item["outcome"], {"valid", "valid_with_notes", "invalid", "not_covered", None})


class ProblemExamplesTest(unittest.TestCase):
    def test_errors_are_rfc9457_problems(self) -> None:
        for name in names("error-"):
            with self.subTest(name):
                p = load(name)
                self.assertTrue({"type", "title", "status", "detail", "code"} <= set(p))
                self.assertGreaterEqual(p["status"], 400)
                self.assertEqual(p["code"], name.removeprefix("error-").removesuffix(".json").replace("-", "_"))


if __name__ == "__main__":
    unittest.main()

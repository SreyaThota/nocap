"""nocap.agent and POST /v1/checks/{id}/correction-request: the correction-request agent (Phase G).

Fake model only (ScriptedModel, or scripted Messages): no real API call. The most important test is
NoWriteNoSendTest: no tool can write or send, and asking for a draft changes nothing.
"""

import ast
import io
import json
import sys
import unittest
from decimal import Decimal
from pathlib import Path
from typing import Any
from unittest import mock
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

from anthropic.types import Message  # noqa: E402
from test_worker import VALID_FILE, Stack  # noqa: E402

from nocap import agent  # noqa: E402
from nocap.agent import (  # noqa: E402
    PLACEHOLDERS,
    TOOL_NAMES,
    Agent,
    Draft,
    Problem,
    ScriptedModel,
    Snapshot,
    check_draft,
    draft_for,
    mailto,
    render,
    run_tool,
    snapshot_of,
    template_draft,
)

EXAMPLES = ROOT / "contracts" / "examples"
RESULT = json.loads((EXAMPLES / "result-invalid.json").read_text(encoding="utf-8"))
SNAP = snapshot_of(RESULT["id"], RESULT)
SECRET_VALUES = [v for v in SNAP.facts.values() if v]


def answer(text: str, stop: str = "end_turn") -> Message:
    return Message.model_validate(
        {
            "id": "msg",
            "type": "message",
            "role": "assistant",
            "model": "m",
            "content": [{"type": "text", "text": text}],
            "stop_reason": stop,
            "stop_sequence": None,
            "usage": {
                "input_tokens": 10,
                "output_tokens": 10,
                "cache_read_input_tokens": 0,
                "cache_creation_input_tokens": 0,
            },
        }
    )


def tool_use(name: str, data: dict[str, Any], n: int = 1) -> Message:
    message = answer("", "tool_use").model_dump()
    message["content"] = [{"type": "tool_use", "id": f"toolu_{n}", "name": name, "input": data}]
    return Message.model_validate(message)


def scripted(*answers: Message) -> Any:
    script = list(answers)

    def create(**body: Any) -> Message:
        create.requests.append(body)  # type: ignore[attr-defined]  # a function with a list on it
        return script.pop(0)

    create.requests = []  # type: ignore[attr-defined]  # as above
    return create


def run(create: Any, snapshot: Snapshot = SNAP, language: str = "de", **kw: Any) -> agent.Outcome:
    lines: list[dict[str, Any]] = []
    out = Agent(create, "fake", priced=False, on_log=lines.append, **kw).draft(snapshot, language)  # type: ignore[arg-type]  # language is checked by the API
    out.log = lines  # type: ignore[attr-defined]  # the test reads it back
    return out


class SnapshotTest(unittest.TestCase):
    def test_only_errors_kosit_did_not_tolerate(self) -> None:
        self.assertEqual(SNAP.rule_ids, ("BR-DE-15",))
        valid = json.loads((EXAMPLES / "result-valid-with-notes.json").read_text(encoding="utf-8"))
        self.assertEqual(snapshot_of("x", valid).problems, ())

    def test_tools_answer_short_and_only_about_this_check(self) -> None:
        self.assertIn("BR-DE-15", run_tool(SNAP, "get_findings", {"check_id": SNAP.check_id}))
        self.assertIn("error", run_tool(SNAP, "get_findings", {"check_id": "another"}))
        self.assertIn("not reported", run_tool(SNAP, "get_rule_text", {"rule_id": "BR-CO-15"}))
        self.assertIn("error", run_tool(SNAP, "send_email", {"check_id": SNAP.check_id}))
        for name in TOOL_NAMES:
            with self.subTest(name):
                text = run_tool(SNAP, name, {"check_id": SNAP.check_id, "rule_id": "BR-DE-15"})
                self.assertLessEqual(len(text), agent.MAX_TOOL_OUTPUT)
                for value in SECRET_VALUES:  # placeholders only, never the invoice's values
                    self.assertNotIn(value, text)


class NoWriteNoSendTest(unittest.TestCase):
    def test_every_tool_only_reads(self) -> None:
        self.assertEqual(TOOL_NAMES, ("get_findings", "get_rule_text", "get_invoice_fields", "get_sender"))
        self.assertEqual([t["name"] for t in agent.TOOLS], list(TOOL_NAMES))
        before = repr(SNAP)
        for name in TOOL_NAMES:
            run_tool(SNAP, name, {"check_id": SNAP.check_id, "rule_id": "BR-DE-15"})
        self.assertEqual(repr(SNAP), before)  # and Snapshot is frozen: it can't be changed at all

    def test_the_agent_module_has_no_way_to_send(self) -> None:
        tree = ast.parse((ROOT / "backend" / "nocap" / "agent.py").read_text(encoding="utf-8"))
        imported = {
            alias.name if isinstance(node, ast.Import) else f"{node.module}.{alias.name}"
            for node in ast.walk(tree)
            if isinstance(node, ast.Import | ast.ImportFrom)
            for alias in node.names
        }
        banned = (
            "smtplib",
            "email",
            "socket",
            "http",
            "urllib.request",
            "requests",
            "httpx",
            "subprocess",
            "sqlalchemy",
        )
        self.assertEqual([m for m in imported if m.split(".")[0] in banned or m.startswith("urllib.request")], [])
        self.assertIn("urllib.parse.quote", imported)  # the only urllib part: building a mailto link

    def test_asking_for_a_draft_changes_nothing_and_sends_nothing(self) -> None:
        stack = ApiTest("test_the_api_drafts_for_a_red_result")
        stack.setUp()
        check_id = stack.upload()
        stack.worker.drain()
        with stack.db() as db:
            from nocap.db import CheckRow

            row = db.get(CheckRow, check_id)
            assert row is not None
            before = (row.status, json.dumps(row.result, sort_keys=True), row.delete_after)
        with mock.patch("anthropic.Anthropic", side_effect=AssertionError("a model client")):
            response = stack.client.post(f"/v1/checks/{check_id}/correction-request", json={"language": "de"})
        self.assertEqual(response.status_code, 200)
        with stack.db() as db:
            row = db.get(CheckRow, check_id)
            assert row is not None
            self.assertEqual((row.status, json.dumps(row.result, sort_keys=True), row.delete_after), before)
        stack.doCleanups()


class LoopTest(unittest.TestCase):
    def test_the_fake_model_goes_through_the_tools_and_its_draft_passes(self) -> None:
        model = ScriptedModel(SNAP)
        out = run(model)
        self.assertEqual((out.source, out.reason), ("model", "ready"))
        self.assertEqual(
            [s.name for s in out.trace if s.kind == "tool"],
            ["get_findings", "get_rule_text", "get_sender", "get_invoice_fields"],
        )
        self.assertEqual(model.calls, 3)
        sent = json.dumps(model.requests, ensure_ascii=False)
        for value in SECRET_VALUES:
            self.assertNotIn(value, sent)

    def test_older_rounds_are_summarized_not_resent(self) -> None:
        model = ScriptedModel(SNAP)
        out = run(model)
        last = model.requests[-1]["messages"]
        self.assertEqual(len(last), 3)  # intro + summary, the last round's calls, its results
        self.assertIn("Earlier tool results (summary):\nget_findings()", last[0]["content"])
        self.assertIn("tools", model.requests[-1])  # round 3 of 4 may still read; the fake answers
        self.assertNotIn("tools", Agent(model, "fake").request([], last=True))  # the last round must answer
        logged = out.log  # type: ignore[attr-defined]  # set by run()
        self.assertEqual([line["round"] for line in logged], [1, 2, 3])
        self.assertTrue(all(line["context_bytes"] > 0 for line in logged))
        self.assertNotIn("Sehr geehrte", json.dumps(logged, ensure_ascii=False))  # no draft in the log

    def test_too_many_tool_calls_fall_back_to_the_template(self) -> None:
        ask = [tool_use("get_findings", {"check_id": SNAP.check_id}, n) for n in range(10)]
        with mock.patch.object(agent, "MAX_TOOL_CALLS", 2), mock.patch.object(agent, "MAX_ROUNDS", 10):
            out = run(scripted(*ask))
        self.assertEqual((out.source, out.reason), ("template", "tool_limit"))

    def test_no_answer_after_the_last_round_falls_back(self) -> None:
        ask = [tool_use("get_findings", {"check_id": SNAP.check_id}, n) for n in range(10)]
        out = run(scripted(*ask))
        self.assertEqual((out.source, out.reason), ("template", "round_limit"))

    def test_a_draft_that_costs_too_much_is_never_asked(self) -> None:
        create = scripted()
        out = Agent(create, "claude-opus-5-6", on_log=lambda _: None).draft(SNAP, "de")
        bound = Agent(create, "claude-opus-5-6").bound(Agent(create, "claude-opus-5-6").request([], last=False))
        self.assertGreater(bound, agent.MAX_USD_PER_DRAFT)
        self.assertEqual((out.source, out.reason, out.usd), ("template", "cost_limit", Decimal(0)))
        self.assertEqual(create.requests, [])

    def test_haiku_fits_the_per_draft_limit(self) -> None:
        a = Agent(scripted(), "claude-haiku-5-5")
        self.assertLess(a.bound(a.request([], last=False)), agent.MAX_USD_PER_DRAFT)

    def test_a_model_error_falls_back(self) -> None:
        def broken(**_: Any) -> Message:
            raise RuntimeError("down")

        self.assertEqual(run(broken).reason, "error:RuntimeError")

    def test_a_bad_draft_falls_back_with_the_reason(self) -> None:
        good = template_draft(SNAP, "de")
        cases = {
            "not_json": "{",
            "cites": json.dumps({"subject": good.subject, "body": good.body, "cited_rules": []}),
            "unreported_rule": json.dumps(
                {"subject": good.subject, "body": good.body + " Siehe auch BR-CO-15.", "cited_rules": ["BR-DE-15"]}
            ),
            "not_sie": json.dumps(
                {"subject": good.subject, "body": "Hallo, kannst du BR-DE-15 bitte fixen?", "cited_rules": ["BR-DE-15"]}
            ),
            "placeholder": json.dumps(
                {"subject": good.subject, "body": good.body + " {{iban}}", "cited_rules": ["BR-DE-15"]}
            ),
        }
        for reason, text in cases.items():
            with self.subTest(reason):
                out = run(scripted(answer(text)))
                self.assertEqual(out.source, "template")
                self.assertIn(reason, out.reason)
                self.assertEqual(out.draft, good)  # the user still gets a draft


class TemplateTest(unittest.TestCase):
    def test_the_template_passes_its_own_checks_for_every_broken_file(self) -> None:
        snapshots = agent.cases_snapshots(agent.CASES, 100)
        self.assertGreaterEqual(len(snapshots), 40)
        for snap in snapshots:
            for language in ("de", "en"):
                with self.subTest(snap.check_id, language=language):
                    self.assertEqual(check_draft(template_draft(snap, language), snap, language), [])  # type: ignore[arg-type]  # a literal

    def test_render_fills_values_and_marks_gaps(self) -> None:
        shown = render(template_draft(SNAP, "de"), SNAP, "de")
        self.assertIn("vom 04.04.2016", shown.body)
        self.assertNotIn("{{", shown.subject + shown.body)
        empty = Snapshot("x", (Problem("BR-DE-15", "business_rules", ("BT-10",), None),), dict.fromkeys(PLACEHOLDERS))
        shown = render(template_draft(empty, "de"), empty, "de")
        self.assertTrue(shown.body.endswith("[bitte ergänzen]"))
        self.assertIn("Ihre E-Rechnung. Bei", shown.body)  # no number, no date: no empty gap

    def test_mailto_has_no_address_and_keeps_the_text(self) -> None:
        draft = Draft("Betreff & mehr", "Zeile 1\nÄnderung", ("BR-DE-15",))
        link = urlsplit(mailto(draft))
        self.assertEqual((link.scheme, link.path), ("mailto", ""))
        self.assertEqual(parse_qs(link.query), {"subject": ["Betreff & mehr"], "body": ["Zeile 1\nÄnderung"]})

    def test_the_review_sheet_is_current(self) -> None:
        sheet = (ROOT / "docs" / "AGENT_REVIEW.md").read_text(encoding="utf-8")
        self.assertEqual(sheet, agent.review_sheet(agent.cases_snapshots(agent.CASES, 20)))
        self.assertEqual(sheet.count("- [ ] would send as-is"), 20)

    def test_trace_command(self) -> None:
        out = io.StringIO()
        self.assertEqual(agent.main(["trace", str(EXAMPLES / "result-invalid.json")], out=out), 0)
        self.assertIn("source: model (ready)", out.getvalue())
        self.assertIn("tool  get_rule_text", out.getvalue())


class ApiTest(Stack):
    def test_the_api_drafts_for_a_red_result(self) -> None:
        check_id = self.upload()
        self.worker.drain()
        for body, language in ((None, "de"), ({"language": "en"}, "en")):
            with self.subTest(language=language):
                response = self.client.post(f"/v1/checks/{check_id}/correction-request", json=body)
                self.assertEqual(response.status_code, 200, response.text)
                draft = response.json()
                self.assertEqual(
                    (draft["language"], draft["source"], draft["cited_rules"]), (language, "template", ["BR-DE-15"])
                )
                self.assertTrue(draft["mailto"].startswith("mailto:?subject="))
        events = [json.loads(line) for line in self.log.getvalue().splitlines()]
        drafted = [e for e in events if e["event"] == "correction_draft"]
        self.assertEqual(len(drafted), 2)
        self.assertNotIn("Sehr geehrte", self.log.getvalue())

    def test_the_answer_is_the_contract_example(self) -> None:
        check_id = self.upload()
        self.worker.drain()
        draft = self.client.post(f"/v1/checks/{check_id}/correction-request").json()
        expected = json.loads((EXAMPLES / "correction-draft.json").read_text(encoding="utf-8"))
        result = self.client.get(f"/v1/checks/{check_id}/result").json()
        outcome, shown = draft_for(check_id, result, "de")
        self.assertEqual(draft["body"], shown.body)
        self.assertEqual(set(draft), set(expected))
        self.assertEqual(draft["cited_rules"], expected["cited_rules"])

    def test_nothing_to_ask_not_ready_and_unknown(self) -> None:
        self.kosit.report = "01.01a-INVOICE_ubl-report.xml"
        valid = self.upload(VALID_FILE)
        self.worker.drain()
        response = self.client.post(f"/v1/checks/{valid}/correction-request")
        self.assertEqual((response.status_code, response.json()["code"]), (409, "nothing_to_ask"))
        expected = json.loads((EXAMPLES / "error-nothing-to-ask.json").read_text(encoding="utf-8"))
        self.assertEqual(response.json(), expected)
        waiting = self.upload()
        self.assertEqual(self.client.post(f"/v1/checks/{waiting}/correction-request").status_code, 409)
        self.assertEqual(
            self.client.post("/v1/checks/00000000-0000-4000-8000-000000000000/correction-request").status_code, 404
        )
        bad = self.client.post(f"/v1/checks/{valid}/correction-request", json={"language": "fr"})
        self.assertEqual((bad.status_code, bad.json()["code"]), (400, "unsupported_language"))
        example = json.loads((EXAMPLES / "error-unsupported-language.json").read_text(encoding="utf-8"))
        self.assertEqual(bad.json(), example)


if __name__ == "__main__":
    unittest.main()

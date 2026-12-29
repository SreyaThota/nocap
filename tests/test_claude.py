"""The Claude client (backend/nocap/claude.py). No test here talks to the real API.

1. The request: model from the caller, fixed system prompt marked for caching, the finding's prompt
   input only, structured output with our strict schema, effort low. Same finding → same bytes.
2. The answer: a good draft becomes `ready`; a cut-off, non-JSON or off-schema answer, or one the
   guards reject (nocap.guards), is asked for once more, then `unavailable`; a refusal or an API
   error → `unavailable` at once (no retry).
   Every call leaves one CallRecord with tokens, and never an error message (only its class name).
3. The real SDK, on a mock HTTP transport: 429 and 5xx are retried by the SDK (MAX_RETRIES), a 400 is
   not; the key goes in the header and nowhere else (not in the body, not in any log line, even at
   DEBUG); what reaches the wire is our request; one error costs at most ATTEMPTS × (MAX_RETRIES + 1)
   requests.
4. Switching on: no ANTHROPIC_API_KEY → ApiOff, and NoCap without a key never imports the SDK.
   With a key, NOCAP_MODEL picks the model (default claude-haiku-5-5).
5. End to end with a fake API: a real file's errors get ready explanations that fit the contract.
"""

import json
import os
import subprocess
import sys
import unittest
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

import anthropic  # noqa: E402
import httpx2  # noqa: E402
from anthropic.types import Message  # noqa: E402
from test_example_sources import REPORTS  # noqa: E402
from test_example_sources import SOURCES as KOSIT_SOURCES  # noqa: E402
from test_guards import GOOD as DRAFT  # noqa: E402
from test_guards import plain  # noqa: E402
from test_openapi import load_spec, validator_for  # noqa: E402

from nocap.claude import (  # noqa: E402
    ATTEMPTS,
    DEFAULT_MODEL,
    EFFORT,
    MAX_RETRIES,
    CallRecord,
    ClaudeExplainer,
)
from nocap.costs import log_call  # noqa: E402
from nocap.explanation import MAX_TEXT, Explanation, output_schema  # noqa: E402
from nocap.kosit import KositRun, parse_report  # noqa: E402
from nocap.prompt import PROMPT_VERSION, SYSTEM_PROMPT, prompt_input, user_message  # noqa: E402
from nocap.result import ApiOff, check_file, explainer_from_env  # noqa: E402
from nocap.written import ModelThenReference  # noqa: E402

PATH, REPORT = KOSIT_SOURCES["result-invalid-vat-relevant.json"]
REPORT_XML = (REPORTS / REPORT).read_bytes()
FINDING = next(f for f in parse_report(REPORT_XML).findings if f.severity == "error")

# A draft that passes the guards for FINDING (BR-S-02); see tests/test_guards.py.
TEXT = DRAFT["en"]
READY = Explanation.model_validate({"status": "ready", "source": "model", **DRAFT})
UNAVAILABLE = Explanation.unavailable()
USAGE = {"input_tokens": 250, "output_tokens": 700, "cache_read_input_tokens": 900, "cache_creation_input_tokens": 0}


def message(text: str, stop_reason: str = "end_turn") -> Message:
    return Message.model_validate(
        {
            "id": "msg_test",
            "type": "message",
            "role": "assistant",
            "model": DEFAULT_MODEL,
            "content": [{"type": "text", "text": text}],
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": USAGE,
        }
    )


GOOD = message(json.dumps(DRAFT))


class FakeMessages:
    """Answers from a script, in order; an exception in the script is raised instead."""

    def __init__(self, *script: Message | Exception) -> None:
        self.script = list(script)
        self.requests: list[dict[str, Any]] = []

    def create(self, **params: Any) -> Message:
        self.requests.append(params)
        answer = self.script.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def explainer(*script: Message | Exception) -> tuple[ClaudeExplainer, FakeMessages, list[CallRecord]]:
    fake, records = FakeMessages(*script), list[CallRecord]()
    return ClaudeExplainer(fake.create, model="test-model", on_call=records.append), fake, records


def status_error(cls: type[anthropic.APIStatusError], status: int) -> anthropic.APIStatusError:
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    return cls("secret detail from the request", response=httpx2.Response(status, request=request), body=None)


class RequestTest(unittest.TestCase):
    def test_request_shape(self) -> None:
        request = explainer()[0].request(FINDING)
        self.assertEqual(request["model"], "test-model")
        self.assertEqual(
            request["system"], [{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}]
        )
        self.assertEqual(request["messages"], [{"role": "user", "content": user_message(prompt_input(FINDING))}])
        self.assertEqual(
            request["output_config"], {"effort": EFFORT, "format": {"type": "json_schema", "schema": output_schema()}}
        )
        self.assertNotIn("thinking", request)  # Haiku 5.5 / Opus 5.5: depth via effort only
        self.assertNotIn("tool_choice", request)  # forced tool use is a 400 on the 5.5 models

    def test_same_finding_same_bytes(self) -> None:
        first, second = explainer()[0].request(FINDING), explainer()[0].request(FINDING)
        self.assertEqual(json.dumps(first, sort_keys=True), json.dumps(second, sort_keys=True))

    def test_room_for_the_longest_answer(self) -> None:
        # 6 texts at the limit, in JSON, must fit with room to spare (≈ 4 chars per token is generous
        # for English; German compounds are longer, so allow 2 chars per token).
        longest = len(
            json.dumps({**DRAFT, "de": dict.fromkeys(TEXT, "x" * MAX_TEXT), "en": dict.fromkeys(TEXT, "x" * MAX_TEXT)})
        )
        self.assertLess(longest / 2, explainer()[0].request(FINDING)["max_tokens"])


class AnswerTest(unittest.TestCase):
    def test_good_draft_is_ready(self) -> None:
        claude, fake, records = explainer(GOOD)
        self.assertEqual(claude.explain(FINDING), READY)
        self.assertEqual(len(fake.requests), 1)
        [record] = records
        self.assertEqual(
            record,
            CallRecord(
                model="test-model",
                prompt_version=PROMPT_VERSION,
                rule_id=FINDING.rule_id,
                attempt=1,
                outcome="ready",
                ms=record.ms,
                input_tokens=250,
                output_tokens=700,
                cache_read_tokens=900,
                cache_write_tokens=0,
            ),
        )
        self.assertGreaterEqual(record.ms, 0)

    def test_bad_answer_is_asked_once_more(self) -> None:
        bad_answers = {
            "not json": message("Sure! Here is the explanation."),
            "cut off": message(json.dumps(DRAFT)[:40], stop_reason="max_tokens"),
            "complete but cut off": message(json.dumps(DRAFT), stop_reason="max_tokens"),
            "extra field": message(json.dumps({**DRAFT, "valid": False})),
            "too long": message(json.dumps({**DRAFT, "en": {**DRAFT["en"], "what_to_do": "x" * (MAX_TEXT + 1)}})),
            "blank": message(json.dumps({**DRAFT, "de": {**DRAFT["de"], "what_is_wrong": "   "}})),
            "own status": message(json.dumps({**DRAFT, "status": "ready"})),
        }
        for name, bad in bad_answers.items():
            with self.subTest(name, then="good"):
                claude, fake, records = explainer(bad, GOOD)
                self.assertEqual(claude.explain(FINDING), READY)
                self.assertEqual([r.outcome for r in records], ["invalid_output", "ready"])
                self.assertEqual([r.attempt for r in records], [1, 2])
                self.assertEqual(fake.requests[0], fake.requests[1])  # the same question again
            with self.subTest(name, then="bad again"):
                claude, fake, records = explainer(bad, bad)
                self.assertEqual(claude.explain(FINDING), UNAVAILABLE)
                self.assertEqual(len(fake.requests), ATTEMPTS)

    def test_rejected_draft_is_asked_once_more(self) -> None:
        verdict = message(json.dumps({**DRAFT, "en": {**DRAFT["en"], "what_to_do": "The invoice is invalid."}}))
        claude, fake, records = explainer(verdict, GOOD)
        self.assertEqual(claude.explain(FINDING), READY)
        self.assertEqual([(r.outcome, r.rejected) for r in records], [("rejected", ("verdict:en",)), ("ready", ())])
        claude, fake, records = explainer(verdict, verdict)
        self.assertEqual(claude.explain(FINDING), UNAVAILABLE)
        self.assertEqual([r.outcome for r in records], ["rejected"] * ATTEMPTS)
        self.assertNotIn("invalid", repr(records))  # codes only, never the model's text

    def test_refusal_is_not_retried(self) -> None:
        claude, fake, records = explainer(message("", stop_reason="refusal"), GOOD)
        self.assertEqual(claude.explain(FINDING), UNAVAILABLE)
        self.assertEqual(len(fake.requests), 1)
        self.assertEqual(records[0].outcome, "refused")

    def test_api_errors_give_unavailable_at_once(self) -> None:
        request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
        errors = [
            status_error(anthropic.AuthenticationError, 401),
            status_error(anthropic.NotFoundError, 404),
            status_error(anthropic.RateLimitError, 429),  # the SDK already retried it
            status_error(anthropic.InternalServerError, 500),
            anthropic.APITimeoutError(request=request),
            anthropic.APIConnectionError(request=request),
        ]
        for error in errors:
            with self.subTest(type(error).__name__):
                claude, fake, records = explainer(error, GOOD)
                self.assertEqual(claude.explain(FINDING), UNAVAILABLE)
                self.assertEqual(len(fake.requests), 1)
                [record] = records
                self.assertEqual((record.outcome, record.error), ("api_error", type(error).__name__))
                self.assertIsNone(record.input_tokens)
                self.assertNotIn("secret", repr(record))  # never the message: it may echo the request


class Wire:
    """A mock HTTP transport: answers with a script of (status, body), records what was sent."""

    def __init__(self, *script: tuple[int, dict[str, Any]]) -> None:
        self.script = list(script)
        self.sent: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.sent.append(request)
        status, body = self.script.pop(0)
        # retry-after-ms 0: the SDK would otherwise wait its backoff, which slows the test for nothing
        return httpx2.Response(status, json=body, headers={"retry-after-ms": "0"})

    def claude(self, records: list[CallRecord] | None = None) -> ClaudeExplainer:
        client = httpx2.Client(transport=httpx2.MockTransport(self))
        claude = ClaudeExplainer.from_key("sk-test-key", model="test-model", http_client=client)
        if records is not None:
            claude._on_call = records.append  # noqa: SLF001 - the record hook for this test only
        return claude


OK = (200, GOOD.model_dump(mode="json"))
ERROR = {"type": "error", "error": {"type": "api_error", "message": "x"}}


class RealSdkTest(unittest.TestCase):
    def test_what_reaches_the_wire(self) -> None:
        wire = Wire(OK)
        claude = wire.claude()
        self.assertEqual(claude.explain(FINDING), READY)
        [sent] = wire.sent
        self.assertEqual(sent.url.path, "/v1/messages")
        self.assertEqual(sent.headers["x-api-key"], "sk-test-key")
        self.assertEqual(json.loads(sent.content), claude.request(FINDING))
        self.assertNotIn(b"sk-test-key", sent.content)

    def test_429_and_5xx_are_retried_by_the_sdk(self) -> None:
        wire = Wire((429, ERROR), (529, ERROR), OK)
        self.assertEqual(wire.claude().explain(FINDING), READY)
        self.assertEqual(len(wire.sent), MAX_RETRIES + 1)

    def test_retries_run_out(self) -> None:
        records: list[CallRecord] = []
        wire = Wire(*[(500, ERROR)] * (MAX_RETRIES + 1))
        self.assertEqual(wire.claude(records).explain(FINDING), UNAVAILABLE)
        self.assertEqual(len(wire.sent), MAX_RETRIES + 1)
        self.assertEqual([(r.outcome, r.error) for r in records], [("api_error", "InternalServerError")])

    def test_bad_request_is_not_retried(self) -> None:
        wire = Wire((400, ERROR), OK)
        self.assertEqual(wire.claude().explain(FINDING), UNAVAILABLE)
        self.assertEqual(len(wire.sent), 1)

    def test_worst_case_requests_per_error(self) -> None:
        # The cost ceiling of one error: each of ATTEMPTS answers may need the SDK's full retries.
        verdict = {**DRAFT, "en": {**DRAFT["en"], "what_to_do": "The invoice is invalid."}}
        rejected = (200, message(json.dumps(verdict)).model_dump(mode="json"))
        attempt = [(529, ERROR)] * MAX_RETRIES + [rejected]
        wire = Wire(*attempt * ATTEMPTS, OK)  # one good answer left over: it must never be asked for
        self.assertEqual(wire.claude().explain(FINDING), UNAVAILABLE)
        self.assertEqual(len(wire.sent), ATTEMPTS * (MAX_RETRIES + 1))
        self.assertEqual(len(wire.sent), 6)

    def test_the_key_is_in_no_log_line_even_at_debug(self) -> None:
        # Success, SDK retries, a rejected answer and a refused key: everything NoCap and the SDK log.
        verdict = {**DRAFT, "en": {**DRAFT["en"], "what_to_do": "The invoice is invalid."}}
        wire = Wire((500, ERROR), (200, message(json.dumps(verdict)).model_dump(mode="json")), OK, (401, ERROR))
        with self.assertLogs(level="DEBUG") as logs:  # the root logger: every library's lines too
            claude = wire.claude()
            claude._on_call = log_call  # noqa: SLF001 - the real cost log
            self.assertEqual(claude.explain(FINDING), READY)
            self.assertEqual(claude.explain(FINDING), UNAVAILABLE)
        self.assertEqual(len(wire.sent), 4)
        self.assertIn("nocap.calls", {r.name for r in logs.records})
        self.assertIn("anthropic._base_client", {r.name for r in logs.records})
        self.assertNotIn("sk-test-key", "\n".join(logs.output))
        self.assertNotIn("sk-test-key", repr([r.__dict__ for r in logs.records]))


class SwitchTest(unittest.TestCase):
    def test_no_key_means_api_off(self) -> None:
        for env in ({}, {"ANTHROPIC_API_KEY": ""}, {"ANTHROPIC_API_KEY": "  "}, {"NOCAP_MODEL": "claude-opus-5-5"}):
            with self.subTest(env=env):
                self.assertIsInstance(explainer_from_env(env), ApiOff)

    def test_key_turns_claude_on_with_the_model_from_env(self) -> None:
        cases = [
            ({}, DEFAULT_MODEL),
            ({"NOCAP_MODEL": " "}, DEFAULT_MODEL),
            ({"NOCAP_MODEL": "claude-opus-5-5"}, "claude-opus-5-5"),
        ]
        for extra, model in cases:
            with self.subTest(extra=extra):
                wrapped = explainer_from_env({"ANTHROPIC_API_KEY": "sk-test-key", "NOCAP_USD_PER_EUR": "1.07", **extra})
                assert isinstance(wrapped, ModelThenReference)  # model first, then the written fallback
                claude = wrapped.model
                assert isinstance(claude, ClaudeExplainer)
                self.assertEqual(claude.model, model)
        self.assertEqual(DEFAULT_MODEL, "claude-haiku-5-5")  # cheapest first: docs/DECISIONS.md 2026-11-29

    def test_without_a_key_the_sdk_is_never_loaded(self) -> None:
        code = (
            "import sys; from nocap.result import explainer_from_env, check_file; "
            "print(type(explainer_from_env({})).__name__, 'anthropic' in sys.modules)"
        )
        env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
        env["PYTHONPATH"] = str(ROOT / "backend")
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, check=True)
        self.assertEqual(out.stdout.split(), ["ApiOff", "False"])


class EndToEndTest(unittest.TestCase):
    def test_real_file_with_a_fake_api(self) -> None:
        validate = lambda xml: KositRun(report=parse_report(REPORT_XML), report_xml=REPORT_XML, report_html=b"")  # noqa: E731
        errors = [f for f in parse_report(REPORT_XML).findings if f.severity == "error"]
        # Each error gets a draft that fits it: one written for another rule would cite ids that
        # aren't in this finding's input, and the guards would (rightly) reject it.
        drafts = [plain(prompt_input(f)) for f in errors]
        claude, fake, records = explainer(*[message(d.model_dump_json()) for d in drafts])
        body = check_file(
            PATH.name, PATH.read_bytes(), checked_on=date(2026, 11, 30), validate=validate, explainer=claude
        ).body
        explained = [f["explanation"] for f in body["findings"] if f["explanation"] is not None]
        self.assertEqual(explained, [d.ready().model_dump(mode="json") for d in drafts])
        self.assertEqual([r.rule_id for r in records], [f.rule_id for f in errors])
        explanation_schema = validator_for(load_spec(), "/components/schemas/Explanation")
        for item in explained:
            explanation_schema.validate(item)
        self.assertEqual(body["validation"]["assessment"], "reject")  # the model never decides this


if __name__ == "__main__":
    unittest.main()

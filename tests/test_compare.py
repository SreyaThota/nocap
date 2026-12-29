"""nocap.providers, nocap.judge and nocap.compare: the Phase F model comparison, offline.

No real model is asked. Claude is a fake `create`; the local model is a fake OpenAI-style HTTP server
on 127.0.0.1 that this test starts and stops.
"""

import io
import json
import sys
import tempfile
import threading
import unittest
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

from test_claude import GOOD, FakeMessages, message  # noqa: E402

from nocap import compare  # noqa: E402
from nocap.compare import Key, agreement, kappa, percentile, read_sheet, sheet, summarize  # noqa: E402
from nocap.evaluation import load_references  # noqa: E402
from nocap.explanation import output_schema  # noqa: E402
from nocap.judge import ITEMS, JUDGE_SYSTEM, RUBRIC, parse_verdict  # noqa: E402
from nocap.prompt import SYSTEM_PROMPT, user_message  # noqa: E402
from nocap.providers import AnthropicProvider, OpenAICompatibleProvider, provider_from_spec  # noqa: E402

CASES = load_references()


class LocalServer(BaseHTTPRequestHandler):
    """Answers /v1/chat/completions like an OpenAI-compatible server; `reply` is set per test."""

    reply: dict[str, Any] = {}
    seen: list[dict[str, Any]] = []

    def do_POST(self) -> None:  # noqa: N802 - the http.server name
        length = int(self.headers["Content-Length"])
        LocalServer.seen.append({"path": self.path, "body": json.loads(self.rfile.read(length))})
        data = json.dumps(LocalServer.reply).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args: Any) -> None:
        pass


class ProviderTest(unittest.TestCase):
    def test_anthropic_sends_productions_request_shape(self) -> None:
        fake = FakeMessages(GOOD)
        provider = AnthropicProvider(fake.create, "claude-haiku-5-5")
        reply = provider.send(SYSTEM_PROMPT, "{}", output_schema(), 4096)
        self.assertEqual(reply.stop, "end")
        self.assertEqual((reply.input_tokens, reply.output_tokens, reply.cache_read_tokens), (250, 700, 900))
        [sent] = fake.requests
        self.assertEqual(sent["system"][0]["cache_control"], {"type": "ephemeral"})
        self.assertEqual(sent["output_config"]["effort"], "low")
        self.assertFalse(reply.fake)

    def test_anthropic_cut_and_refused(self) -> None:
        for stop, expected in (("max_tokens", "cut"), ("refusal", "refused"), ("model_context_window_exceeded", "cut")):
            with self.subTest(stop=stop):
                provider = AnthropicProvider(FakeMessages(message("{", stop_reason=stop)).create, "m")
                self.assertEqual(provider.send("s", "u", {}, 10).stop, expected)

    def test_local_model_over_http(self) -> None:
        server = HTTPServer(("127.0.0.1", 0), LocalServer)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        LocalServer.seen = []
        LocalServer.reply = {
            "choices": [{"message": {"content": '{"a": 1}'}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 1200, "completion_tokens": 300},
        }
        url = f"http://127.0.0.1:{server.server_port}/v1"
        provider = provider_from_spec("local:qwen3:8b", {"NOCAP_LOCAL_URL": url})
        assert isinstance(provider, OpenAICompatibleProvider)
        self.assertEqual(provider.model, "qwen3:8b")
        reply = provider.send("system text", "user text", {"type": "object"}, 512)
        self.assertEqual(
            (reply.stop, reply.text, reply.input_tokens, reply.output_tokens), ("end", '{"a": 1}', 1200, 300)
        )
        [request] = LocalServer.seen
        self.assertEqual(request["path"], "/v1/chat/completions")
        self.assertEqual(request["body"]["response_format"]["json_schema"]["strict"], True)
        self.assertEqual(request["body"]["messages"][0], {"role": "system", "content": "system text"})

        LocalServer.reply = {"choices": [{"message": {"content": "{"}, "finish_reason": "length"}]}
        self.assertEqual(provider.send("s", "u", {}, 5).stop, "cut")

    def test_local_model_not_running_is_an_error_not_a_crash(self) -> None:
        provider = OpenAICompatibleProvider("http://127.0.0.1:9/v1", "m", timeout_s=2)
        reply = provider.send("s", "u", {}, 5)
        self.assertEqual(reply.stop, "error")
        self.assertIsNotNone(reply.error)

    def test_specs(self) -> None:
        local = provider_from_spec("local:m", {})
        assert isinstance(local, OpenAICompatibleProvider)
        self.assertEqual(local.base_url, "http://127.0.0.1:11434/v1")
        for bad in ("anthropic", "nope:m", "anthropic:claude-haiku-5-5"):  # the last: no key
            with self.subTest(spec=bad), self.assertRaises(ValueError):
                provider_from_spec(bad, {})


class JudgeTest(unittest.TestCase):
    def test_verdict_must_have_all_four_booleans(self) -> None:
        good = json.dumps({**{i: True for i in ITEMS}, "note": "ok"})
        verdict = parse_verdict(good)
        assert verdict is not None
        self.assertTrue(verdict.passed)
        for bad in ("nope", "[]", json.dumps({"correct": True}), json.dumps({**{i: "yes" for i in ITEMS}})):
            with self.subTest(bad=bad):
                self.assertIsNone(parse_verdict(bad))

    def test_rubric_is_in_the_judge_prompt_and_the_eval_doc(self) -> None:
        self.assertIn(RUBRIC, JUDGE_SYSTEM)
        self.assertIn(RUBRIC, (ROOT / "docs" / "EVAL.md").read_text(encoding="utf-8"))


class RunTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name, "run.jsonl")

    def test_selftest_passes_offline(self) -> None:
        out = io.StringIO()
        self.assertEqual(compare.main(["selftest"], env={}, out=out), 0)
        self.assertIn("selftest passed", out.getvalue())
        self.assertIn("FAKE:", out.getvalue())

    def test_a_stopped_run_resumes_without_asking_twice(self) -> None:
        [reference] = compare.providers_for(["fake:reference"], {}, CASES)
        compare.run(CASES[:3], [reference], self.path, max_usd=None, prompts={"p": "s"})
        counting = CountingFake(reference)
        rows = compare.run(CASES[:5], [counting], self.path, max_usd=None, prompts={"p": "s"})
        self.assertEqual(counting.asked, 2)
        self.assertEqual(len(rows), 5)
        self.assertEqual(len(compare.read_rows(self.path)), 5)

    def test_claude_stops_before_the_spend_limit(self) -> None:
        provider = AnthropicProvider(FakeMessages(*[GOOD] * 10).create, "claude-haiku-5-5")
        user = user_message(CASES[0].input)
        bound = compare.request_bound(provider, SYSTEM_PROMPT, user, 4096, output_schema())
        with self.assertRaises(compare.CompareError) as stop:  # not even one request fits
            compare.run(CASES[:10], [provider], self.path, max_usd=bound / 2, prompts={"p": SYSTEM_PROMPT})
        self.assertIn("--max-usd", str(stop.exception))
        self.assertEqual(compare.read_rows(self.path), [])

    def test_real_costs_are_logged_and_stay_under_the_limit(self) -> None:
        provider = AnthropicProvider(FakeMessages(*[GOOD] * 10).create, "claude-haiku-5-5")
        user = user_message(CASES[0].input)
        limit = compare.request_bound(provider, SYSTEM_PROMPT, user, 4096, output_schema()) * 2
        rows = compare.run(CASES[:10], [provider], self.path, max_usd=limit, prompts={"p": SYSTEM_PROMPT})
        self.assertEqual(len(rows), 10)  # each answer cost far less than its bound
        self.assertTrue(all(Decimal(r["usd"]) > 0 for r in rows))
        self.assertLessEqual(compare.spent(rows), limit)

    def test_no_real_call_without_real_max_usd_and_key(self) -> None:
        cases = [
            (["run", "--models", "anthropic:claude-haiku-5-5", "x.jsonl"], {"ANTHROPIC_API_KEY": "k"}, "--real"),
            (
                ["run", "--real", "--models", "anthropic:claude-haiku-5-5", "x.jsonl"],
                {"ANTHROPIC_API_KEY": "k"},
                "--max-usd",
            ),
            (
                ["run", "--real", "--max-usd", "1", "--models", "anthropic:claude-haiku-5-5", "x.jsonl"],
                {},
                "ANTHROPIC_API_KEY",
            ),
            (["judge", str(ROOT / "docs" / "EVAL.md")], {"ANTHROPIC_API_KEY": "k"}, "--real"),
        ]
        for argv, env, word in cases:
            with self.subTest(argv=argv):
                err = io.StringIO()
                self.assertEqual(compare.main(argv, env=env, out=io.StringIO(), err=err), 2)
                self.assertIn(word, err.getvalue())
        self.assertNotIn("anthropic", vars(compare))


class RunDocTest(unittest.TestCase):
    def test_every_command_in_the_run_guide_parses(self) -> None:
        text = (ROOT / "docs" / "COMPARE_RUN.md").read_text(encoding="utf-8")
        lines = [ln.split("-m nocap.compare ", 1)[1] for ln in text.splitlines() if "-m nocap.compare " in ln]
        self.assertGreaterEqual(len(lines), 8)
        for line in lines:
            with self.subTest(line=line):
                args = compare.build_parser().parse_args(line.split())
                for spec in getattr(args, "models", "").split(",") + [getattr(args, "judge", "")]:
                    if spec:
                        self.assertIn(spec.split(":")[0], ("anthropic", "local", "fake"))
                if args.command in ("run", "judge") and "anthropic:" in (
                    getattr(args, "models", "") + getattr(args, "judge", "")
                ):
                    self.assertTrue(args.real and args.max_usd, line)


class CountingFake:
    def __init__(self, inner: Any) -> None:
        self.inner, self.asked = inner, 0
        self.kind, self.model, self.label = inner.kind, inner.model, inner.label

    def send(self, *args: Any) -> Any:
        self.asked += 1
        return self.inner.send(*args)


class ReportTest(unittest.TestCase):
    def test_percentile_is_nearest_rank(self) -> None:
        self.assertEqual(percentile([5, 1, 3, 2, 4], 50), 3)
        self.assertEqual(percentile(list(range(1, 21)), 95), 19)
        self.assertIsNone(percentile([], 50))

    def test_cache_share_and_cost(self) -> None:
        row = {"model": "m", "prompt": "p", "fake": False, "stop": "end", "failed": [], "ms": 10,
               "input_tokens": 100, "output_tokens": 50, "cache_read_tokens": 900, "cache_write_tokens": 0,
               "usd": "0.001"}  # fmt: skip
        [s] = summarize([row, {**row, "case": "b", "cache_read_tokens": 0, "cache_write_tokens": 900}])
        self.assertEqual(s["cache_read_share"], 0.45)
        self.assertEqual(s["usd"], "0.002")
        [unknown] = summarize([{**row, "usd": None}])
        self.assertIsNone(unknown["usd"])


class HandScoreTest(unittest.TestCase):
    def test_sheet_round_trip_and_agreement(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "run.jsonl")
            providers = compare.providers_for(["fake:reference", "fake:broken"], {}, CASES)
            rows = compare.run(CASES, providers, path, max_usd=None)
        text = sheet(CASES, rows)
        self.assertEqual(text.count("\n## A"), 20)
        self.assertNotIn("fake:reference |", text.split("<!--")[0])
        self.assertEqual(read_sheet(text), {})  # nothing scored yet
        # Score every answer "yes" except `clear` on the first one.
        filled = text.replace("- [ ] ", "- [x] ").replace("Scored:\n", "Scored: done\n")
        filled = filled.replace("- [x] clear", "- [ ] clear", 1)
        scores = read_sheet(filled)
        self.assertEqual(len(scores), 20)
        verdicts = [
            {"model": k.model, "prompt": k.prompt, "case": k.case, "verdict": {i: True for i in ITEMS}} for k in scores
        ]
        result = agreement(scores, verdicts)
        self.assertEqual(result["answers"], 20)
        self.assertEqual(result["clear"]["agree"], 19)
        self.assertEqual(result["correct"], {"agree": 20, "of": 20, "kappa": None})  # no variation: undefined

    def test_kappa(self) -> None:
        self.assertEqual(kappa([(True, True), (False, False)]), 1.0)
        self.assertAlmostEqual(kappa([(True, False), (False, True)]) or 0, -1.0)
        self.assertIsNone(kappa([]))
        self.assertIsInstance(Key("m", "p", "c"), Key)


if __name__ == "__main__":
    unittest.main()

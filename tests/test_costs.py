"""Cost and latency tracking (backend/nocap/costs.py, backend/nocap/cost_report.py). No real API call.

1. The price table: pinned to what Anthropic's pricing page said on PRICES_READ_ON (USD per MTok).
   Changing a price without the date (or the reverse) fails here.
2. One request's cost: fresh input, cache writes (5-minute price), cache reads and output, each at
   its own price; Haiku 5.5's higher row above 100k prompt tokens; unknown model or no usage → null,
   never a guess; a cache hit costs 0.
3. The log line: one JSON line per request or cache hit, ids and numbers only (no prompt, no answer,
   no error message). explainer_from_env wires it in; a failing explainer is logged by class name.
4. The report: finds the lines in any log, sums per model, latency p50/p95 of real requests only.
"""

import json
import logging
import os
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

import anthropic  # noqa: E402
from test_claude import (  # noqa: E402
    FINDING,
    GOOD,
    PATH,
    READY,
    REPORT_XML,  # noqa: E402
    FakeMessages,
    status_error,
)

from nocap.cache import ExplanationCache  # noqa: E402
from nocap.claude import CallRecord, ClaudeExplainer  # noqa: E402
from nocap.cost_report import call_lines, main, percentile, report, totals  # noqa: E402
from nocap.costs import PRICE_SOURCE, PRICES, PRICES_READ_ON, Price, call_line, cost_usd, log_call  # noqa: E402
from nocap.explanation import Explanation  # noqa: E402
from nocap.kosit import Finding, KositRun, parse_report  # noqa: E402
from nocap.result import check_file, explainer_from_env  # noqa: E402
from nocap.written import ModelThenReference  # noqa: E402

HAIKU, OPUS = "claude-haiku-5-5", "claude-opus-5-5"


def record(model: str = HAIKU, **changes: object) -> CallRecord:
    base = CallRecord(
        model=model,
        prompt_version="explain-v1",
        rule_id="BR-S-02",
        attempt=1,
        outcome="ready",
        ms=1200,
        input_tokens=250,
        output_tokens=700,
        cache_read_tokens=900,
        cache_write_tokens=0,
    )
    return replace(base, **changes)  # type: ignore[arg-type]  # each test passes a real CallRecord field


class PriceTableTest(unittest.TestCase):
    def test_pinned_to_the_page_on_its_date(self) -> None:
        # platform.claude.com/docs/en/about-claude/pricing, read 2026-11-30 and again 2026-12-29 (Opus 5.6
        # and Sonnet 5.6 added; the older rows unchanged): "All prices are in USD."
        D = Decimal
        self.assertEqual(PRICE_SOURCE, "https://platform.claude.com/docs/en/about-claude/pricing")
        self.assertEqual(PRICES_READ_ON, "2026-12-29")
        self.assertEqual(
            PRICES,
            {
                HAIKU: [
                    (100_000, Price(D("0.10"), D("0.125"), D("0.01"), D("0.50"))),
                    (None, Price(D("0.50"), D("0.625"), D("0.05"), D("2.50"))),
                ],
                OPUS: [(None, Price(D("4"), D("5"), D("0.20"), D("20")))],
                "claude-opus-5-6": [(None, Price(D("4"), D("5"), D("0.20"), D("20")))],
                "claude-sonnet-5-6": [(None, Price(D("2"), D("2.50"), D("0.10"), D("10")))],
            },
        )

    def test_default_model_has_a_price(self) -> None:
        from nocap.claude import DEFAULT_MODEL

        self.assertIn(DEFAULT_MODEL, PRICES)


class CostTest(unittest.TestCase):
    def test_each_token_kind_at_its_own_price(self) -> None:
        # Haiku: 250 × 0.10 + 900 × 0.01 + 700 × 0.50 = 384 USD per million requests like this.
        self.assertEqual(cost_usd(record()), Decimal("0.000384"))
        # Opus: 250 × 4 + 900 × 0.20 + 700 × 20 = 15180.
        self.assertEqual(cost_usd(record(OPUS)), Decimal("0.01518"))

    def test_cache_write_at_the_five_minute_price(self) -> None:
        first = record(cache_read_tokens=0, cache_write_tokens=900)  # 25 + 112.5 + 350
        self.assertEqual(cost_usd(first), Decimal("0.0004875"))

    def test_haiku_long_prompt_row_counts_all_prompt_tokens(self) -> None:
        at_limit = record(input_tokens=98_000, cache_write_tokens=1_100, cache_read_tokens=900, output_tokens=0)
        over = replace(at_limit, input_tokens=98_001)
        # 98000 × 0.10 + 1100 × 0.125 + 900 × 0.01 = 9946.5 ; over: 98001 × 0.50 + 1100 × 0.625 + 900 × 0.05
        self.assertEqual(cost_usd(at_limit), Decimal("0.0099465"))
        self.assertEqual(cost_usd(over), Decimal("0.049733"))

    def test_unknown_is_null_never_a_guess(self) -> None:
        self.assertIsNone(cost_usd(record("claude-some-new-model")))
        error = record(outcome="api_error", input_tokens=None, output_tokens=None, cache_read_tokens=None)
        self.assertIsNone(cost_usd(replace(error, cache_write_tokens=None, error="InternalServerError")))

    def test_cache_hit_costs_nothing(self) -> None:
        hit = record(attempt=0, outcome="cached", input_tokens=None, output_tokens=None, cache_read_tokens=None)
        self.assertEqual(cost_usd(replace(hit, cache_write_tokens=None)), Decimal(0))


class LineTest(unittest.TestCase):
    def test_ids_and_numbers_only(self) -> None:
        line = call_line(record(outcome="rejected", rejected=("verdict:en",)))
        self.assertEqual(
            set(line),
            {
                "event", "model", "prompt_version", "rule_id", "attempt", "outcome", "ms", "input_tokens",
                "output_tokens", "cache_read_tokens", "cache_write_tokens", "prompt_cache_hit", "cost_usd",
                "prices_read_on", "error", "rejected",
            },
        )  # fmt: skip
        self.assertEqual(line["event"], "claude_call")
        self.assertEqual(line["cost_usd"], "0.000384")
        self.assertTrue(line["prompt_cache_hit"])
        self.assertFalse(call_line(record(cache_read_tokens=0))["prompt_cache_hit"])
        self.assertEqual(line["rejected"], ["verdict:en"])
        self.assertEqual(line["prices_read_on"], PRICES_READ_ON)

    def test_one_json_line_per_record(self) -> None:
        with self.assertLogs("nocap.calls", level="INFO") as logs:
            log_call(record())
        self.assertEqual(len(logs.records), 1)
        message = logs.records[0].getMessage()
        self.assertNotIn("\n", message)
        self.assertEqual(json.loads(message), call_line(record()))


class WiringTest(unittest.TestCase):
    def test_every_request_and_every_cache_hit_is_recorded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            records: list[CallRecord] = []
            fake = FakeMessages(GOOD)
            cache = ExplanationCache(Path(tmp, "c.sqlite3"))
            claude = ClaudeExplainer(fake.create, model=HAIKU, cache=cache, on_call=records.append)
            self.assertEqual(claude.explain(FINDING), READY)
            self.assertEqual(claude.explain(FINDING), READY)
        self.assertEqual([(r.attempt, r.outcome) for r in records], [(1, "ready"), (0, "cached")])
        self.assertIsNone(records[1].input_tokens)

    def test_env_switch_logs_each_call(self) -> None:
        wrapped = explainer_from_env({"ANTHROPIC_API_KEY": "sk-test-key", "NOCAP_USD_PER_EUR": "1.07"})
        assert isinstance(wrapped, ModelThenReference)  # model first, then the written fallback
        claude = wrapped.model
        assert isinstance(claude, ClaudeExplainer)
        self.assertIs(claude._on_call, log_call)

    def test_a_failing_explainer_is_logged_by_class_name_only(self) -> None:
        class Broken:
            def explain(self, finding: Finding) -> Explanation:
                raise RuntimeError("secret detail from the request")

        validate = lambda xml: KositRun(report=parse_report(REPORT_XML), report_xml=REPORT_XML, report_html=b"")  # noqa: E731
        with self.assertLogs("nocap.result", level="WARNING") as logs:
            body = check_file(
                PATH.name, PATH.read_bytes(), checked_on=date(2026, 11, 30), validate=validate, explainer=Broken()
            ).body
        lines = [json.loads(r.getMessage()) for r in logs.records]
        self.assertEqual(lines[0], {"event": "explainer_failed", "rule_id": "BR-S-02", "error": "RuntimeError"})
        self.assertEqual(len(lines), 3)  # one per error
        self.assertNotIn("secret", "".join(logs.output))
        self.assertEqual(body["validation"]["assessment"], "reject")

    def test_api_error_line_has_no_message(self) -> None:
        fake = FakeMessages(status_error(anthropic.InternalServerError, 500))
        with self.assertLogs("nocap.calls", level="INFO") as logs:
            ClaudeExplainer(fake.create, model=HAIKU, on_call=log_call).explain(FINDING)
        line = json.loads(logs.records[0].getMessage())
        self.assertEqual((line["outcome"], line["error"], line["cost_usd"]), ("api_error", "InternalServerError", None))
        self.assertNotIn("secret", "".join(logs.output))


class ReportTest(unittest.TestCase):
    def lines(self) -> list[str]:
        calls = [
            record(ms=1000),
            record(ms=3000, cache_read_tokens=0, cache_write_tokens=900),
            record(ms=2000, outcome="rejected", rejected=("verdict:de",)),
            record(attempt=0, outcome="cached", ms=1, input_tokens=None, output_tokens=None, cache_read_tokens=None),
            record(OPUS, ms=5000),
            record("claude-some-new-model", ms=100),
        ]
        return ["2026-11-30 12:00:00 INFO nocap.calls " + json.dumps(call_line(c)) for c in calls] + [
            "2026-11-30 12:00:01 INFO nocap.result something else",
            '{"event": "explainer_failed", "rule_id": "X", "error": "E"}',
            "{not json",
        ]

    def test_finds_only_call_lines_behind_any_prefix(self) -> None:
        self.assertEqual(len(call_lines(self.lines())), 6)

    def test_sums_per_model(self) -> None:
        by_model = totals(call_lines(self.lines()))
        haiku = by_model[HAIKU]
        self.assertEqual((haiku.requests, haiku.cached), (3, 1))
        self.assertEqual(haiku.outcomes, {"ready": 2, "rejected": 1, "cached": 1})
        self.assertEqual((haiku.input_tokens, haiku.output_tokens), (750, 2100))
        self.assertEqual((haiku.cache_read_tokens, haiku.cache_write_tokens), (1800, 900))
        self.assertEqual(haiku.usd, Decimal("0.000384") * 2 + Decimal("0.0004875"))
        self.assertEqual(sorted(haiku.ms), [1000, 2000, 3000])  # the cache hit's 1 ms is not a request
        self.assertEqual(by_model[OPUS].usd, Decimal("0.01518"))
        self.assertEqual((by_model["claude-some-new-model"].unpriced, by_model["claude-some-new-model"].usd), (1, 0))

    def test_percentile_nearest_rank(self) -> None:
        self.assertEqual(percentile([3000, 1000, 2000], 50), 2000)
        self.assertEqual(percentile([3000, 1000, 2000], 95), 3000)
        self.assertEqual(percentile(list(range(1, 101)), 95), 95)
        self.assertEqual(percentile([7], 50), 7)

    def test_report_text(self) -> None:
        text = report(totals(call_lines(self.lines())))
        self.assertIn("claude-haiku-5-5\n  requests            3\n  from cache          1 explanations", text)
        self.assertIn("cost                0.001256 USD, 0 requests without a price", text)
        self.assertIn("latency p50 / p95   2000 / 3000 ms", text)
        self.assertIn("1 requests without a price", text)
        self.assertEqual(report({}), "No Claude calls in this log.")

    def test_main_reads_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp, "app.log")
            log.write_text("\n".join(self.lines()), encoding="utf-8")
            out = subprocess.run(
                [sys.executable, "-m", "nocap.cost_report", str(log)],
                capture_output=True,
                text=True,
                cwd=ROOT / "backend",
                env={**os.environ, "PYTHONPATH": str(ROOT / "backend")},
                check=True,
            )
        self.assertIn("claude-opus-5-5", out.stdout)
        self.assertEqual(main([]), 2)

    def test_report_never_loads_the_sdk(self) -> None:
        code = "import sys, nocap.cost_report, nocap.costs; print('anthropic' in sys.modules)"
        env = {**os.environ, "PYTHONPATH": str(ROOT / "backend")}
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, check=True)
        self.assertEqual(out.stdout.strip(), "False")


if __name__ == "__main__":
    logging.basicConfig()
    unittest.main()

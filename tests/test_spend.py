"""nocap.spend and its use in nocap.claude: the monthly cap and the 24-hour pause (P4-01).

No network: the Claude client gets the fake from tests/test_claude.py. The database budget runs on
SQLite through the same migrations Postgres gets.
"""

import sys
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

import anthropic  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from test_claude import FINDING, GOOD, READY, FakeMessages, message, status_error  # noqa: E402

from nocap.claude import MAX_RETRIES, MAX_TOKENS, CallRecord, ClaudeExplainer, request_body  # noqa: E402
from nocap.costs import cost_usd  # noqa: E402
from nocap.db import engine_for, upgrade  # noqa: E402
from nocap.explanation import Explanation  # noqa: E402
from nocap.prompt import prompt_input  # noqa: E402
from nocap.result import explainer_from_env  # noqa: E402
from nocap.spend import (  # noqa: E402
    DbBudget,
    DbPauses,
    MemoryBudget,
    MemoryPauses,
    SpendSettingsError,
    cap_usd_from_env,
    request_cost_bound,
)
from nocap.written import ModelThenReference  # noqa: E402

HAIKU = "claude-haiku-5-5"
JAN = datetime(2027, 1, 15, 12, tzinfo=UTC)


def bound(model: str = HAIKU) -> Decimal:
    value = request_cost_bound(
        request_body(prompt_input(FINDING), model), model, max_tokens=MAX_TOKENS, attempts=1 + MAX_RETRIES
    )
    assert value is not None
    return value


class Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


class CapSettingsTest(unittest.TestCase):
    def test_ten_euro_at_the_given_rate(self) -> None:
        self.assertEqual(cap_usd_from_env({"NOCAP_USD_PER_EUR": "1.07"}), Decimal("10.70"))
        self.assertEqual(cap_usd_from_env({"NOCAP_USD_PER_EUR": "1.07", "NOCAP_CLAUDE_CAP_EUR": "5"}), Decimal("5.35"))

    def test_no_rate_no_guess(self) -> None:
        for env in ({}, {"NOCAP_USD_PER_EUR": " "}, {"NOCAP_USD_PER_EUR": "abc"}, {"NOCAP_USD_PER_EUR": "107"}):
            with self.subTest(env=env), self.assertRaises(SpendSettingsError):
                cap_usd_from_env(env)
        with self.assertRaises(SpendSettingsError):
            cap_usd_from_env({"NOCAP_USD_PER_EUR": "1.07", "NOCAP_CLAUDE_CAP_EUR": "0"})

    def test_a_key_without_a_rate_never_turns_claude_on(self) -> None:
        with self.assertRaises(SpendSettingsError):
            explainer_from_env({"ANTHROPIC_API_KEY": "sk-test-key"})

    def test_a_key_always_comes_with_both_limits(self) -> None:
        wrapped = explainer_from_env({"ANTHROPIC_API_KEY": "sk-test-key", "NOCAP_USD_PER_EUR": "1.07"})
        assert isinstance(wrapped, ModelThenReference)
        claude = wrapped.model
        assert isinstance(claude, ClaudeExplainer)
        assert claude.budget is not None
        self.assertEqual(claude.budget.cap_usd, Decimal("10.70"))
        self.assertIsNotNone(claude.pauses)


class BoundTest(unittest.TestCase):
    def test_bound_covers_a_real_answer_and_every_retry(self) -> None:
        one = CallRecord(HAIKU, "v", FINDING.rule_id, 1, "ready", 0, 250, 700, 900, 0)
        cost = cost_usd(one)
        assert cost is not None
        self.assertGreater(bound(), 3 * cost)

    def test_no_price_no_bound(self) -> None:
        self.assertIsNone(request_cost_bound({}, "some-unpriced-model", max_tokens=10, attempts=1))


class MemoryBudgetTest(unittest.TestCase):
    def test_reserves_until_the_cap_then_refuses(self) -> None:
        budget = MemoryBudget(Decimal("1.00"), clock=Clock(JAN))
        first = budget.reserve(Decimal("0.60"))
        self.assertIsNotNone(first)
        self.assertIsNone(budget.reserve(Decimal("0.50")))  # 1.10 would pass the cap
        assert first is not None
        budget.settle(first, Decimal("0.10"))  # the answer cost far less than its bound
        self.assertEqual(budget.spent_usd(), Decimal("0.10"))
        self.assertIsNotNone(budget.reserve(Decimal("0.50")))

    def test_a_new_month_starts_at_zero(self) -> None:
        clock = Clock(JAN)
        budget = MemoryBudget(Decimal("1.00"), clock=clock)
        self.assertIsNotNone(budget.reserve(Decimal("1.00")))
        self.assertIsNone(budget.reserve(Decimal("0.01")))
        clock.now = datetime(2027, 2, 1, 0, 0, 1, tzinfo=UTC)
        self.assertIsNotNone(budget.reserve(Decimal("0.01")))


class DatabaseTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        url = f"sqlite:///{Path(tmp.name, 'db.sqlite3').as_posix()}"
        upgrade(url)
        engine = engine_for(url)
        self.addCleanup(engine.dispose)
        self.sessions = sessionmaker(engine, expire_on_commit=False)
        self.clock = Clock(JAN)

    def test_two_workers_share_one_cap(self) -> None:
        a = DbBudget(self.sessions, Decimal("1.00"), clock=self.clock)
        b = DbBudget(self.sessions, Decimal("1.00"), clock=self.clock)
        first = a.reserve(Decimal("0.70"))
        self.assertIsNotNone(first)
        self.assertIsNone(b.reserve(Decimal("0.40")))  # the other worker's reservation counts
        assert first is not None
        a.settle(first, Decimal("0.20"))
        self.assertEqual(b.spent_usd(), Decimal("0.20"))
        self.assertIsNotNone(b.reserve(Decimal("0.40")))

    def test_amounts_are_rounded_up_never_down(self) -> None:
        budget = DbBudget(self.sessions, Decimal("1"), clock=self.clock)
        budget.reserve(Decimal("0.0000001"))
        self.assertEqual(budget.spent_usd(), Decimal("0.000001"))

    def test_a_pause_lasts_24_hours(self) -> None:
        pauses = DbPauses(self.sessions, clock=self.clock)
        self.assertFalse(pauses.paused("key"))
        pauses.pause("key")
        pauses.pause("key")  # twice is fine
        self.assertTrue(pauses.paused("key"))
        self.assertFalse(pauses.paused("other"))
        self.clock.now = JAN + timedelta(hours=23, minutes=59)
        self.assertTrue(pauses.paused("key"))
        self.clock.now = JAN + timedelta(hours=24, seconds=1)
        self.assertFalse(pauses.paused("key"))


def explainer(
    *script: object, cap: str = "10", clock: Clock | None = None
) -> tuple[ClaudeExplainer, FakeMessages, list[CallRecord]]:
    fake, records = FakeMessages(*script), list[CallRecord]()  # type: ignore[arg-type]  # the script holds Messages and errors
    claude = ClaudeExplainer(
        fake.create,
        model=HAIKU,
        on_call=records.append,
        budget=MemoryBudget(Decimal(cap), clock=clock or Clock(JAN)),
        pauses=MemoryPauses(clock=clock or Clock(JAN)),
    )
    return claude, fake, records


class ClaudeWithLimitsTest(unittest.TestCase):
    def test_under_the_cap_the_real_cost_is_booked(self) -> None:
        claude, fake, records = explainer(GOOD)
        self.assertEqual(claude.explain(FINDING), READY)
        assert claude.budget is not None
        self.assertEqual(claude.budget.spent_usd(), cost_usd(records[0]))

    def test_at_the_cap_nothing_is_sent(self) -> None:
        claude, fake, records = explainer(GOOD, cap=str(bound() / 2))
        self.assertEqual(claude.explain(FINDING), Explanation.unavailable())
        self.assertEqual(fake.requests, [])
        self.assertEqual([r.outcome for r in records], ["capped"])
        self.assertEqual(cost_usd(records[0]), 0)

    def test_the_cap_holds_across_many_findings(self) -> None:
        # Room for one bound plus 2.5 real answers: three are sent, the fourth no longer fits.
        one = cost_usd(CallRecord(HAIKU, "v", FINDING.rule_id, 1, "ready", 0, 250, 700, 900, 0))
        assert one is not None
        cap = bound() + one * Decimal("2.5")
        claude, fake, records = explainer(*[GOOD] * 10, cap=str(cap))
        for _ in range(10):
            claude.explain(FINDING)
        assert claude.budget is not None
        self.assertEqual(len(fake.requests), 3)
        self.assertEqual([r.outcome for r in records][:4], ["ready", "ready", "ready", "capped"])
        self.assertEqual(claude.budget.spent_usd(), 3 * one)
        self.assertLessEqual(claude.budget.spent_usd(), cap)

    def test_a_failed_rule_is_paused_for_24_hours(self) -> None:
        clock = Clock(JAN)
        error = status_error(anthropic.InternalServerError, 500)
        claude, fake, records = explainer(error, GOOD, clock=clock)
        self.assertEqual(claude.explain(FINDING), Explanation.unavailable())
        self.assertEqual(claude.explain(FINDING), Explanation.unavailable())  # paused: not asked
        self.assertEqual(len(fake.requests), 1)
        self.assertEqual([r.outcome for r in records], ["api_error", "paused"])
        clock.now = JAN + timedelta(hours=25)
        self.assertEqual(claude.explain(FINDING), READY)
        self.assertEqual(len(fake.requests), 2)

    def test_an_error_books_its_bound_not_zero(self) -> None:
        claude, _, _ = explainer(status_error(anthropic.InternalServerError, 500))
        claude.explain(FINDING)
        assert claude.budget is not None
        self.assertGreater(claude.budget.spent_usd(), 0)

    def test_a_capped_rule_is_not_paused(self) -> None:
        clock = Clock(JAN)
        claude, fake, records = explainer(GOOD, cap=str(bound() / 2), clock=clock)
        claude.explain(FINDING)
        claude.budget = MemoryBudget(Decimal("10"), clock=clock)  # the next month, say
        self.assertEqual(claude.explain(FINDING), READY)
        self.assertEqual([r.outcome for r in records], ["capped", "ready"])

    def test_a_cut_off_answer_twice_pauses_the_rule(self) -> None:
        cut = message("{", stop_reason="max_tokens")
        claude, fake, records = explainer(cut, cut, GOOD)
        claude.explain(FINDING)
        claude.explain(FINDING)
        self.assertEqual([r.outcome for r in records], ["invalid_output", "invalid_output", "paused"])


if __name__ == "__main__":
    unittest.main()

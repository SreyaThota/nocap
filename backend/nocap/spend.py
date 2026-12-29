"""The two limits on what Claude can cost: a hard monthly cap, and a pause after a failed explanation.

Why both, and why here (in the worker, not only in the Anthropic Console):

- **Monthly cap** (decision 5, 27 Dec: "the Console limit AND a 10 EUR worker cap"). Before every
  request, the worker reserves that request's upper bound (request_cost_bound: the whole prompt
  priced as a cache write, the full MAX_TOKENS of output, every SDK retry). If the month's spend plus
  that bound would pass the cap, nothing is sent and the user sees the checked written text or
  KoSIT's own message. After the answer, the reservation is replaced by what the call really cost
  (nocap.costs). So the cap is never passed, even by requests in flight at the same time; the price
  is that the last few cents of the month go unused.
- **P4-01** (docs/DECISIONS.md, 10 Dec): when the model fails to explain a rule (after its retry),
  that rule is not asked again for 24 hours, keyed like the explanation cache (prompt, model, guards,
  rule input). Otherwise a rule the model can't explain is paid for on every upload that breaks it.

The cap is in EUR, Anthropic bills in USD, and no exchange rate is invented here:
NOCAP_USD_PER_EUR must be set with the key (cap_usd_from_env). A model with no price in
nocap.costs.PRICES can't be capped, so it is never asked (outcome "capped").

Two backends with the same methods: in memory (the command line, tests) and in Postgres (the
worker, nocap.db: tables claude_spend and explain_pauses), where several workers share one month.
Amounts are stored in micro-USD as integers, so no float rounds a cent away.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import ROUND_CEILING, Decimal, InvalidOperation
from typing import Any, Protocol

from sqlalchemy import CursorResult, delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from nocap.costs import MTOK, PRICES, prompt_token_bound

DEFAULT_CAP_EUR = Decimal("10")
PAUSE = timedelta(hours=24)
MICRO = Decimal(1_000_000)
Clock = Callable[[], datetime]


class SpendSettingsError(ValueError):
    """The cap can't be worked out from the settings, so the API must stay off."""


def cap_usd_from_env(env: Mapping[str, str]) -> Decimal:
    """NOCAP_CLAUDE_CAP_EUR (default 10) × NOCAP_USD_PER_EUR (required, e.g. the ECB reference rate)."""
    try:
        cap_eur = Decimal(env.get("NOCAP_CLAUDE_CAP_EUR", "").strip() or DEFAULT_CAP_EUR)
        rate_text = env.get("NOCAP_USD_PER_EUR", "").strip()
        if not rate_text:
            raise SpendSettingsError(
                "NOCAP_USD_PER_EUR is required with ANTHROPIC_API_KEY (USD for one EUR, e.g. 1.07):"
                " the monthly cap is in EUR and Anthropic bills in USD"
            )
        rate = Decimal(rate_text)
    except InvalidOperation as exc:
        raise SpendSettingsError("NOCAP_CLAUDE_CAP_EUR and NOCAP_USD_PER_EUR must be numbers") from exc
    if cap_eur <= 0 or not Decimal("0.5") <= rate <= Decimal("2"):
        raise SpendSettingsError("NOCAP_CLAUDE_CAP_EUR must be above 0 and NOCAP_USD_PER_EUR between 0.5 and 2")
    return cap_eur * rate


def request_cost_bound(body: Mapping[str, Any], model: str, *, max_tokens: int, attempts: int) -> Decimal | None:
    """Upper bound in USD for one request body and its SDK retries; None if the model has no price."""
    tiers = PRICES.get(model)
    if tiers is None:
        return None
    prompt = prompt_token_bound(body)
    price = next(p for limit, p in tiers if limit is None or prompt <= limit)
    worst = prompt * max(price.cache_write, price.input) + max_tokens * price.output
    return attempts * worst / MTOK


def month_of(moment: datetime) -> str:
    """The billing month, by UTC (Anthropic's Console counts in UTC)."""
    return moment.astimezone(UTC).strftime("%Y-%m")


def micro(usd: Decimal) -> int:
    """USD as whole micro-dollars, rounded up: a reservation never comes out smaller than the cost."""
    return int((usd * MICRO).to_integral_value(rounding=ROUND_CEILING))


def pause_key(cache_key: str) -> str:
    """The stored key: a hash of the explanation cache key, so the table holds no rule input."""
    return hashlib.sha256(f"pause:{cache_key}".encode()).hexdigest()


@dataclass(frozen=True)
class Reservation:
    month: str
    micro_usd: int


class Budget(Protocol):
    cap_usd: Decimal

    def reserve(self, usd: Decimal) -> Reservation | None: ...

    def settle(self, reservation: Reservation, actual_usd: Decimal) -> None: ...

    def spent_usd(self) -> Decimal: ...


class Pauses(Protocol):
    def paused(self, key: str) -> bool: ...

    def pause(self, key: str) -> None: ...


def _now() -> datetime:
    return datetime.now(UTC)


@dataclass
class MemoryBudget:
    """The cap for one process (the command line, tests). The worker uses DbBudget."""

    cap_usd: Decimal
    clock: Clock = _now
    _spent: dict[str, int] = field(default_factory=dict)

    def reserve(self, usd: Decimal) -> Reservation | None:
        month, amount = month_of(self.clock()), micro(usd)
        if self._spent.get(month, 0) + amount > micro(self.cap_usd):
            return None
        self._spent[month] = self._spent.get(month, 0) + amount
        return Reservation(month, amount)

    def settle(self, reservation: Reservation, actual_usd: Decimal) -> None:
        self._spent[reservation.month] += micro(actual_usd) - reservation.micro_usd

    def spent_usd(self) -> Decimal:
        return Decimal(self._spent.get(month_of(self.clock()), 0)) / MICRO


@dataclass
class MemoryPauses:
    clock: Clock = _now
    _until: dict[str, datetime] = field(default_factory=dict)

    def paused(self, key: str) -> bool:
        until = self._until.get(pause_key(key))
        return until is not None and until > self.clock()

    def pause(self, key: str) -> None:
        self._until[pause_key(key)] = self.clock() + PAUSE


@dataclass
class DbBudget:
    """The cap shared by every worker: one row per month in claude_spend, changed only atomically.

    reserve is one UPDATE whose WHERE says "and the cap still holds", so two workers can't both take
    the last cents: the database decides, row by row.
    """

    sessions: sessionmaker[Session]
    cap_usd: Decimal
    clock: Clock = _now

    def reserve(self, usd: Decimal) -> Reservation | None:
        from nocap.db import ClaudeSpendRow

        month, amount = month_of(self.clock()), micro(usd)
        self._ensure_row(month)
        take = (
            update(ClaudeSpendRow)
            .where(ClaudeSpendRow.month == month, ClaudeSpendRow.micro_usd + amount <= micro(self.cap_usd))
            .values(micro_usd=ClaudeSpendRow.micro_usd + amount)
        )
        with self.sessions.begin() as db:
            taken: CursorResult[Any] = db.execute(take)  # type: ignore[assignment]  # an UPDATE returns a CursorResult
            return Reservation(month, amount) if taken.rowcount == 1 else None

    def settle(self, reservation: Reservation, actual_usd: Decimal) -> None:
        from nocap.db import ClaudeSpendRow

        change = micro(actual_usd) - reservation.micro_usd
        with self.sessions.begin() as db:
            db.execute(
                update(ClaudeSpendRow)
                .where(ClaudeSpendRow.month == reservation.month)
                .values(micro_usd=ClaudeSpendRow.micro_usd + change)
            )

    def spent_usd(self) -> Decimal:
        from nocap.db import ClaudeSpendRow

        with self.sessions() as db:
            value = db.scalar(select(ClaudeSpendRow.micro_usd).where(ClaudeSpendRow.month == month_of(self.clock())))
        return Decimal(value or 0) / MICRO

    def _ensure_row(self, month: str) -> None:
        from nocap.db import ClaudeSpendRow

        with self.sessions() as db:
            if db.get(ClaudeSpendRow, month) is not None:
                return
        try:
            with self.sessions.begin() as db:
                db.add(ClaudeSpendRow(month=month, micro_usd=0))
        except IntegrityError:  # another worker created it first: fine
            pass


@dataclass
class DbPauses:
    sessions: sessionmaker[Session]
    clock: Clock = _now

    def paused(self, key: str) -> bool:
        from nocap.db import ExplainPauseRow

        with self.sessions() as db:
            until = db.scalar(select(ExplainPauseRow.until).where(ExplainPauseRow.key == pause_key(key)))
        return until is not None and until > self.clock()

    def pause(self, key: str) -> None:
        from nocap.db import ExplainPauseRow

        now = self.clock()
        try:
            with self.sessions.begin() as db:
                db.execute(delete(ExplainPauseRow).where(ExplainPauseRow.until <= now))
                db.execute(delete(ExplainPauseRow).where(ExplainPauseRow.key == pause_key(key)))
                db.add(ExplainPauseRow(key=pause_key(key), until=now + PAUSE))
        except IntegrityError:  # another worker paused the same rule at the same moment: fine
            pass

"""Cost and latency of every Claude request: one structured log line each, priced from a pinned table.

Why: "a few cents per explanation" is a guess until it is measured. Each request leaves one JSON line
(logger `nocap.calls`) with the model, tokens, whether the system prompt came from the prompt cache,
the time it took and what it cost. `make cost-report LOG=<file>` (nocap.cost_report) sums a log.

What a line holds: ids and numbers only. Never the prompt, the answer or an error message (an SDK
error message can echo the request); the error is its class name (nocap.claude.CallRecord).

Prices: USD per million tokens, copied by hand from Anthropic's pricing page (PRICE_SOURCE) on
PRICES_READ_ON. Anthropic bills in USD, so the log says USD; no exchange rate is invented here.
When the page changes, update the table and the date together (tests/test_costs.py pins both).
An unknown model gets cost null: we log what we know and never guess a price.

Explanations served by the explanation cache (nocap.cache) are logged too, as outcome "cached"
with no tokens and cost 0: that is how the report shows what the cache saved.

Where the lines go is the app's logging setup (Phase 4: stdout, collected by the host). Nothing
here writes files.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # only for types: the cost report must not load the SDK
    from nocap.claude import CallRecord

PRICE_SOURCE = "https://platform.claude.com/docs/en/about-claude/pricing"
PRICES_READ_ON = "2026-12-29"
MTOK = Decimal(1_000_000)

# The most a request can cost, known before it is sent (the eval's recording bound and the worker's
# monthly cap, nocap.spend). Not a measurement: every step rounds up. Tokens can't be counted
# without the API (the token-count endpoint needs a key), so:
# - prompt tokens ≤ UTF-8 bytes of the request body as JSON (a token is at least one byte; the JSON
#   adds keys, quotes and escapes on top), plus FRAMING_TOKENS for what Anthropic adds that we can't
#   see (message framing, the instructions for the output schema). That allowance is an assumption.
# - every prompt token is priced as a cache write, the dearest input price;
# - every request writes MAX_TOKENS of output, and every case uses all 1 + MAX_RETRIES requests
#   (record keeps the first answer, so production's second attempt never happens here).
FRAMING_TOKENS = 2_000


def prompt_token_bound(body: Mapping[str, Any]) -> int:
    return len(json.dumps(body, ensure_ascii=False).encode("utf-8")) + FRAMING_TOKENS


logger = logging.getLogger("nocap.calls")


@dataclass(frozen=True)
class Price:
    """USD per million tokens. Cache writes at the 5-minute price: nocap.claude uses `ephemeral`."""

    input: Decimal
    cache_write: Decimal
    cache_read: Decimal
    output: Decimal


def _usd(input: str, cache_write: str, cache_read: str, output: str) -> Price:
    return Price(Decimal(input), Decimal(cache_write), Decimal(cache_read), Decimal(output))


# model → [(prompt tokens up to and including, price)], the last bound None = no limit.
# Haiku 5.5 is priced by prompt length: input + cache reads + cache writes over 100,000 tokens pays
# the higher row for the whole request. Our prompts are ~1.2k tokens; the row is here to be correct.
PRICES: dict[str, list[tuple[int | None, Price]]] = {
    "claude-haiku-5-5": [
        (100_000, _usd("0.10", "0.125", "0.01", "0.50")),
        (None, _usd("0.50", "0.625", "0.05", "2.50")),
    ],
    "claude-opus-5-5": [(None, _usd("4", "5", "0.20", "20"))],
    # Phase F model comparison: the frontier model and the middle one (added 2026-12-29).
    "claude-opus-5-6": [(None, _usd("4", "5", "0.20", "20"))],
    "claude-sonnet-5-6": [(None, _usd("2", "2.50", "0.10", "10"))],
}


# Prompt caching only works above a per-model prompt length: a shorter prefix is sent without caching,
# with no error (both cache token counts 0). Copied by hand from CACHE_SOURCE ("Cache limitations")
# on CACHE_READ_ON; docs/AI.md compares it with the system prompt's size.
CACHE_SOURCE = "https://platform.claude.com/docs/en/build-with-claude/prompt-caching"
CACHE_READ_ON = "2026-12-29"
CACHE_MIN_TOKENS: dict[str, int] = {
    "claude-haiku-5-5": 512,
    "claude-opus-5-5": 512,
    "claude-opus-5-6": 512,
    "claude-sonnet-5-6": 512,
}


def cost_usd(record: CallRecord) -> Decimal | None:
    """What one request cost, or None when we can't know (unknown model, no usage on an error)."""
    if record.outcome in ("cached", "capped", "paused"):  # nothing was sent
        return Decimal(0)
    tiers = PRICES.get(record.model)
    tokens = (record.input_tokens, record.cache_write_tokens, record.cache_read_tokens, record.output_tokens)
    if tiers is None or any(t is None for t in tokens):
        return None
    fresh, written, read, out = (t or 0 for t in tokens)
    prompt = fresh + written + read
    price = next(p for limit, p in tiers if limit is None or prompt <= limit)
    total = fresh * price.input + written * price.cache_write + read * price.cache_read + out * price.output
    return total / MTOK


def call_line(record: CallRecord) -> dict[str, Any]:
    """The log line for one record: every field of the record, plus cache hit, cost and price date."""
    cost = cost_usd(record)
    return {
        "event": "claude_call",
        "model": record.model,
        "prompt_version": record.prompt_version,
        "rule_id": record.rule_id,
        "attempt": record.attempt,
        "outcome": record.outcome,
        "ms": record.ms,
        "input_tokens": record.input_tokens,
        "output_tokens": record.output_tokens,
        "cache_read_tokens": record.cache_read_tokens,
        "cache_write_tokens": record.cache_write_tokens,
        "prompt_cache_hit": bool(record.cache_read_tokens),
        # Exact, as a decimal string: rounding each line would make the report sum rounded numbers.
        "cost_usd": None if cost is None else f"{cost:f}",
        "prices_read_on": PRICES_READ_ON,
        "error": record.error,
        "rejected": list(record.rejected),
    }


def log_call(record: CallRecord) -> None:
    """The on_call hook for ClaudeExplainer: one JSON line per record."""
    logger.info(json.dumps(call_line(record), ensure_ascii=False, sort_keys=True))

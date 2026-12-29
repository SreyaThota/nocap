"""Sums the Claude cost lines (nocap.costs) in one or more log files: `make cost-report LOG=<file>`.

Reads any text log: a line counts if it contains a JSON object with "event": "claude_call", after
whatever prefix the log handler put in front (time, level, logger name). Everything else is skipped.

Per model: requests, explanations served from the cache, outcomes, tokens, USD (with how many
requests had no price, e.g. an error without usage or a model not in the price table), and latency
(median and 95th percentile of the requests; cache hits are not requests and are not counted there).

Standard library only. `--help` and usage errors as every nocap CLI (nocap.cli).
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from nocap.cli import Parser, missing_file, parse, refuse


@dataclass
class ModelTotals:
    requests: int = 0
    cached: int = 0
    outcomes: Counter[str] = field(default_factory=Counter)
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    usd: Decimal = Decimal(0)
    unpriced: int = 0
    ms: list[int] = field(default_factory=list)
    prices_read_on: set[str] = field(default_factory=set)


def call_lines(lines: Iterable[str]) -> list[dict[str, Any]]:
    found = []
    for line in lines:
        start = line.find("{")
        if start < 0:
            continue
        try:
            data = json.loads(line[start:])
        except ValueError:
            continue
        if isinstance(data, dict) and data.get("event") == "claude_call":
            found.append(data)
    return found


def totals(calls: Iterable[dict[str, Any]]) -> dict[str, ModelTotals]:
    by_model: dict[str, ModelTotals] = {}
    for call in calls:
        t = by_model.setdefault(str(call.get("model")), ModelTotals())
        t.outcomes[str(call.get("outcome"))] += 1
        if call.get("prices_read_on"):
            t.prices_read_on.add(str(call["prices_read_on"]))
        if call.get("outcome") == "cached":
            t.cached += 1
            continue
        if call.get("outcome") in ("capped", "paused"):  # nothing sent: counted in outcomes only
            continue
        t.requests += 1
        t.ms.append(int(call.get("ms") or 0))
        t.input_tokens += call.get("input_tokens") or 0
        t.output_tokens += call.get("output_tokens") or 0
        t.cache_read_tokens += call.get("cache_read_tokens") or 0
        t.cache_write_tokens += call.get("cache_write_tokens") or 0
        if call.get("cost_usd") is None:
            t.unpriced += 1
        else:
            t.usd += Decimal(call["cost_usd"])
    return by_model


def percentile(values: list[int], p: float) -> int:
    """Nearest-rank percentile: the smallest value with at least p % of values at or below it."""
    ordered = sorted(values)
    rank = max(1, -(-len(ordered) * p // 100))  # ceil without floats
    return ordered[int(rank) - 1]


def report(by_model: dict[str, ModelTotals]) -> str:
    if not by_model:
        return "No Claude calls in this log."
    out = []
    for model, t in sorted(by_model.items()):
        out.append(f"{model}")
        out.append(f"  requests            {t.requests}")
        out.append(f"  from cache          {t.cached} explanations, no request")
        out.append(f"  outcomes            {', '.join(f'{k} {v}' for k, v in sorted(t.outcomes.items()))}")
        out.append(f"  tokens in / out     {t.input_tokens} / {t.output_tokens}")
        out.append(f"  prompt cache r / w  {t.cache_read_tokens} / {t.cache_write_tokens}")
        out.append(f"  cost                {t.usd:.6f} USD, {t.unpriced} requests without a price")
        if t.ms:
            out.append(f"  latency p50 / p95   {percentile(t.ms, 50)} / {percentile(t.ms, 95)} ms")
        out.append(f"  prices read on      {', '.join(sorted(t.prices_read_on)) or 'unknown'}")
    return "\n".join(out)


def main(argv: list[str]) -> int:
    parser = Parser(
        "python -m nocap.cost_report",
        "Sum the Claude cost lines in one or more log files: requests, cache hits, tokens, USD, latency per model.",
    )
    parser.add_argument("logs", nargs="+", type=Path, metavar="LOG", help="a log file (any text log)")
    args = parse(parser, argv)
    if isinstance(args, int):
        return args
    if problem := missing_file(args.logs):
        return refuse(parser.prog, problem)
    calls: list[dict[str, Any]] = []
    for path in args.logs:
        with path.open(encoding="utf-8", errors="replace") as f:
            calls += call_lines(f)
    print(report(totals(calls)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

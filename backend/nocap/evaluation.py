"""The explanation eval: scores recorded model answers against hand-written references, offline.

What it measures, and why this way:

- The test set is data/eval/references.json: one case per distinct prompt input that the broken
  files (data/broken) and the official samples with tolerated errors produce (32 today). Each case
  holds the exact PromptInput, a reference explanation written from that input alone, and the words
  a correct what_is_wrong must contain. tests/test_evaluation.py proves the inputs are the ones
  KoSIT really produces (Docker), so the eval can't drift away from production.
- A recording (data/eval/recorded/*.json) is one model's first answer to every case, made with the
  same request production sends (nocap.claude.request_body) and saved raw, before any guard. Only
  `record` calls the API, by hand, with a key. Scoring never does, so CI scores without the API.
- Four checks per case, each a plain rule anyone can re-check by reading the answer:
  1. answered: a draft came back that fits the schema (not cut off, refused or broken JSON);
  2. guards: nocap.guards passes it (fixed legal sentence, no made-up ids, no verdict, both languages);
  3. who: who_should_fix_it equals the reference;
  4. grounded: what_is_wrong names what the rule is about, in both languages (case-insensitive;
     one word of each must_mention group).
  A case passes when all four pass. No similarity score: a number like "0.83 BLEU" can't be
  explained to a user, and a word list can.
- With no arguments it scores the references themselves (must be 32/32: proves references, checks
  and guards agree) and every recording in data/eval/recorded/. A recording made for another
  PROMPT_VERSION is reported and skipped: it says nothing about the prompt we ship now.

The model never decides validity here either: the eval only reads text the model wrote.
"""

from __future__ import annotations

import json
import os
import statistics
import sys
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from nocap.explanation import ExplanationDraft
from nocap.guards import check
from nocap.prompt import PROMPT_VERSION, PromptInput

EVAL_DIR = Path(__file__).resolve().parents[2] / "data" / "eval"
REFERENCES = EVAL_DIR / "references.json"
RECORDED = EVAL_DIR / "recorded"
LANGUAGES = ("de", "en")
CHECKS = {
    "answered": "answered (a draft that fits the schema came back)",
    "guards": "guards (fixed sentence, no made-up ids, no verdict, both languages)",
    "who": "who_should_fix_it = reference",
    "grounded": "grounded (what_is_wrong names the rule's subject, DE and EN)",
}


@dataclass(frozen=True)
class Case:
    id: str
    sources: tuple[str, ...]
    input: PromptInput
    reference: ExplanationDraft
    must_mention: Mapping[str, tuple[tuple[str, ...], ...]]


@dataclass(frozen=True)
class CaseScore:
    case_id: str
    failed: tuple[str, ...]  # "answered", "guards:verdict:de", "who:sender", "grounded:en:buyer reference"

    @property
    def passed(self) -> bool:
        return not self.failed

    def passed_check(self, name: str) -> bool:
        if "answered" in self.failed:
            return False
        return not any(f == name or f.startswith(f"{name}:") for f in self.failed)


@dataclass(frozen=True)
class Recording:
    model: str
    prompt_version: str
    recorded_on: str
    drafts: Mapping[str, ExplanationDraft | None]
    calls: tuple[Mapping[str, Any], ...]


class EvalError(Exception):
    """A references or recording file that can't be scored as it is."""


def prompt_input_from(data: Mapping[str, Any]) -> PromptInput:
    return PromptInput(
        rule_id=data["rule_id"],
        step=data["step"],
        category=data["category"],
        tolerated=data["tolerated"],
        business_terms=tuple(data["business_terms"]),
        rule_texts=tuple(data["rule_texts"]),
        kosit_message=data["kosit_message"],
    )


def load_references(path: Path = REFERENCES) -> list[Case]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [
        Case(
            id=c["id"],
            sources=tuple(c["sources"]),
            input=prompt_input_from(c["input"]),
            reference=ExplanationDraft.model_validate(c["reference"]),
            must_mention={lang: tuple(tuple(group) for group in c["must_mention"][lang]) for lang in LANGUAGES},
        )
        for c in data["cases"]
    ]


def score_case(case: Case, draft: ExplanationDraft | None) -> CaseScore:
    if draft is None:
        return CaseScore(case.id, ("answered",))
    failed = [f"guards:{reason}" for reason in check(draft, case.input)]
    if draft.who_should_fix_it != case.reference.who_should_fix_it:
        failed.append(f"who:{draft.who_should_fix_it}")
    for lang in LANGUAGES:
        text = getattr(draft, lang).what_is_wrong.lower()
        failed += [
            f"grounded:{lang}:{group[0]}"
            for group in case.must_mention[lang]
            if not any(term.lower() in text for term in group)
        ]
    return CaseScore(case.id, tuple(failed))


def score(cases: Iterable[Case], drafts: Mapping[str, ExplanationDraft | None]) -> list[CaseScore]:
    """One score per case; a case with no answer in `drafts` counts as not answered."""
    return [score_case(case, drafts.get(case.id)) for case in cases]


def load_recording(path: Path, cases: Iterable[Case]) -> Recording:
    data = json.loads(path.read_text(encoding="utf-8"))
    known = {case.id for case in cases}
    unknown = sorted(set(data["responses"]) - known)
    if unknown:
        raise EvalError(f"{path.name}: answers for cases that are not in the references: {', '.join(unknown)}")
    drafts: dict[str, ExplanationDraft | None] = {}
    for case_id, response in data["responses"].items():
        try:
            drafts[case_id] = None if response["draft"] is None else ExplanationDraft.model_validate(response["draft"])
        except ValidationError:
            drafts[case_id] = None
    return Recording(
        model=data["model"],
        prompt_version=data["prompt_version"],
        recorded_on=data["recorded_on"],
        drafts=drafts,
        calls=tuple(r["call"] for r in data["responses"].values() if r.get("call")),
    )


def report(title: str, scores: list[CaseScore], calls: Iterable[Mapping[str, Any]] = ()) -> str:
    """Markdown, ready to paste into docs/EVAL.md."""
    n = len(scores)
    lines = [f"### {title}", "", "| Check | Passed |", "|---|---|"]
    lines += [f"| {label} | {sum(s.passed_check(name) for s in scores)}/{n} |" for name, label in CHECKS.items()]
    lines.append(f"| **all four** | **{sum(s.passed for s in scores)}/{n}** |")
    calls = list(calls)
    if calls:
        costs = [c.get("cost_usd") for c in calls]
        usd = sum((Decimal(c) for c in costs if c is not None), Decimal(0))
        unpriced = sum(c is None for c in costs)
        ms = [c["ms"] for c in calls if c.get("ms") is not None]
        lines += ["", f"Requests: {len(calls)}, cost {usd:.6f} USD ({unpriced} without a price)"]
        if ms:
            lines[-1] += f", latency median {statistics.median(ms):.0f} ms, max {max(ms)} ms"
    failing = [s for s in scores if not s.passed]
    if failing:
        lines += ["", "Failed:"] + [f"- {s.case_id}: {', '.join(s.failed)}" for s in failing]
    return "\n".join(lines)


def self_check(cases: list[Case]) -> list[CaseScore]:
    """The references scored as if a model had written them. Anything but all-pass is a bug in a
    reference, a must_mention list or a guard, and is shown before any model is blamed."""
    return score(cases, {case.id: case.reference for case in cases})


def record(create: Callable[..., Any], model: str, cases: Iterable[Case], today: date | None = None) -> dict[str, Any]:
    """One request per case, exactly as production builds it; the first answer is kept raw.

    `create` is `anthropic.Anthropic(...).messages.create`, or a fake in tests. No retry on a bad
    answer (production retries once): the eval measures the first answer. The SDK still retries
    429/5xx itself, as in production.
    """
    import anthropic  # only here: scoring needs no SDK at all

    from nocap.claude import CallRecord, Outcome, parse_draft, request_body
    from nocap.costs import call_line

    responses: dict[str, Any] = {}
    for case in cases:
        started = time.monotonic()
        response: Any = None
        draft: ExplanationDraft | None = None
        error: str | None = None
        rejected: tuple[str, ...] = ()
        outcome: Outcome
        try:
            response = create(**request_body(case.input, model))
        except anthropic.AnthropicError as exc:
            outcome, error = "api_error", type(exc).__name__
        else:
            if response.stop_reason == "refusal":
                outcome = "refused"
            elif (draft := parse_draft(response)) is None:
                outcome = "invalid_output"
            else:
                rejected = check(draft, case.input)
                outcome = "rejected" if rejected else "ready"
        usage = response.usage if response is not None else None
        call = CallRecord(
            model=model,
            prompt_version=PROMPT_VERSION,
            rule_id=case.input.rule_id,
            attempt=1,
            outcome=outcome,
            ms=round((time.monotonic() - started) * 1000),
            input_tokens=usage.input_tokens if usage else None,
            output_tokens=usage.output_tokens if usage else None,
            cache_read_tokens=usage.cache_read_input_tokens if usage else None,
            cache_write_tokens=usage.cache_creation_input_tokens if usage else None,
            error=error,
            rejected=rejected,
        )
        responses[case.id] = {"draft": draft.model_dump() if draft else None, "call": call_line(call)}
    return {
        "model": model,
        "prompt_version": PROMPT_VERSION,
        "recorded_on": (today or date.today()).isoformat(),
        "responses": responses,
    }


# The most recording one model can cost, known before any key exists. Not a measurement: every
# step rounds up. Tokens can't be counted without the API (the token-count endpoint needs a key), so:
# - prompt tokens ≤ UTF-8 bytes of the request body as JSON (a token is at least one byte; the JSON
#   adds keys, quotes and escapes on top), plus FRAMING_TOKENS for what Anthropic adds that we can't
#   see (message framing, the instructions for the output schema). That allowance is an assumption.
# - every prompt token is priced as a cache write, the dearest input price;
# - every request writes MAX_TOKENS of output, and every case uses all 1 + MAX_RETRIES requests
#   (record keeps the first answer, so production's second attempt never happens here).
FRAMING_TOKENS = 2_000


def prompt_token_bound(body: Mapping[str, Any]) -> int:
    return len(json.dumps(body, ensure_ascii=False).encode("utf-8")) + FRAMING_TOKENS


def recording_cost_bound(cases: Iterable[Case], model: str) -> Decimal:
    """Upper bound in USD for `record` on these cases with this model. EvalError if it has no price."""
    from nocap.claude import MAX_RETRIES, MAX_TOKENS, CallRecord, request_body
    from nocap.costs import cost_usd

    total = Decimal(0)
    for case in cases:
        worst = CallRecord(
            model=model,
            prompt_version=PROMPT_VERSION,
            rule_id=case.input.rule_id,
            attempt=1,
            outcome="ready",
            ms=0,
            input_tokens=0,
            output_tokens=MAX_TOKENS,
            cache_read_tokens=0,
            cache_write_tokens=prompt_token_bound(request_body(case.input, model)),
        )
        cost = cost_usd(worst)
        if cost is None:
            raise EvalError(f"{model} has no price in nocap.costs.PRICES, so no bound can be given")
        total += (1 + MAX_RETRIES) * cost
    return total


def _score_files(paths: Iterable[Path], cases: list[Case]) -> list[str]:
    out = []
    for path in paths:
        rec = load_recording(path, cases)
        if rec.prompt_version != PROMPT_VERSION:
            out.append(
                f"### {path.name}\n\nSkipped: recorded for {rec.prompt_version}, the prompt is now"
                f" {PROMPT_VERSION}. Record again to get a number for this prompt."
            )
            continue
        title = f"{rec.model}, {rec.prompt_version}, recorded {rec.recorded_on} ({path.name})"
        out.append(report(title, score(cases, rec.drafts), rec.calls))
    return out


def main(argv: list[str], env: Mapping[str, str] = os.environ) -> int:
    cases = load_references()
    if argv[:1] == ["record"]:
        if len(argv) != 2:
            print("usage: python -m nocap.evaluation record OUT.json", file=sys.stderr)
            return 2
        key = env.get("ANTHROPIC_API_KEY", "").strip()
        if not key:
            print("record needs ANTHROPIC_API_KEY (it makes one paid request per case)", file=sys.stderr)
            return 2
        import anthropic

        from nocap.claude import DEFAULT_MODEL, MAX_RETRIES, TIMEOUT_S

        model = env.get("NOCAP_MODEL", "").strip() or DEFAULT_MODEL
        client = anthropic.Anthropic(api_key=key, timeout=TIMEOUT_S, max_retries=MAX_RETRIES)
        data = record(client.messages.create, model, cases)
        Path(argv[1]).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"recorded {len(cases)} answers from {model} to {argv[1]}")
        return 0
    try:
        if argv:
            print("\n\n".join(_score_files((Path(a) for a in argv), cases)))
            return 0
        own = self_check(cases)
        sections = [report("References scored as answers (self-check)", own)]
        sections += _score_files(sorted(RECORDED.glob("*.json")), cases)
    except EvalError as exc:
        print(exc, file=sys.stderr)
        return 1
    print("\n\n".join(sections))
    return 0 if all(s.passed for s in own) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

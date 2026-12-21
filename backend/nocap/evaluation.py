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
- `record OUT.json` never loses a paid answer: each answer is written to OUT.json.partial as it
  arrives, and the file becomes OUT.json only when every case is in. After a crash,
  `record --resume OUT.json` sends only the cases not yet in the .partial file (same model and
  PROMPT_VERSION only). A case recorded as an API error counts as recorded: the eval keeps the
  first answer, whatever it was. Nothing overwrites an existing recording.
- `record --max-usd N` (required with a key) is a hard spend stop: before each request it adds the
  upper bound of that request to what the recording has cost so far, and stops if that could pass N.
  The stop comes before the money; the .partial keeps what was paid and --resume continues.
- After `record` (finished, resumed or stopped by --max-usd) it prints one screen from the logged
  calls only (record_summary): outcomes, USD, cache tokens and "prompt cache: seen / not seen",
  so the first real run answers the cost and the caching question (docs/AI.md section 8) at once.
- `preview OUT.json` writes the exact request bodies `record` would send, without a key and without
  sending anything, so what goes to Anthropic can be read as bytes before anyone decides to send it.
  `preview --excerpt OUT.md` writes the short version kept in docs/REQUEST_PREVIEW.md.

The model never decides validity here either: the eval only reads text the model wrote.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from pydantic import ValidationError

from nocap import atomic
from nocap.cli import Parser, missing_file, missing_folder, parse, refuse
from nocap.explanation import ExplanationDraft
from nocap.guards import GUARDS_VERSION, check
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
    mode: str
    provenance: str
    guards_version: str


class EvalError(Exception):
    """A references or recording file that can't be scored as it is."""


class SpendLimit(EvalError):
    """`record` stopped before a request that could have taken the spend past --max-usd."""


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
        mode=data.get("mode", "recorded"),
        provenance=data.get("provenance", "legacy_recording"),
        guards_version=data.get("guards_version", "unknown"),
    )


def report(
    title: str,
    scores: list[CaseScore],
    calls: Iterable[Mapping[str, Any]] = (),
    *,
    mode: str = "recorded",
    provenance: str = "legacy_recording",
) -> str:
    """Human-readable score with an unmistakable mode label and aggregate metrics."""
    n = len(scores)
    mode_label = (
        "REAL API RUN"
        if mode == "real" and provenance == "anthropic_api"
        else f"FAKE/RECORDED — NOT A REAL-MODEL SCORE ({mode}; {provenance})"
    )
    lines = [f"### {title}", "", f"**Mode: {mode_label}.**", "", "| Check | Passed |", "|---|---|"]
    lines.insert(4, f"Cases scored: {n}")
    lines += [f"| {label} | {sum(s.passed_check(name) for s in scores)}/{n} |" for name, label in CHECKS.items()]
    lines.append(f"| **all four** | **{sum(s.passed for s in scores)}/{n}** |")
    passed = sum(s.passed for s in scores)
    lines.append(f"Pass rate: {passed}/{n} ({passed / n:.1%})" if n else "Pass rate: 0/0 (not available)")
    calls = list(calls)
    if calls:
        costs = [c.get("cost_usd") for c in calls]
        usd = sum((Decimal(c) for c in costs if c is not None), Decimal(0))
        unpriced = sum(c is None for c in costs)
        ms = [c["ms"] for c in calls if c.get("ms") is not None]
        input_tokens = sum(c.get("input_tokens") or 0 for c in calls)
        output_tokens = sum(c.get("output_tokens") or 0 for c in calls)
        cache_read = sum(c.get("cache_read_tokens") or 0 for c in calls)
        cache_write = sum(c.get("cache_write_tokens") or 0 for c in calls)
        lines += [
            "",
            f"Requests: {len(calls)}, tokens in/out {input_tokens:,}/{output_tokens:,},"
            f" cache read/write {cache_read:,}/{cache_write:,}",
            f"Cost: {usd:.6f} USD ({unpriced} without a price)",
        ]
        if ms:
            lines.append(f"Latency: median {statistics.median(ms):.0f} ms, max {max(ms)} ms")
    failing = [s for s in scores if not s.passed]
    if failing:
        lines += ["", "Failed:"] + [f"- {s.case_id}: {', '.join(s.failed)}" for s in failing]
    return "\n".join(lines)


def self_check(cases: list[Case]) -> list[CaseScore]:
    """The references scored as if a model had written them. Anything but all-pass is a bug in a
    reference, a must_mention list or a guard, and is shown before any model is blamed."""
    return score(cases, {case.id: case.reference for case in cases})


def record(
    create: Callable[..., Any],
    model: str,
    cases: Iterable[Case],
    today: date | None = None,
    *,
    resume: Mapping[str, Any] | None = None,
    save: Callable[[dict[str, Any]], None] | None = None,
    max_usd: Decimal | None = None,
    mode: Literal["fake", "real"] = "fake",
) -> dict[str, Any]:
    """One request per case, exactly as production builds it; the first answer is kept raw.

    `create` is `anthropic.Anthropic(...).messages.create`, or a fake in tests. No retry on a bad
    answer (production retries once): the eval measures the first answer. The SDK still retries
    429/5xx itself, as in production.

    `save` gets the whole recording so far after every answer, so a crash loses at most the request
    in flight. `resume` is such a saved recording: its cases are not sent again and its date is kept.
    EvalError if it was made for another model or prompt, or holds a case that is not in `cases`.

    `max_usd` is a hard spend stop for the whole recording, resumed answers included. Before each
    request: what the recording already cost (the logged cost_usd; a call with no price counts as
    its case's upper bound) plus the upper bound of the next case (case_cost_bound, every SDK retry
    included). If that could pass max_usd, SpendLimit, and nothing is sent: the stop always comes
    before the money, never after. What was paid is already in `save`; resume continues.
    """
    import anthropic  # only here: scoring needs no SDK at all

    from nocap.claude import CallRecord, Outcome, parse_draft, request_body
    from nocap.costs import call_line

    cases = list(cases)
    recorded_on = (today or date.today()).isoformat()
    responses: dict[str, Any] = {}
    if resume is not None:
        if (resume["model"], resume["prompt_version"]) != (model, PROMPT_VERSION):
            raise EvalError(
                f"cannot resume: recorded with {resume['model']} for {resume['prompt_version']},"
                f" now {model} for {PROMPT_VERSION}. Record to a new file."
            )
        if resume.get("mode", "recorded") != mode:
            raise EvalError(f"cannot resume: recording mode is {resume.get('mode', 'recorded')}, not {mode}")
        if resume.get("guards_version", GUARDS_VERSION) != GUARDS_VERSION:
            raise EvalError(
                f"cannot resume: recorded with guards {resume.get('guards_version')}, now {GUARDS_VERSION}."
                " Record to a new file."
            )
        prior_cap = resume.get("spend_cap_usd")
        if prior_cap is not None:
            prior_limit = Decimal(prior_cap)
            if max_usd is not None and max_usd > prior_limit:
                raise EvalError(f"cannot resume: --max-usd {max_usd} exceeds the original cap {prior_limit} USD")
            max_usd = prior_limit if max_usd is None else min(max_usd, prior_limit)
        unknown = sorted(set(resume["responses"]) - {case.id for case in cases})
        if unknown:
            raise EvalError(f"cannot resume: answers for cases that are not in the references: {', '.join(unknown)}")
        recorded_on = resume["recorded_on"]
        responses = dict(resume["responses"])

    def document() -> dict[str, Any]:
        ordered = {case.id: responses[case.id] for case in cases if case.id in responses}
        drafts = {
            case_id: None if response["draft"] is None else ExplanationDraft.model_validate(response["draft"])
            for case_id, response in ordered.items()
        }
        case_scores = score(cases, drafts)
        case_results = [
            {
                "case_id": result.case_id,
                "checks": {name: result.passed_check(name) for name in CHECKS},
                "passed": result.passed,
                "failed": list(result.failed),
            }
            for result in case_scores
            if result.case_id in ordered
        ]
        calls = [response["call"] for response in ordered.values() if response.get("call")]
        check_totals = {
            name: {"passed": sum(result.passed_check(name) for result in case_scores), "total": len(cases)}
            for name in CHECKS
        }
        all_passed = sum(result.passed for result in case_scores)
        costs = [call.get("cost_usd") for call in calls]
        latencies = [int(call["ms"]) for call in calls if call.get("ms") is not None]
        metrics = {
            "requests": len(calls),
            "input_tokens": sum(call.get("input_tokens") or 0 for call in calls),
            "output_tokens": sum(call.get("output_tokens") or 0 for call in calls),
            "cache_read_tokens": sum(call.get("cache_read_tokens") or 0 for call in calls),
            "cache_write_tokens": sum(call.get("cache_write_tokens") or 0 for call in calls),
            "cost_usd": f"{sum((Decimal(value) for value in costs if value is not None), Decimal(0)):f}",
            "unpriced_requests": sum(value is None for value in costs),
            "latency_median_ms": statistics.median(latencies) if latencies else None,
            "latency_max_ms": max(latencies) if latencies else None,
        }
        return {
            "mode": mode,
            "provenance": "anthropic_api" if mode == "real" else "fake_transport",
            "real_model_score": mode == "real",
            "model": model,
            "prompt_version": PROMPT_VERSION,
            "guards_version": GUARDS_VERSION,
            "recorded_on": recorded_on,
            "case_count": len(cases),
            "spend_cap_usd": None if max_usd is None else f"{max_usd:f}",
            "evaluation": {
                "case_count": len(cases),
                "cases_recorded": len(ordered),
                "checks": check_totals,
                "all_checks": {"passed": all_passed, "total": len(cases)},
                "pass_rate": all_passed / len(cases) if cases else 0,
                "case_results": case_results,
                "metrics": metrics,
            },
            "responses": ordered,
        }

    bounds = {case.id: case_cost_bound(case, model) for case in cases} if max_usd is not None else {}

    def spent() -> Decimal:
        logged = (((r.get("call") or {}).get("cost_usd"), case_id) for case_id, r in responses.items())
        return sum((Decimal(usd) if usd is not None else bounds[case_id] for usd, case_id in logged), Decimal(0))

    for case in cases:
        if case.id in responses:
            continue
        if max_usd is not None and (so_far := spent()) + bounds[case.id] > max_usd:
            raise SpendLimit(
                f"stopped before {case.id}: {so_far:.4f} USD spent, the next request could cost up to"
                f" {bounds[case.id]:.4f} USD, the limit is {max_usd} USD. {len(responses)} of {len(cases)}"
                " answers are kept."
            )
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
        if save is not None:
            save(document())
        if max_usd is not None and spent() >= max_usd and any(c.id not in responses for c in cases):
            raise SpendLimit(
                f"stopped after {case.id}: accumulated actual/estimated cost reached the {max_usd} USD cap."
                f" {len(responses)} of {len(cases)} answers are kept."
            )
    return document()


# Outcome → how the summary says it, in the order it says it.
OUTCOMES = {
    "ready": "ready",
    "rejected": "rejected by a guard",
    "invalid_output": "invalid output",
    "refused": "refused",
    "api_error": "API error",
}


def record_summary(data: Mapping[str, Any], cases_total: int, sent: int) -> str:
    """One screen after `record`, from the logged call lines of the recording and nothing else.

    USD is the sum of the logged cost_usd: an answer without one (an API error has no usage) is
    counted apart, never guessed. "prompt cache: seen" needs at least one cache token on a logged
    answer; 0 on every answer is "not seen" (docs/AI.md section 8 says what that means).
    """
    calls = [r["call"] for r in data["responses"].values() if r.get("call")]
    outcomes = Counter(c["outcome"] for c in calls)
    costs = [c.get("cost_usd") for c in calls]
    total = sum((Decimal(c) for c in costs if c is not None), Decimal(0))
    unpriced = sum(c is None for c in costs)
    written = sum(c.get("cache_write_tokens") or 0 for c in calls)
    read = sum(c.get("cache_read_tokens") or 0 for c in calls)
    reported = sum(c.get("cache_read_tokens") is not None for c in calls)
    reads = sum(bool(c.get("cache_read_tokens")) for c in calls)
    writes = sum(bool(c.get("cache_write_tokens")) for c in calls)
    mode = data.get("mode", "recorded")
    provenance = data.get("provenance", "legacy_recording")
    mode_label = (
        "REAL API RUN"
        if mode == "real" and provenance == "anthropic_api"
        else f"FAKE/RECORDED — NOT A REAL-MODEL SCORE ({mode}; {provenance})"
    )
    input_tokens = sum(c.get("input_tokens") or 0 for c in calls)
    output_tokens = sum(c.get("output_tokens") or 0 for c in calls)
    latencies = [int(c["ms"]) for c in calls if c.get("ms") is not None]
    if read:
        cache = f"seen (read on {reads} of {len(calls)} answers)"
    elif written:
        cache = f"seen (written on {writes} of {len(calls)} answers, never read)"
    elif reported:
        cache = f"not seen (0 cache tokens on all {reported} answers that report tokens; docs/AI.md section 8)"
    else:
        cache = "not seen (no answer reported tokens)"
    cost = f"cost: {total:.6f} USD logged"
    if unpriced:
        cost += f", {unpriced} {'answer' if unpriced == 1 else 'answers'} without a price (not counted)"
    lines = [
        f"mode: {mode_label}",
        f"run metadata: model {data['model']}; prompt {data.get('prompt_version', 'unknown')};"
        f" guards {data.get('guards_version', 'unknown')}; date {data.get('recorded_on', 'unknown')};"
        f" cases {len(data['responses'])}/{data.get('case_count', cases_total)}",
        f"{len(data['responses'])} of {cases_total} cases recorded with {data['model']} ({sent} requested in this run)",
        "outcomes: " + ", ".join(f"{label} {outcomes[k]}" for k, label in OUTCOMES.items()),
        cost,
        f"tokens in/out: {input_tokens:,}/{output_tokens:,}",
        f"cache tokens: {written:,} written, {read:,} read",
        f"prompt cache: {cache}",
    ]
    if latencies:
        lines.append(f"latency median/max: {statistics.median(latencies):.0f}/{max(latencies)} ms")
    evaluation_data = data.get("evaluation")
    if evaluation_data:
        passed, total = evaluation_data["all_checks"]["passed"], evaluation_data["all_checks"]["total"]
        if total:
            lines.append(f"all-check pass rate: {passed}/{total} ({passed / total:.1%})")
        else:
            lines.append("all-check pass rate: 0/0")
    cap = data.get("spend_cap_usd")
    if cap is not None and total_spend(data) >= Decimal(cap):
        lines.append(f"spend cap reached: {cap} USD; no further calls permitted")
    return "\n".join(lines)


def total_spend(data: Mapping[str, Any]) -> Decimal:
    """Sum known logged costs without inventing a value for unpriced calls."""
    return sum(
        (
            Decimal(call["cost_usd"])
            for response in data["responses"].values()
            if (call := response.get("call")) is not None and call.get("cost_usd") is not None
        ),
        Decimal(0),
    )


def write_json(path: Path, data: Mapping[str, Any]) -> None:
    """All or nothing: written next to `path`, then swapped in, so a crash mid-write can't leave
    half a JSON file where the paid answers were."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    atomic.replace(tmp, path)


def partial_path(out: Path) -> Path:
    """Where `record OUT.json` keeps its answers until every case is in. Not *.json, so scoring
    (which reads data/eval/recorded/*.json) never sees half a recording."""
    return out.with_name(out.name + ".partial")


# A business rule, a tolerated rule, and a schema error whose message is masked.
EXCERPT_CASES = ("BR-DE-3", "BR-CL-10-tolerated", "cvc-datatype-valid.1.2.1")


def preview(cases: Iterable[Case], model: str) -> dict[str, Any]:
    """The request bodies `record` would send, one per case, in the same order. Nothing is sent."""
    from nocap.claude import request_body

    return {
        "model": model,
        "prompt_version": PROMPT_VERSION,
        "requests": {case.id: request_body(case.input, model) for case in cases},
    }


def preview_excerpt(cases: list[Case], model: str, ids: Iterable[str] = EXCERPT_CASES) -> str:
    """Markdown: what every request shares (shown once), then the only part that differs per error,
    the user message, for a few cases. Raises EvalError if the requests share less than that."""
    requests = preview(cases, model)["requests"]
    shared = {k: v for k, v in next(iter(requests.values())).items() if k != "messages"}
    for case_id, body in requests.items():
        if {k: v for k, v in body.items() if k != "messages"} != shared:
            raise EvalError(f"{case_id}: the request differs outside the user message; the excerpt would hide it")
    system = shared["system"]
    shared["system"] = [{**block, "text": "(the system prompt, below)"} for block in system]
    lines = [
        "# What NoCap would send to Anthropic",
        "",
        "Generated from `backend/` by `python -m nocap.evaluation preview --excerpt ../docs/REQUEST_PREVIEW.md`;",
        "do not edit by hand (a test checks this file against the code). Nothing has been sent: no key is",
        f"set. `python -m nocap.evaluation preview OUT.json` writes all {len(requests)} eval requests in full.",
        "",
        "Every request is one validator error. All of them are the same except for the user message:",
        "the settings and the system prompt below are sent unchanged every time (a test checks that for",
        f"all {len(requests)} eval cases). Model shown: `{model}`, the default; `NOCAP_MODEL` can change it.",
        "",
        "## Settings, output schema and cache marker (every request)",
        "",
        "````json",
        json.dumps(shared, ensure_ascii=False, indent=2),
        "````",
        "",
        "## System prompt (every request, cached by Anthropic)",
        "",
        "````text",
        "\n\n".join(block["text"] for block in system),
        "````",
        "",
        "## User message (the only part that comes from an invoice)",
        "",
        "No value from the invoice is in it: rule texts come from the official configuration, and a",
        "schema message has every quoted part masked as `…`. Three of the eval cases, word for word:",
    ]
    for case_id in ids:
        (message,) = requests[case_id]["messages"]
        lines += ["", f"### {case_id}", "", "````json", message["content"], "````"]
    return "\n".join(lines) + "\n"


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


def case_cost_bound(case: Case, model: str) -> Decimal:
    """Upper bound in USD for one case in `record`, every SDK retry included. EvalError if no price."""
    from nocap.claude import MAX_RETRIES, MAX_TOKENS, CallRecord, request_body
    from nocap.costs import cost_usd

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
    return (1 + MAX_RETRIES) * cost


def recording_cost_bound(cases: Iterable[Case], model: str) -> Decimal:
    """Upper bound in USD for `record` on these cases with this model. EvalError if it has no price."""
    return sum((case_cost_bound(case, model) for case in cases), Decimal(0))


def estimate(cases: Iterable[Case], model: str) -> dict[str, Any]:
    """A no-network, conservative spend estimate for one full recording."""
    cases = list(cases)
    per_case = {case.id: f"{case_cost_bound(case, model):f}" for case in cases}
    return {
        "mode": "estimate",
        "provenance": "offline_upper_bound",
        "real_model_score": False,
        "network": False,
        "model": model,
        "prompt_version": PROMPT_VERSION,
        "guards_version": GUARDS_VERSION,
        "estimated_on": date.today().isoformat(),
        "case_count": len(cases),
        "per_case_max_usd": per_case,
        "cost_upper_bound_usd": f"{sum((Decimal(value) for value in per_case.values()), Decimal(0)):f}",
    }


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
        title = (
            f"{rec.model}, prompt {rec.prompt_version}, guards {rec.guards_version}, "
            f"recorded {rec.recorded_on}, {len(cases)} cases ({path.name})"
        )
        out.append(
            report(
                title,
                score(cases, rec.drafts),
                rec.calls,
                mode=rec.mode,
                provenance=rec.provenance,
            )
        )
    return out


PROG = "python -m nocap.evaluation"


def usd(text: str) -> Decimal:
    """argparse type for --max-usd: a positive amount like 0.30."""
    try:
        amount = Decimal(text)
    except ArithmeticError:
        amount = Decimal(0)
    if not amount.is_finite() or amount <= 0:
        raise argparse.ArgumentTypeError(f"not an amount in USD: {text!r}, expected e.g. 0.30")
    return amount


def _record_cli(argv: list[str], env: Mapping[str, str]) -> int:
    parser = Parser(
        f"{PROG} record",
        "Ask the model (NOCAP_MODEL, default Haiku 5.5) once per eval case and save its first answers."
        " Makes paid API requests: requires --real, --max-usd N, and ANTHROPIC_API_KEY."
        " Answers are saved as they arrive"
        " (OUT.json.partial); a finished recording is never overwritten. --max-usd is a hard stop:"
        " no request is sent that could take the whole recording past it.",
    )
    parser.add_argument("--resume", action="store_true", help="finish an interrupted recording of OUT.json")
    parser.add_argument("--real", action="store_true", help="explicitly authorize a real, paid Anthropic API run")
    parser.add_argument(
        "--max-usd", type=usd, metavar="N", help="required: stop before the recording could cost more than N USD"
    )
    parser.add_argument("out", type=Path, metavar="OUT.json", help="where the recording goes")
    args = parse(parser, argv)
    if isinstance(args, int):
        return args
    out: Path = args.out
    partial = partial_path(out)
    # Every refusal below protects answers that were already paid for.
    if problem := missing_folder(out):
        return refuse(parser.prog, problem)
    if out.exists():
        return refuse(parser.prog, f"{out} exists: a finished recording is never overwritten. Pick another name.")
    if args.resume and not partial.exists():
        return refuse(parser.prog, f"nothing to resume: {partial} does not exist")
    if not args.resume and partial.exists():
        return refuse(parser.prog, f"{partial} holds an interrupted recording: add --resume to finish it")
    if not args.real:
        return refuse(
            parser.prog,
            "real API mode requires explicit --real opt-in; use `estimate` for a no-network bound",
        )
    key = env.get("ANTHROPIC_API_KEY", "").strip()
    if not key:
        return refuse(parser.prog, "needs ANTHROPIC_API_KEY (it makes one paid request per case)")
    if args.max_usd is None:
        return refuse(
            parser.prog, "needs --max-usd N: the most this recording may cost, in USD (docs/EVAL.md has the bound)"
        )
    import anthropic

    from nocap.claude import DEFAULT_MODEL, MAX_RETRIES, TIMEOUT_S

    cases = load_references()
    model = env.get("NOCAP_MODEL", "").strip() or DEFAULT_MODEL
    previous = json.loads(partial.read_text(encoding="utf-8")) if args.resume else None
    before = len(previous["responses"]) if previous else 0
    client = anthropic.Anthropic(api_key=key, timeout=TIMEOUT_S, max_retries=MAX_RETRIES)
    try:
        data = record(
            client.messages.create,
            model,
            cases,
            resume=previous,
            save=lambda d: write_json(partial, d),
            max_usd=args.max_usd,
            mode="real",
        )
    except SpendLimit as exc:
        print(
            f"{exc} They are in {partial}; to go on: {PROG} record --real --resume --max-usd N {out}",
            file=sys.stderr,
        )
        if partial.exists():  # not when the very first request was already over the limit
            kept = json.loads(partial.read_text(encoding="utf-8"))
            print(record_summary(kept, len(cases), len(kept["responses"]) - before))
        return 1
    except EvalError as exc:
        print(exc, file=sys.stderr)
        return 1
    write_json(partial, data)  # also when nothing was left to send
    atomic.replace(partial, out)
    print(f"recorded {len(cases)} answers from {model} to {out}")
    print(record_summary(data, len(cases), len(data["responses"]) - before))
    return 0


def _preview_cli(argv: list[str], env: Mapping[str, str]) -> int:
    parser = Parser(
        f"{PROG} preview",
        "Write the exact request bodies `record` would send, without a key and without sending anything.",
    )
    parser.add_argument(
        "--excerpt", action="store_true", help="write the short Markdown kept in docs/REQUEST_PREVIEW.md"
    )
    parser.add_argument(
        "out", type=Path, metavar="OUT", help="where the preview goes (JSON, or Markdown with --excerpt)"
    )
    args = parse(parser, argv)
    if isinstance(args, int):
        return args
    if problem := missing_folder(args.out):
        return refuse(parser.prog, problem)
    from nocap.claude import DEFAULT_MODEL

    cases = load_references()
    model = env.get("NOCAP_MODEL", "").strip() or DEFAULT_MODEL
    if args.excerpt:
        try:
            text = preview_excerpt(cases, model)
        except EvalError as exc:
            print(exc, file=sys.stderr)
            return 1
    else:
        text = json.dumps(preview(cases, model), ensure_ascii=False, indent=2) + "\n"
    args.out.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote the {len(cases)} requests {model} would get to {args.out} (nothing was sent)")
    return 0


def _estimate_cli(argv: list[str], env: Mapping[str, str]) -> int:
    parser = Parser(
        f"{PROG} estimate",
        "Calculate the conservative maximum cost of a full eval recording without a key or network request.",
    )
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON")
    args = parse(parser, argv)
    if isinstance(args, int):
        return args
    from nocap.claude import DEFAULT_MODEL

    model = env.get("NOCAP_MODEL", "").strip() or DEFAULT_MODEL
    try:
        result = estimate(load_references(), model)
    except EvalError as exc:
        return refuse(parser.prog, str(exc))
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(
            "DRY RUN — NO NETWORK / NO API CALL\n"
            f"{result['case_count']} cases for {model}; conservative upper bound "
            f"{result['cost_upper_bound_usd']} USD (not a measured cost).\n"
            f"Prompt {result['prompt_version']}; guards {result['guards_version']}."
        )
    return 0


def main(argv: list[str], env: Mapping[str, str] = os.environ) -> int:
    if argv[:1] == ["record"]:
        return _record_cli(argv[1:], env)
    if argv[:1] == ["preview"]:
        return _preview_cli(argv[1:], env)
    if argv[:1] == ["estimate"]:
        return _estimate_cli(argv[1:], env)
    parser = Parser(
        PROG,
        "Score the eval offline, never calling the API. With no RECORDING: the references scored as"
        " answers (must be all passed) and every recording in data/eval/recorded/.",
        epilog=f"other commands (each has --help):\n  {PROG} record [--real] [--resume] --max-usd N OUT.json\n"
        f"  {PROG} preview [--excerpt] OUT\n  {PROG} estimate [--json]",
    )
    parser.add_argument("recordings", nargs="*", type=Path, metavar="RECORDING", help="score only these recordings")
    args = parse(parser, argv)
    if isinstance(args, int):
        return args
    if problem := missing_file(args.recordings):
        return refuse(parser.prog, problem)
    try:
        cases = load_references()
        if args.recordings:
            print("\n\n".join(_score_files(args.recordings, cases)))
            return 0
        own = self_check(cases)
        sections = [
            report(
                "References scored as answers (self-check)",
                own,
                mode="fake",
                provenance="reference_self_check",
            )
        ]
        sections += _score_files(sorted(RECORDED.glob("*.json")), cases)
    except EvalError as exc:
        print(exc, file=sys.stderr)
        return 1
    print("\n\n".join(sections))
    return 0 if all(s.passed for s in own) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

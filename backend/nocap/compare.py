"""Model comparison (Phase F): several models × two prompt versions on the 49 eval cases, scored
with the eval's four checks, an LLM judge, and later Sreya's own scores on 20 answers.

    python -m nocap.compare run [--real --max-usd N] --models SPEC,SPEC,... RUN.jsonl
    python -m nocap.compare judge [--real --max-usd N] --judge SPEC RUN.jsonl
    python -m nocap.compare report RUN.jsonl
    python -m nocap.compare sheet RUN.jsonl SHEET.md        (20 answers for Sreya to score by hand)
    python -m nocap.compare agreement RUN.jsonl SHEET.md    (judge vs Sreya, once the sheet is filled)
    python -m nocap.compare selftest                        (fake models only; what CI runs)

A SPEC is `anthropic:MODEL`, `local:MODEL` or `fake:NAME` (nocap.providers).

Spending: a spec that starts with `anthropic:` needs `--real`, `--max-usd` and ANTHROPIC_API_KEY
before any client is made, like `nocap.evaluation record`. Before each request the run adds that
request's upper bound (nocap.spend.request_cost_bound: every token at the dearest price, full output,
every SDK retry) to what it has logged so far and stops if that could pass --max-usd. Local and fake
models cost 0 here (a local model costs electricity, which nobody measures).

RUN.jsonl gets one line per answer as it arrives, so a stopped run resumes where it stopped (a line
already there is not asked again) and nothing paid for is lost. Each line: model, prompt, case,
stop reason, the four checks, tokens, cost (USD, from nocap.costs) and latency. The answer text is
kept too: the judge and the hand-score sheet need it. Answers are about rule texts; no invoice and
no invoice value is ever in the input (nocap.prompt).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any, TextIO

from pydantic import ValidationError

from nocap.cli import Parser, missing_file, missing_folder, parse, refuse
from nocap.costs import cost_usd
from nocap.evaluation import CHECKS, Case, load_references, score_case
from nocap.explanation import ExplanationDraft, output_schema
from nocap.judge import ITEMS, JUDGE_MAX_TOKENS, JUDGE_SCHEMA, JUDGE_SYSTEM, JUDGE_VERSION, judge_message, parse_verdict
from nocap.prompt import PROMPT_VERSION, SYSTEM_PROMPT, user_message
from nocap.providers import FakeProvider, Provider, Reply, provider_from_spec

# The two prompt versions compared. explain-v1 is what production sends. The terse one adds one
# paragraph asking for shorter text: fewer output tokens is the only cost lever left once the system
# prompt is cached, so the question is whether the checks and the judge hold when answers get shorter.
TERSE = """

## Length
Keep every text field to one or two short sentences. Say only what the reader needs to act."""
PROMPTS: dict[str, str] = {PROMPT_VERSION: SYSTEM_PROMPT, f"{PROMPT_VERSION}-terse": SYSTEM_PROMPT + TERSE}

MAX_TOKENS = 4096  # as production (nocap.claude.MAX_TOKENS)
SHEET_SIZE = 20
DEFAULT_MODELS = "anthropic:claude-opus-5-6,anthropic:claude-haiku-5-5,local:qwen3:8b"


class CompareError(Exception):
    """Something that stops a run before or while it spends money; the message says what."""


@dataclass(frozen=True)
class Key:
    model: str
    prompt: str
    case: str


def key_of(row: Mapping[str, Any]) -> Key:
    return Key(row["model"], row["prompt"], row["case"])


# ---- run ------------------------------------------------------------------------------------------


def parse_answer(reply: Reply) -> ExplanationDraft | None:
    if reply.stop != "end":
        return None
    try:
        return ExplanationDraft.model_validate(json.loads(reply.text))
    except (ValueError, ValidationError):
        return None


def reply_cost(model: str, reply: Reply, kind: str) -> Decimal | None:
    """USD for one reply: Claude from its token counts; local and fake are free here."""
    if kind != "anthropic":
        return Decimal(0)
    from nocap.claude import CallRecord

    record = CallRecord(
        model,
        "compare",
        "-",
        1,
        "ready" if reply.stop == "end" else "api_error",
        reply.ms,
        reply.input_tokens,
        reply.output_tokens,
        reply.cache_read_tokens,
        reply.cache_write_tokens,
    )
    return cost_usd(record)


def request_bound(provider: Provider, system: str, user: str, max_tokens: int, schema: Mapping[str, Any]) -> Decimal:
    if provider.kind != "anthropic":
        return Decimal(0)
    from nocap.claude import MAX_RETRIES
    from nocap.providers import AnthropicProvider
    from nocap.spend import request_cost_bound

    assert isinstance(provider, AnthropicProvider)
    bound = request_cost_bound(
        provider.body(system, user, schema, max_tokens), provider.model, max_tokens=max_tokens, attempts=1 + MAX_RETRIES
    )
    if bound is None:
        raise CompareError(f"{provider.model} has no price in nocap.costs: its cost could not be capped")
    return bound


def read_rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def spent(rows: Iterable[Mapping[str, Any]]) -> Decimal:
    """Logged spend; an answer without a known cost counts at its bound, never as free."""
    return sum((Decimal(r["usd"] if r["usd"] is not None else r["bound_usd"]) for r in rows), Decimal(0))


def run(
    cases: list[Case],
    providers: list[Provider],
    out: Path,
    *,
    max_usd: Decimal | None,
    prompts: Mapping[str, str] = PROMPTS,
    say: Callable[[str], None] = lambda _: None,
) -> list[dict[str, Any]]:
    rows = read_rows(out)
    done = {key_of(r) for r in rows}
    schema = output_schema()
    total = spent(rows)
    with out.open("a", encoding="utf-8", newline="\n") as file:
        for provider in providers:
            for prompt, system in prompts.items():
                for case in cases:
                    key = Key(provider.label, prompt, case.id)
                    if key in done:
                        continue
                    user = user_message(case.input)
                    bound = request_bound(provider, system, user, MAX_TOKENS, schema)
                    if max_usd is not None and total + bound > max_usd:
                        raise CompareError(
                            f"stopped before {key.model} {key.prompt} {key.case}: logged {total:.4f} USD + "
                            f"this request's bound {bound:.4f} USD would pass --max-usd {max_usd}. "
                            f"Run again with a higher --max-usd to resume; nothing is asked twice."
                        )
                    reply = provider.send(system, user, schema, MAX_TOKENS)
                    draft = parse_answer(reply)
                    usd = reply_cost(provider.model, reply, provider.kind)
                    row = {
                        "model": provider.label,
                        "kind": provider.kind,
                        "prompt": prompt,
                        "case": case.id,
                        "fake": reply.fake,
                        "stop": reply.stop,
                        "error": reply.error,
                        "failed": list(score_case(case, draft).failed),
                        "answer": draft.model_dump(mode="json") if draft else None,
                        "ms": reply.ms,
                        "input_tokens": reply.input_tokens,
                        "output_tokens": reply.output_tokens,
                        "cache_read_tokens": reply.cache_read_tokens,
                        "cache_write_tokens": reply.cache_write_tokens,
                        "usd": None if usd is None else str(usd),
                        "bound_usd": str(bound),
                    }
                    file.write(json.dumps(row, ensure_ascii=False) + "\n")
                    file.flush()
                    rows.append(row)
                    total += usd if usd is not None else bound
                    say(f"{key.model} {key.prompt} {key.case}: {'pass' if not row['failed'] else 'fail'}")
    return rows


# ---- judge ----------------------------------------------------------------------------------------


def judge_path(run_path: Path) -> Path:
    return run_path.with_name(run_path.stem + ".judge.jsonl")


def judge(
    cases: list[Case],
    rows: list[dict[str, Any]],
    judge_provider: Provider,
    out: Path,
    *,
    max_usd: Decimal | None,
) -> list[dict[str, Any]]:
    by_id = {c.id: c for c in cases}
    verdicts = read_rows(out)
    done = {key_of(v) for v in verdicts if v["judge"] == judge_provider.label}
    total = spent(verdicts)
    with out.open("a", encoding="utf-8", newline="\n") as file:
        for row in rows:
            if row["answer"] is None or key_of(row) in done:
                continue  # no answer: the checks already failed it, nothing to judge
            case = by_id[row["case"]]
            message = judge_message(case.input, case.reference, ExplanationDraft.model_validate(row["answer"]))
            bound = request_bound(judge_provider, JUDGE_SYSTEM, message, JUDGE_MAX_TOKENS, JUDGE_SCHEMA)
            if max_usd is not None and total + bound > max_usd:
                raise CompareError(f"judge stopped: {total:.4f} USD + bound {bound:.4f} would pass --max-usd {max_usd}")
            reply = judge_provider.send(JUDGE_SYSTEM, message, JUDGE_SCHEMA, JUDGE_MAX_TOKENS)
            verdict = parse_verdict(reply.text) if reply.stop == "end" else None
            usd = reply_cost(judge_provider.model, reply, judge_provider.kind)
            line = {
                "model": row["model"],
                "prompt": row["prompt"],
                "case": row["case"],
                "judge": judge_provider.label,
                "judge_version": JUDGE_VERSION,
                "fake": reply.fake,
                "verdict": verdict.as_dict() if verdict else None,
                "input_tokens": reply.input_tokens,
                "output_tokens": reply.output_tokens,
                "usd": None if usd is None else str(usd),
                "bound_usd": str(bound),
            }
            file.write(json.dumps(line, ensure_ascii=False) + "\n")
            file.flush()
            verdicts.append(line)
            total += usd if usd is not None else bound
    return verdicts


# ---- report ---------------------------------------------------------------------------------------


def percentile(values: list[int], p: float) -> int | None:
    """Nearest-rank percentile: a value that really occurred, no interpolation."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(p / 100 * len(ordered)) - 1)]


def summarize(rows: Iterable[Mapping[str, Any]], verdicts: Iterable[Mapping[str, Any]] = ()) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str], list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[(row["model"], row["prompt"])].append(row)
    judged: dict[tuple[str, str], list[Mapping[str, Any]]] = defaultdict(list)
    for v in verdicts:
        judged[(v["model"], v["prompt"])].append(v)
    out = []
    for (model, prompt), group in sorted(groups.items()):
        answered = [r for r in group if "answered" not in r["failed"]]
        checks = {
            name: sum(1 for r in answered if not any(f == name or f.startswith(f"{name}:") for f in r["failed"]))
            for name in CHECKS
            if name != "answered"
        }
        requests = [r for r in group if r["input_tokens"] is not None]
        prompt_tokens = sum(
            (r["input_tokens"] or 0) + (r["cache_read_tokens"] or 0) + (r["cache_write_tokens"] or 0) for r in requests
        )
        cached = sum(r["cache_read_tokens"] or 0 for r in requests)
        costs: list[str | None] = [r["usd"] for r in group]
        known = [Decimal(c) for c in costs if c is not None]
        total_usd = sum(known, Decimal(0))
        verdict_list = [v["verdict"] for v in judged[(model, prompt)] if v["verdict"] is not None]
        out.append(
            {
                "model": model,
                "prompt": prompt,
                "fake": any(r["fake"] for r in group),
                "cases": len(group),
                "answered": len(answered),
                **checks,
                "all_four": sum(1 for r in group if not r["failed"]),
                "judge_pass": sum(1 for v in verdict_list if all(v[i] for i in ITEMS)) if verdict_list else None,
                "judged": len(verdict_list),
                "input_tokens": sum(r["input_tokens"] or 0 for r in requests),
                "output_tokens": sum(r["output_tokens"] or 0 for r in requests),
                "cache_read_share": None if not prompt_tokens else round(cached / prompt_tokens, 3),
                "usd": None if len(known) < len(costs) else str(total_usd),
                "usd_per_case": None
                if len(known) < len(costs) or not group
                else str((total_usd / len(group)).quantize(Decimal("0.000001"))),
                "p50_ms": percentile([r["ms"] for r in group], 50),
                "p95_ms": percentile([r["ms"] for r in group], 95),
                "stops": dict(Counter(r["stop"] for r in group)),
            }
        )
    return out


def report_text(summary: Iterable[Mapping[str, Any]]) -> str:
    summary = list(summary)
    head = (
        "| Model | Prompt | answered | guards | who | grounded | all four | judge "
        "| in tok | out tok | cache read | USD | USD/case | p50 ms | p95 ms |"
    )
    lines = [head, "|" + "---|" * 15]
    for s in summary:
        n = s["cases"]
        judge_cell = "-" if s["judge_pass"] is None else f"{s['judge_pass']}/{s['judged']}"
        share = "-" if s["cache_read_share"] is None else f"{s['cache_read_share']:.0%}"
        lines.append(
            f"| {s['model']} | {s['prompt']} | {s['answered']}/{n} | {s['guards']}/{n} | {s['who']}/{n} | "
            f"{s['grounded']}/{n} | {s['all_four']}/{n} | {judge_cell} | {s['input_tokens']} | {s['output_tokens']} | "
            f"{share} | {s['usd'] or 'unknown'} | {s['usd_per_case'] or 'unknown'} | {s['p50_ms']} | {s['p95_ms']} |"
        )
    if any(s["fake"] for s in summary):
        lines += [
            "",
            "FAKE: rows marked fake come from nocap.providers.FakeProvider. They test the harness, not a model.",
        ]
    return "\n".join(lines)


# ---- hand scores ----------------------------------------------------------------------------------


def sheet_rows(rows: list[dict[str, Any]], size: int = SHEET_SIZE) -> list[dict[str, Any]]:
    """`size` answers, spread over every model and prompt, chosen by a hash (same run, same sheet)."""
    answered = [r for r in rows if r["answer"] is not None]
    by_group: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in sorted(
        answered, key=lambda r: hashlib.sha256(json.dumps([r["model"], r["prompt"], r["case"]]).encode()).hexdigest()
    ):
        by_group[(r["model"], r["prompt"])].append(r)
    picked: list[dict[str, Any]] = []
    while len(picked) < size and any(by_group.values()):
        for group in sorted(by_group):
            if by_group[group] and len(picked) < size:
                picked.append(by_group[group].pop(0))
    return picked


def sheet(cases: list[Case], rows: list[dict[str, Any]]) -> str:
    """A markdown sheet. The model's name is hidden (A1, A2, ...) so it can't sway the score."""
    by_id = {c.id: c for c in cases}
    lines = [
        "# Hand scores for the model comparison",
        "",
        "Score each answer against the rubric below: replace `[ ]` with `[x]` for yes, leave it for no.",
        "Then put `done` after `Scored:` at the end of the answer. Models are hidden on purpose.",
        "",
        "Rubric (" + JUDGE_VERSION + ", the same four questions the judge answers):",
        "",
    ]
    from nocap.judge import RUBRIC

    lines += [RUBRIC, ""]
    for n, row in enumerate(sheet_rows(rows), start=1):
        case = by_id[row["case"]]
        lines += [
            f"## A{n}",
            "",
            f"<!-- key: {row['model']} | {row['prompt']} | {row['case']} -->",
            "",
            "Input:",
            "",
            "```json",
            user_message(case.input),
            "```",
            "",
            "Answer:",
            "",
            "```json",
            json.dumps(row["answer"], ensure_ascii=False, indent=1),
            "```",
            "",
            *[f"- [ ] {item}" for item in ITEMS],
            "",
            "Scored:",
            "",
        ]
    return "\n".join(lines)


def read_sheet(text: str) -> dict[Key, dict[str, bool]]:
    """The scored answers on a filled sheet; an answer without `Scored: done` is left out."""
    scores: dict[Key, dict[str, bool]] = {}
    for block in text.split("\n## A")[1:]:
        key_line = next((ln for ln in block.splitlines() if ln.startswith("<!-- key: ")), None)
        if key_line is None or "Scored: done" not in block:
            continue
        model, prompt, case = (p.strip() for p in key_line[len("<!-- key: ") : -len(" -->")].split("|"))
        ticks: dict[str, bool] = {}
        for item in ITEMS:
            if f"- [x] {item}" in block or f"- [X] {item}" in block:
                ticks[item] = True
            elif f"- [ ] {item}" in block:
                ticks[item] = False
        if len(ticks) == len(ITEMS):
            scores[Key(model, prompt, case)] = ticks
    return scores


def kappa(pairs: list[tuple[bool, bool]]) -> float | None:
    """Cohen's kappa for two raters on yes/no; None when it is undefined (one rater never varies)."""
    n = len(pairs)
    if not n:
        return None
    observed = sum(a == b for a, b in pairs) / n
    yes_a = sum(a for a, _ in pairs) / n
    yes_b = sum(b for _, b in pairs) / n
    expected = yes_a * yes_b + (1 - yes_a) * (1 - yes_b)
    if expected == 1:
        return None
    return (observed - expected) / (1 - expected)


def agreement(scores: Mapping[Key, Mapping[str, bool]], verdicts: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    by_key = {key_of(v): v["verdict"] for v in verdicts if v["verdict"] is not None}
    both = [k for k in scores if k in by_key]
    result: dict[str, Any] = {"answers": len(both)}
    for item in ITEMS:
        pairs = [(scores[k][item], bool(by_key[k][item])) for k in both]
        agree = sum(a == b for a, b in pairs)
        k_value = kappa(pairs)
        result[item] = {"agree": agree, "of": len(pairs), "kappa": None if k_value is None else round(k_value, 2)}
    return result


# ---- CLI ------------------------------------------------------------------------------------------


def fake_answers(cases: Iterable[Case]) -> dict[str, str]:
    return {user_message(c.input): json.dumps(c.reference.model_dump(mode="json"), ensure_ascii=False) for c in cases}


def broken_answers(cases: list[Case]) -> dict[str, str]:
    """A second fake model that fails in known ways: every third case answers `who` wrongly, every
    fifth is not JSON. Tests use it to see failures counted; it is not a model."""
    answers = fake_answers(cases)
    for n, case in enumerate(cases):
        message = user_message(case.input)
        if n % 5 == 0:
            answers[message] = "not json"
        elif n % 3 == 0:
            data = json.loads(answers[message])
            data["who_should_fix_it"] = "recipient" if data["who_should_fix_it"] != "recipient" else "sender"
            answers[message] = json.dumps(data, ensure_ascii=False)
    return answers


def providers_for(specs: list[str], env: Mapping[str, str], cases: list[Case]) -> list[Provider]:
    out = []
    for spec in specs:
        answers = broken_answers(cases) if spec == "fake:broken" else fake_answers(cases)
        out.append(provider_from_spec(spec, env, fake_answers=answers))
    return out


def _money_gate(specs: list[str], args: argparse.Namespace, env: Mapping[str, str]) -> str | None:
    if not any(s.startswith("anthropic:") for s in specs):
        return None
    if not args.real:
        return "an anthropic: model costs money: add --real (and --max-usd) to say you mean it"
    if args.max_usd is None:
        return "--max-usd is required with an anthropic: model"
    if not env.get("ANTHROPIC_API_KEY", "").strip():
        return "ANTHROPIC_API_KEY is not set"
    return None


def build_parser() -> Parser:
    parser = Parser(
        "python -m nocap.compare",
        "Compare models and prompt versions on the 49 eval cases (docs/EVAL.md section 2). "
        "anthropic: models need --real, --max-usd and ANTHROPIC_API_KEY.",
        epilog=__doc__.split("\n\n")[1] if __doc__ else None,
    )
    sub = parser.add_subparsers(dest="command", required=True, parser_class=argparse.ArgumentParser)
    made = []
    p_run = sub.add_parser("run", allow_abbrev=False)
    p_run.add_argument("--models", default=DEFAULT_MODELS)
    p_judge = sub.add_parser("judge", allow_abbrev=False)
    p_judge.add_argument("--judge", default="anthropic:claude-opus-5-6")
    for p in (p_run, p_judge):
        p.add_argument("--real", action="store_true")
        p.add_argument("--max-usd", type=Decimal)
        p.add_argument("--cases", type=int, help="only the first N cases (a cheap trial run)")
        p.add_argument("file", type=Path)
        made.append(p)
    p_report = sub.add_parser("report", allow_abbrev=False)
    p_report.add_argument("file", type=Path)
    made.append(p_report)
    for name in ("sheet", "agreement"):
        p = sub.add_parser(name, allow_abbrev=False)
        p.add_argument("file", type=Path)
        p.add_argument("sheet", type=Path)
        made.append(p)
    made.append(sub.add_parser("selftest", allow_abbrev=False))
    for p in made:  # one plain line for a mistake, as every nocap tool (nocap.cli)
        p.error = parser.error  # type: ignore[method-assign]  # sub-parsers answer like the main one
    return parser


def main(
    argv: list[str], env: Mapping[str, str] = os.environ, out: TextIO = sys.stdout, err: TextIO = sys.stderr
) -> int:
    parser = build_parser()
    args = parse(parser, argv)
    if isinstance(args, int):
        return args
    if args.command == "run" and (problem := missing_folder(args.file)):
        return refuse(parser.prog, problem, err)
    if args.command in ("judge", "report", "sheet", "agreement") and (problem := missing_file([args.file])):
        return refuse(parser.prog, problem, err)
    if args.command == "sheet" and (problem := missing_folder(args.sheet)):
        return refuse(parser.prog, problem, err)
    if args.command == "agreement" and (problem := missing_file([args.sheet])):
        return refuse(parser.prog, problem, err)
    cases = load_references()
    try:
        if args.command in ("run", "judge"):
            cases = cases[: args.cases] if args.cases else cases
            specs = [s.strip() for s in (args.models if args.command == "run" else args.judge).split(",") if s.strip()]
            if problem := _money_gate(specs, args, env):
                return refuse(f"{parser.prog} {args.command}", problem, err)
            providers = providers_for(specs, env, cases)
            if args.command == "run":
                rows = run(cases, providers, args.file, max_usd=args.max_usd, say=lambda s: print(s, file=err))
                print(report_text(summarize(rows, read_rows(judge_path(args.file)))), file=out)
            else:
                rows = read_rows(args.file)
                verdicts = judge(cases, rows, providers[0], judge_path(args.file), max_usd=args.max_usd)
                print(report_text(summarize(rows, verdicts)), file=out)
        elif args.command == "report":
            print(report_text(summarize(read_rows(args.file), read_rows(judge_path(args.file)))), file=out)
        elif args.command == "sheet":
            args.sheet.write_text(sheet(cases, read_rows(args.file)), encoding="utf-8", newline="\n")
            print(f"wrote {SHEET_SIZE} answers to {args.sheet}", file=out)
        elif args.command == "agreement":
            scores = read_sheet(args.sheet.read_text(encoding="utf-8"))
            print(json.dumps(agreement(scores, read_rows(judge_path(args.file))), indent=1), file=out)
        else:
            return selftest(cases, out)
    except CompareError as exc:
        print(f"{parser.prog}: {exc}", file=err)
        return 1
    return 0


def selftest(cases: list[Case], out: TextIO) -> int:
    """Offline: two fake models and a fake judge through the whole pipeline. Fails if the reference
    model does not score every case, or the broken one is not caught."""
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp, "run.jsonl")
        providers = providers_for(["fake:reference", "fake:broken"], {}, cases)
        rows = run(cases, providers, path, max_usd=None)
        good = json.dumps({**{i: True for i in ITEMS}, "note": "fake judge"})
        # The fake judge says yes to everything: it tests the plumbing, and shows why a judge must be
        # checked against a person before anyone trusts it.
        fake_judge = FakeProvider({}, model="judge", default=good)
        verdicts = judge(cases, rows, fake_judge, judge_path(path), max_usd=None)
        summary = summarize(rows, verdicts)
    print(report_text(summary), file=out)
    by_model = {(s["model"], s["prompt"]): s for s in summary}
    n = len(cases)
    ok = all(by_model[("fake:reference", p)]["all_four"] == n for p in PROMPTS) and all(
        by_model[("fake:broken", p)]["all_four"] < n for p in PROMPTS
    )
    print("selftest " + ("passed" if ok else "FAILED"), file=out)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

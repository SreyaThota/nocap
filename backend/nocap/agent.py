"""The correction-request agent (Phase G): drafts the email that asks the sender for a corrected
e-invoice. NoCap sends nothing: the user reads, edits, copies or opens the draft in their own mail
program.

How it works
------------
The model gets four read-only tools over ONE finished check (a frozen snapshot of its stored result):

- get_findings: the errors KoSIT reported (rule id, step, business terms), no invoice values;
- get_rule_text: the official text of one of those rules;
- get_invoice_fields: which invoice facts exist, as placeholders like {{invoice_number}};
- get_sender: the seller, as the placeholder {{seller_name}}.

The model never sees an invoice value. It writes placeholders; the server fills them in after the
guards have passed (render). That keeps the rule of Phase B: no invoice content goes to the model.

Guardrails (all in this module, all tested):
- No tool can write or send: tools are pure functions of the snapshot. There is no send tool, no
  network or mail code here (tests/test_agent.py checks the imports and that the database is
  unchanged).
- MAX_TOOL_CALLS per draft, and a cost limit per draft (the worst case of the next request must fit,
  as nocap.spend counts it). Past either, the agent stops and the template draft is used.
- The draft may cite only rules KoSIT reported, and must cite every reported error. Any rule-like id
  in the text that KoSIT did not report fails the draft. German drafts use "Sie", never "du".
- History: only the latest tool round is sent in full. Earlier rounds are replaced by a one-line
  summary per tool call (summarize), so the context stays small however many rounds there are.
- Every model call logs its context size (bytes sent, input tokens), tool names, tokens, time and
  cost; never a prompt, an answer or a value (log line "agent_call").

When the model is off (no key), or its draft fails a guard, the template draft is used: the same
email built from the findings and official rule texts, no model at all. It says so (`source`).

The fake model (ScriptedModel) drives the same loop in tests and in `python -m nocap.agent`: it
calls the tools in a fixed order and answers with the template. It tests the loop, not a model.
"""

from __future__ import annotations

import json
import re
import sys
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal, TextIO
from urllib.parse import quote

from nocap import logs
from nocap.grounding import grounding
from nocap.prompt import mask_message

Language = Literal["de", "en"]
Source = Literal["model", "template"]

MAX_TOOL_CALLS = 8
MAX_ROUNDS = 4  # model calls per draft, the last one must be the answer
MAX_USD_PER_DRAFT = Decimal("0.05")
MAX_TOKENS = 2048
MAX_TOOL_OUTPUT = 1500  # characters; tool answers stay short
EFFORT = "low"
AGENT_VERSION = "agent-v1"

SCHEMA_ERROR = {
    "de": "Die Datei hat nicht den vorgeschriebenen XML-Aufbau (Schema-Prüfung).",
    "en": "The file does not have the required XML structure (schema check).",
}
PLACEHOLDERS = ("invoice_number", "issue_date", "seller_name", "buyer_name")
MISSING = {"de": "[bitte ergänzen]", "en": "[please add]"}
RULE_ID = re.compile(r"\b(?:BR|UBL|CII|PEPPOL)-[A-Z0-9-]*\d\b|\bcvc-[a-zA-Z0-9.-]+\b")
INFORMAL = re.compile(r"\b(du|dich|dir|dein|deine|deinen|deinem|deiner|euch|euer|eure)\b", re.IGNORECASE)


# ---- The snapshot: what the tools can read ---------------------------------------------------------


@dataclass(frozen=True)
class Problem:
    rule_id: str
    step: str
    business_terms: tuple[str, ...]
    message: str | None  # KoSIT's message, masked, only when the rule has no official text


@dataclass(frozen=True)
class Snapshot:
    check_id: str
    problems: tuple[Problem, ...]
    facts: Mapping[str, str | None]  # PLACEHOLDERS → the invoice's value; never sent to the model

    @property
    def rule_ids(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(p.rule_id for p in self.problems))


def snapshot_of(check_id: str, result: Mapping[str, Any]) -> Snapshot:
    """The parts of a stored result (contracts CheckResult) the agent may use: errors KoSIT did not
    tolerate, and four invoice facts for the placeholders."""
    problems = tuple(
        Problem(
            rule_id=f["rule_id"],
            step=f["step"],
            business_terms=tuple(f.get("business_terms") or ()),
            message=None if grounding(f["rule_id"]) else mask_message(f.get("kosit_message") or ""),
        )
        for f in result.get("findings") or ()
        if f.get("severity") == "error" and not f.get("tolerated")
    )
    invoice = result.get("invoice") or {}
    facts = {
        "invoice_number": invoice.get("number"),
        "issue_date": invoice.get("issue_date"),
        "seller_name": invoice.get("seller_name"),
        "buyer_name": invoice.get("buyer_name"),
    }
    return Snapshot(check_id, problems, facts)


# ---- Tools: read-only, short answers ---------------------------------------------------------------

ID_INPUT = {"type": "object", "properties": {"check_id": {"type": "string"}}, "required": ["check_id"]}
TOOLS: list[dict[str, Any]] = [
    {
        "name": "get_findings",
        "description": "The errors the official validator (KoSIT) reported for this check: rule id, step "
        "and the EN 16931 business terms. No invoice values.",
        "input_schema": ID_INPUT,
    },
    {
        "name": "get_rule_text",
        "description": "The official text of one rule KoSIT reported for this check.",
        "input_schema": {"type": "object", "properties": {"rule_id": {"type": "string"}}, "required": ["rule_id"]},
    },
    {
        "name": "get_invoice_fields",
        "description": "Which invoice facts are known, as placeholders to write into the email, "
        "e.g. {{invoice_number}}. The server fills them in; you never see the values.",
        "input_schema": ID_INPUT,
    },
    {
        "name": "get_sender",
        "description": "Who sent the invoice, as a placeholder for the email.",
        "input_schema": ID_INPUT,
    },
]
TOOL_NAMES = tuple(t["name"] for t in TOOLS)


def run_tool(snapshot: Snapshot, name: str, data: Mapping[str, Any]) -> str:
    """A tool's answer as short JSON text. Unknown tools and other checks get an error, not data."""
    if name not in TOOL_NAMES:
        return _short({"error": f"no tool {name}"})
    if name != "get_rule_text" and data.get("check_id") != snapshot.check_id:
        return _short({"error": "only this check can be read"})
    if name == "get_findings":
        return _short(
            {
                "errors": [
                    {"rule_id": p.rule_id, "step": p.step, "business_terms": list(p.business_terms)}
                    for p in snapshot.problems
                ]
            }
        )
    if name == "get_rule_text":
        rule_id = str(data.get("rule_id", ""))
        if rule_id not in snapshot.rule_ids:
            return _short({"error": f"{rule_id} was not reported for this check"})
        return _short({"rule_id": rule_id, "text": rule_text(snapshot, rule_id)})
    if name == "get_invoice_fields":
        return _short({k: "{{" + k + "}}" for k in PLACEHOLDERS if k != "seller_name" and snapshot.facts.get(k)})
    return _short({"sender": "{{seller_name}}" if snapshot.facts.get("seller_name") else None})


def rule_text(snapshot: Snapshot, rule_id: str) -> str:
    found = grounding(rule_id)
    if found is not None:
        return " / ".join(dict.fromkeys(t.text for t in found.texts))
    message = next((p.message for p in snapshot.problems if p.rule_id == rule_id and p.message), "")
    return message or "(no official text)"


def _short(data: Any) -> str:
    text = json.dumps(data, ensure_ascii=False)
    return text if len(text) <= MAX_TOOL_OUTPUT else text[: MAX_TOOL_OUTPUT - 3] + "..."


# ---- The draft ------------------------------------------------------------------------------------

DRAFT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "subject": {"type": "string"},
        "body": {"type": "string"},
        "cited_rules": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["subject", "body", "cited_rules"],
    "additionalProperties": False,
}


@dataclass(frozen=True)
class Draft:
    subject: str
    body: str
    cited_rules: tuple[str, ...]


@dataclass
class TraceStep:
    kind: Literal["model", "tool"]
    name: str
    summary: str  # what went in and came out, short; never an invoice value
    ms: int
    input_tokens: int | None = None
    output_tokens: int | None = None
    context_bytes: int | None = None


@dataclass
class Outcome:
    draft: Draft  # with placeholders still in
    source: Source
    language: Language
    reason: str  # why this source: "ready", "api_off", "guard:...", "tool_limit", "cost_limit", "error:..."
    trace: list[TraceStep] = field(default_factory=list)
    usd: Decimal = Decimal(0)


def check_draft(draft: Draft, snapshot: Snapshot, language: Language) -> list[str]:
    """Why a draft can't be shown; empty when it can."""
    problems = []
    reported = set(snapshot.rule_ids)
    if set(draft.cited_rules) != reported:
        problems.append("cites")
    text = draft.subject + "\n" + draft.body
    if any(found not in reported for found in RULE_ID.findall(text)):
        problems.append("unreported_rule")
    for missing in sorted(r for r in reported if r not in text):
        problems.append(f"not_named:{missing}")
    if any(name not in PLACEHOLDERS for name in re.findall(r"\{\{(\w+)\}\}", text)):
        problems.append("placeholder")
    if language == "de" and (INFORMAL.search(text) or not re.search(r"\b(Sie|Ihnen|Ihre[mnrs]?)\b", text)):
        problems.append("not_sie")
    if not draft.subject.strip() or len(draft.subject) > 200 or not draft.body.strip() or len(draft.body) > 6000:
        problems.append("length")
    return problems


def template_draft(snapshot: Snapshot, language: Language) -> Draft:
    """The email without a model: the findings and their official texts, in a fixed frame."""
    lines = []
    for p in snapshot.problems:
        terms = f" ({', '.join(p.business_terms)})" if p.business_terms else ""
        if grounding(p.rule_id) is not None:
            text = rule_text(snapshot, p.rule_id)
        else:  # schema or XML: no rule text, only KoSIT's masked message, if any
            text = SCHEMA_ERROR[language] + (f" {p.message}" if p.message else "")
        lines.append(f"- {p.rule_id}{terms}: {text}")
    listed = "\n".join(dict.fromkeys(lines))
    number = " {{invoice_number}}" if snapshot.facts.get("invoice_number") else ""
    dated = (
        (" vom {{issue_date}}" if language == "de" else " dated {{issue_date}}")
        if snapshot.facts.get("issue_date")
        else ""
    )
    sign = "{{buyer_name}}" if snapshot.facts.get("buyer_name") else MISSING[language]
    if language == "de":
        subject = f"Bitte um eine korrigierte E-Rechnung{number}"
        body = (
            "Sehr geehrte Damen und Herren,\n\n"
            f"vielen Dank für Ihre E-Rechnung{number}{dated}. Bei der Prüfung mit dem offiziellen "
            "Prüfwerkzeug für XRechnung (KoSIT-Validator) wurden diese Fehler gemeldet:\n\n"
            f"{listed}\n\n"
            "Die Texte nach den Regelnummern sind die offiziellen Regeltexte. Bitte senden Sie uns eine "
            "korrigierte E-Rechnung. Bis dahin können wir die Rechnung leider nicht weiter bearbeiten.\n\n"
            f"Mit freundlichen Grüßen\n{sign}"
        )
    else:
        subject = f"Request for a corrected e-invoice{number}"
        body = (
            "Dear Sir or Madam,\n\n"
            f"thank you for your e-invoice{number}{dated}. The official XRechnung validator (KoSIT) "
            "reported these errors:\n\n"
            f"{listed}\n\n"
            "The texts after the rule numbers are the official rule texts. Please send us a corrected "
            "e-invoice. Until then we cannot process the invoice further.\n\n"
            f"Kind regards\n{sign}"
        )
    return Draft(subject, body, snapshot.rule_ids)


def render(draft: Draft, snapshot: Snapshot, language: Language) -> Draft:
    """Placeholders filled with the invoice's values, here on the server, after the guards."""

    def value(match: re.Match[str]) -> str:
        raw = snapshot.facts.get(match.group(1))
        if not raw:
            return MISSING[language]
        if match.group(1) == "issue_date":
            try:
                day = date.fromisoformat(raw)
                return day.strftime("%d.%m.%Y") if language == "de" else day.isoformat()
            except ValueError:
                return raw
        return raw

    fill = re.compile(r"\{\{(\w+)\}\}")
    return Draft(fill.sub(value, draft.subject), fill.sub(value, draft.body), draft.cited_rules)


def mailto(draft: Draft) -> str:
    """A mailto link without an address: the result has no e-mail address for the sender."""
    return f"mailto:?subject={quote(draft.subject)}&body={quote(draft.body)}"


# ---- The loop -------------------------------------------------------------------------------------

SYSTEM = """\
You draft an email from a small German business to the sender of an e-invoice that the official \
validator (KoSIT, XRechnung) rejected. The email asks the sender for a corrected e-invoice.

Use the tools to read the errors KoSIT reported and their official rule texts. Name every reported \
error by its rule id, say in plain words which field it is about and what the rule expects, and ask \
for a corrected e-invoice. Mention no rule KoSIT did not report. Do not guess what the correct value \
is, and do not say anything about tax law or whether the invoice is valid for tax purposes.

Write placeholders, never values: {{invoice_number}}, {{issue_date}}, {{seller_name}}, \
{{buyer_name}} (only those the tools say exist). In German use the formal "Sie", polite and short. \
Return subject, body and cited_rules (every rule id you name)."""


Create = Callable[..., Any]  # anthropic's messages.create, or ScriptedModel


@dataclass
class Agent:
    create: Create
    model: str
    priced: bool = True  # False: the fake, which costs nothing
    on_log: Callable[[dict[str, Any]], None] = lambda line: logs.event("agent_call", **line)

    def draft(self, snapshot: Snapshot, language: Language) -> Outcome:
        outcome = Outcome(template_draft(snapshot, language), "template", language, "ready")
        intro = f"Check {snapshot.check_id}. Write the email in {'German' if language == 'de' else 'English'}."
        rounds: list[tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]] = []  # (calls, results, summaries)
        tool_calls = 0
        for number in range(1, MAX_ROUNDS + 1):
            messages = build_messages(intro, rounds)
            body = self.request(messages, last=number == MAX_ROUNDS)
            bound = self.bound(body)
            if outcome.usd + bound > MAX_USD_PER_DRAFT:
                return fallback(outcome, "cost_limit")
            started = time.monotonic()
            try:
                response = self.create(**body)
            except Exception as exc:  # noqa: BLE001 - any failure of the model means the template
                return fallback(outcome, f"error:{type(exc).__name__}")
            ms = round((time.monotonic() - started) * 1000)
            usage = getattr(response, "usage", None)
            cost = self.cost(usage)
            outcome.usd += cost if cost is not None else bound
            context = len(json.dumps(body, ensure_ascii=False).encode())
            calls = [b for b in response.content if b.type == "tool_use"]
            outcome.trace.append(
                TraceStep(
                    "model",
                    self.model,
                    f"round {number}: stop {response.stop_reason}, asks {[c.name for c in calls] or 'nothing'}",
                    ms,
                    getattr(usage, "input_tokens", None),
                    getattr(usage, "output_tokens", None),
                    context,
                )
            )
            self.on_log(
                {
                    "agent_version": AGENT_VERSION,
                    "model": self.model,
                    "round": number,
                    "context_bytes": context,
                    "messages": len(messages),
                    "input_tokens": getattr(usage, "input_tokens", None),
                    "output_tokens": getattr(usage, "output_tokens", None),
                    "cache_read_tokens": getattr(usage, "cache_read_input_tokens", None),
                    "tools": [c.name for c in calls],
                    "stop": response.stop_reason,
                    "ms": ms,
                    "usd": None if cost is None else str(cost),
                }
            )
            if response.stop_reason == "tool_use" and calls:
                tool_calls += len(calls)
                if tool_calls > MAX_TOOL_CALLS:
                    return fallback(outcome, "tool_limit")
                results, summaries = [], []
                for call in calls:
                    t0 = time.monotonic()
                    answer = run_tool(snapshot, call.name, call.input)
                    summary = f"{call.name}({_args(call.input)}) -> {_summary(call.name, answer)}"
                    outcome.trace.append(TraceStep("tool", call.name, summary, round((time.monotonic() - t0) * 1000)))
                    results.append({"type": "tool_result", "tool_use_id": call.id, "content": answer})
                    summaries.append(summary)
                rounds.append(([_block(c) for c in calls], results, summaries))
                continue
            if response.stop_reason != "end_turn":
                return fallback(outcome, f"stop:{response.stop_reason}")
            text = "".join(b.text for b in response.content if b.type == "text")
            try:
                data = json.loads(text)
                draft = Draft(str(data["subject"]), str(data["body"]), tuple(str(r) for r in data["cited_rules"]))
            except (ValueError, KeyError, TypeError):
                return fallback(outcome, "guard:not_json")
            if problems := check_draft(draft, snapshot, language):
                return fallback(outcome, "guard:" + ",".join(problems))
            outcome.draft, outcome.source, outcome.reason = draft, "model", "ready"
            return outcome
        return fallback(outcome, "round_limit")

    def request(self, messages: list[dict[str, Any]], *, last: bool) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": self.model,
            "max_tokens": MAX_TOKENS,
            "system": [{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
            "messages": messages,
            "output_config": {"effort": EFFORT, "format": {"type": "json_schema", "schema": DRAFT_SCHEMA}},
        }
        if not last:  # the last round has no tools: it must answer
            body["tools"] = TOOLS
        return body

    def bound(self, body: Mapping[str, Any]) -> Decimal:
        if not self.priced:
            return Decimal(0)
        from nocap.spend import request_cost_bound

        found = request_cost_bound(body, self.model, max_tokens=MAX_TOKENS, attempts=3)
        return found if found is not None else MAX_USD_PER_DRAFT + 1  # unpriced: never sent

    def cost(self, usage: Any) -> Decimal | None:
        if not self.priced:
            return Decimal(0)
        if usage is None:
            return None
        from nocap.claude import CallRecord
        from nocap.costs import cost_usd

        record = CallRecord(
            self.model,
            AGENT_VERSION,
            "-",
            1,
            "ready",
            0,
            usage.input_tokens,
            usage.output_tokens,
            usage.cache_read_input_tokens or 0,
            usage.cache_creation_input_tokens or 0,
        )
        return cost_usd(record)


def build_messages(
    intro: str, rounds: Sequence[tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]]
) -> list[dict[str, Any]]:
    """The first message, a summary of every round but the last, then the last round in full.

    The API needs each tool_use answered by its tool_result in the next message, so a summarized round
    loses both halves and survives as lines of text in the first message."""
    older = [line for _, _, summaries in rounds[:-1] for line in summaries]
    first = intro if not older else intro + "\n\nEarlier tool results (summary):\n" + "\n".join(older)
    messages: list[dict[str, Any]] = [{"role": "user", "content": first}]
    if rounds:
        calls, results, _ = rounds[-1]
        messages += [{"role": "assistant", "content": calls}, {"role": "user", "content": results}]
    return messages


def fallback(outcome: Outcome, reason: str) -> Outcome:
    outcome.source, outcome.reason = "template", reason
    return outcome


def _block(call: Any) -> dict[str, Any]:
    return {"type": "tool_use", "id": call.id, "name": call.name, "input": dict(call.input)}


def _args(data: Mapping[str, Any]) -> str:
    return ", ".join(f"{k}={v}" for k, v in data.items() if k != "check_id")


def _summary(name: str, answer: str) -> str:
    """One line per tool answer. Rule texts shrink to their first words: the model has read them."""
    if name == "get_rule_text":
        try:
            data = json.loads(answer)
            return f"{data['rule_id']}: {data['text'][:80]}..." if "text" in data else answer
        except ValueError:
            return answer[:120]
    return answer[:300]


# ---- A fake model for tests and the trace command --------------------------------------------------


@dataclass
class ScriptedModel:
    """Plays a model through the loop: findings first, then every rule text, sender and fields, then
    the template draft built from what the tools said. Returns anthropic Message objects, so the loop
    runs exactly the code a real model would. It is not a model and its drafts are not model drafts."""

    snapshot: Snapshot
    language: Language = "de"
    calls: int = 0
    requests: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        import anthropic.types  # noqa: F401 - loaded here, so the first round's time is not the import

    def __call__(self, **body: Any) -> Any:
        from anthropic.types import Message

        self.calls += 1
        self.requests.append(body)
        seen = json.dumps(body["messages"], ensure_ascii=False)
        content: list[dict[str, Any]]
        stop = "tool_use"
        if '"get_findings' not in seen and "get_findings(" not in seen:
            content = [self._use("get_findings", {"check_id": self.snapshot.check_id})]
        elif "get_rule_text" not in seen:
            content = [self._use("get_rule_text", {"rule_id": r}) for r in self.snapshot.rule_ids]
            content += [
                self._use("get_sender", {"check_id": self.snapshot.check_id}),
                self._use("get_invoice_fields", {"check_id": self.snapshot.check_id}),
            ]
        else:
            draft = template_draft(self.snapshot, self.language)
            content = [
                {
                    "type": "text",
                    "text": json.dumps(
                        {"subject": draft.subject, "body": draft.body, "cited_rules": list(draft.cited_rules)},
                        ensure_ascii=False,
                    ),
                }
            ]
            stop = "end_turn"
        usage = {
            "input_tokens": len(seen.encode()) // 4,
            "output_tokens": 100,
            "cache_read_input_tokens": 0,
            "cache_creation_input_tokens": 0,
        }
        return Message.model_validate(
            {
                "id": f"msg_fake_{self.calls}",
                "type": "message",
                "role": "assistant",
                "model": "fake-agent",
                "content": content,
                "stop_reason": stop,
                "stop_sequence": None,
                "usage": usage,
            }
        )

    def _use(self, name: str, data: dict[str, Any]) -> dict[str, Any]:
        return {
            "type": "tool_use",
            "id": f"toolu_{self.calls}_{name}_{data.get('rule_id', '')}",
            "name": name,
            "input": data,
        }


# ---- Entry points ---------------------------------------------------------------------------------


def draft_for(
    check_id: str, result: Mapping[str, Any], language: Language, agent: Agent | None = None
) -> tuple[Outcome, Draft]:
    """The draft for a finished check, rendered. Without an agent: the template, no model.

    The API passes no agent (Phase G: fake model only). Switching the model on for users needs the
    monthly cap wired into Agent first (nocap.spend), and Sreya's decision; see docs/CORRECTION_AGENT.md."""
    snapshot = snapshot_of(check_id, result)
    if agent is None:
        outcome = Outcome(template_draft(snapshot, language), "template", language, "api_off")
    else:
        outcome = agent.draft(snapshot, language)
    return outcome, render(outcome.draft, snapshot, language)


def print_trace(outcome: Outcome, out: TextIO) -> None:
    print(f"source: {outcome.source} ({outcome.reason}), language {outcome.language}, USD {outcome.usd}", file=out)
    for n, step in enumerate(outcome.trace, 1):
        tokens = "" if step.input_tokens is None else f" in {step.input_tokens} out {step.output_tokens} tok"
        context = "" if step.context_bytes is None else f" context {step.context_bytes} B"
        print(f"{n:2}. {step.kind:5} {step.name}: {step.summary} [{step.ms} ms{tokens}{context}]", file=out)


def cases_snapshots(cases_file: Path, count: int) -> list[Snapshot]:
    """Snapshots from data/broken/cases.json: KoSIT's expected errors per broken file (tests hold
    them to the pinned validator). No invoice facts: their placeholders render as 'please add'."""
    data = json.loads(cases_file.read_text(encoding="utf-8"))
    out = []
    for case in data["cases"]:
        errors = case["expected"].get("errors") or []
        if not errors:
            continue
        problems = tuple(
            Problem(
                r,
                "business_rules" if grounding(r) else "schema",
                tuple(getattr(grounding(r), "business_terms", ())),
                None,
            )
            for r in errors
        )
        out.append(Snapshot(case["id"], problems, dict.fromkeys(PLACEHOLDERS)))
        if len(out) == count:
            break
    return out


def review_sheet(snapshots: Iterable[Snapshot]) -> str:
    lines = [
        "# Correction-request drafts: review sheet",
        "",
        "20 broken files from data/broken, the errors KoSIT reports for each (data/broken/cases.json),",
        "and the German draft. These drafts come from the **template / fake model** (nocap.agent), not",
        "from Claude: no real model has written a draft yet. Score each: put `x` in the box for yes.",
        "",
        "Generated by `python -m nocap.agent sheet docs/AGENT_REVIEW.md`; a test keeps the drafts equal.",
        "",
    ]
    for snap in snapshots:
        model = ScriptedModel(snap)
        outcome = Agent(model, "fake-agent", priced=False, on_log=lambda _: None).draft(snap, "de")
        shown = render(outcome.draft, snap, "de")
        lines += [
            f"## {snap.check_id}",
            "",
            f"KoSIT errors: {', '.join(snap.rule_ids)}. Source: {outcome.source} ({outcome.reason}).",
            "",
            f"**Betreff:** {shown.subject}",
            "",
            "```text",
            shown.body,
            "```",
            "",
            "- [ ] correct",
            "- [ ] complete",
            "- [ ] polite",
            "- [ ] would send as-is",
            "",
            "Note:",
            "",
        ]
    return "\n".join(lines)


CASES = Path(__file__).resolve().parents[2] / "data" / "broken" / "cases.json"


def main(argv: list[str], out: TextIO = sys.stdout, err: TextIO = sys.stderr) -> int:
    from nocap.cli import Parser, missing_file, missing_folder, parse, refuse

    parser = Parser(
        "python -m nocap.agent",
        "The correction-request agent with its fake model, offline: `trace RESULT.json` prints each "
        "tool call and model round for a stored result (contracts/examples/ has some); `sheet OUT.md` "
        "writes the 20-draft review sheet.",
    )
    parser.add_argument("command", choices=("trace", "sheet"))
    parser.add_argument("file", type=Path)
    parser.add_argument("--language", choices=("de", "en"), default="de")
    args = parse(parser, argv)
    if isinstance(args, int):
        return args
    if args.command == "trace":
        if problem := missing_file([args.file]):
            return refuse(parser.prog, problem, err)
        result = json.loads(args.file.read_text(encoding="utf-8"))
        snap = snapshot_of(result.get("id", "check"), result)
        if not snap.problems:
            return refuse(parser.prog, "this result has no error to ask the sender about", err)
        outcome = Agent(ScriptedModel(snap, args.language), "fake-agent", priced=False, on_log=lambda _: None).draft(
            snap, args.language
        )
        print_trace(outcome, out)
        shown = render(outcome.draft, snap, args.language)
        print(f"\n{shown.subject}\n\n{shown.body}", file=out)
        return 0
    if problem := missing_folder(args.file):
        return refuse(parser.prog, problem, err)
    args.file.write_text(review_sheet(cases_snapshots(CASES, 20)), encoding="utf-8", newline="\n")
    print(f"wrote 20 drafts to {args.file}", file=out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

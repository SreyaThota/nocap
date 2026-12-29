# Phase G: the correction-request agent

Built on 29 Dec 2026 while Sreya was away, on branch `phase/g-agent` (stacked on
`phase/f-ai-eval`, PR #135, which is stacked on #134). **Fake model only: no real model has written
a draft, and no key was used.**

## How the pieces fit

```
red result → "Absender um Korrektur bitten" → POST /v1/checks/{id}/correction-request
   → nocap.agent.draft_for → template draft (today) ─┐
                           → Agent loop (fake model) ─┤→ checks → placeholders filled → editable draft
                                                      │                                   → Copy / mailto
Agent loop: model ⇄ 4 read-only tools on a frozen snapshot of the result; older rounds summarized
```

## What was built

### 1. Four read-only tools over a frozen snapshot
`get_findings`, `get_rule_text`, `get_invoice_fields` and `get_sender` read a `Snapshot` built from
the stored result, which is a frozen dataclass, so a tool could not change it even by mistake.
Invoice facts come back as placeholders like `{{invoice_number}}`: the model writes them, and the
server fills in the values after the checks, so no invoice value goes to a model.

### 2. The loop and its limits
At most 8 tool calls, 4 model rounds and 0.05 USD per draft (the next call's worst case must fit
before it is sent). Only the latest tool round is sent in full; earlier rounds become one summary
line per tool call in the first message, so the context does not grow with every round.

### 3. Checks on every draft
A draft must name every error KoSIT reported and no other rule id, use only the four placeholders,
and in German say "Sie", never "du". A draft that fails is replaced by the template, and the reason
is kept, so the user always gets a usable draft.

### 4. The template and the fake model
The template builds the same email from the findings and the official rule texts, with no model.
`ScriptedModel` plays a model through the real loop (it answers with anthropic `Message` objects and
calls the tools in a fixed order), so the loop's code is tested end to end without an API.

### 5. API, UI and trace
`POST /v1/checks/{id}/correction-request` (contract 0.1.7) returns subject, body, a mailto link,
`source` and the cited rules; it answers 409 `nothing_to_ask` for a result without errors. The UI
shows an editable subject and text with "Kopieren" and "In meinem E-Mail-Programm öffnen", and says
NoCap sends nothing. `python -m nocap.agent trace RESULT.json` is the trace view for you.

## How to run it

```powershell
cd backend
..\.venv\Scripts\python.exe -m nocap.agent trace ..\contracts\examples\result-invalid.json
```

## Checks, with the real output

`python -m nocap.agent trace ../contracts/examples/result-invalid.json` (29 Dec, fake model):

```
source: model (ready), language de, USD 0
 1. model fake-agent: round 1: stop tool_use, asks ['get_findings'] [... in 25 out 100 tok context 2423 B]
 2. tool  get_findings: get_findings() -> {"errors": [{"rule_id": "BR-DE-15", "step": "business_rules", "business_terms": ["BT-10"]}]} [0 ms]
 3. model fake-agent: round 2: stop tool_use, asks ['get_rule_text', 'get_sender', 'get_invoice_fields'] [0 ms in 124 out 100 tok context 2816 B]
 ...
 7. model fake-agent: round 3: stop end_turn, asks nothing [0 ms in 316 out 100 tok context 3585 B]
```

The first round's time in that run (5,657 ms) was the anthropic package being imported; the fake now
imports it before the first round. Tokens are the fake's own count (bytes / 4), not a model's.

Tests: `python -m unittest test_agent` covers the tools, the no-write/no-send proof, the loop, every
fallback reason, the template on every broken file in both languages, render, mailto, the review
sheet and the endpoint. Runs on 29 Dec:

- quick suite (`python tests/ci.py --fast`): `946 run, FAILED: 1 failures`; the failure was
  test_cli not listing the new `nocap.agent` command. Fixed; `python -m unittest test_cli` then ran
  `4 tests ... OK` (the slow usage-error test included). The whole quick suite was not re-run.
- browser tests (`npx playwright test e2e/screens.spec.ts` against `next dev` on localhost):
  `68 passed (2.9m)`, phone and desktop, including the two new ones and the accessibility check of
  the open draft.
- `mypy` strict: `Success: no issues found in 137 source files`; `tsc --noEmit` and `eslint`: no errors.

## Choices I made that you did not decide

The brief said to ask you first about tone, attachments and user research. You said to work without
you, so:

- **Tone:** formal "Sie", "Sehr geehrte Damen und Herren", "Mit freundlichen Grüßen". The checks
  enforce "Sie".
- **Attachment:** the draft suggests no attachment. KoSIT's report could be attached by the user;
  I left that to you.
- **User research:** I did not open docs/USER_RESEARCH.md for this (you asked me to leave it
  untouched; reading it was allowed, but I did not want any wording of yours to end up in the
  drafts without you). Nothing in the drafts comes from it.
- **No model in the API yet:** it returns the template. The agent has a per-draft cost limit but is
  not wired into the monthly cap, so switching it on is your decision and a small change.
- **Placeholders instead of values** for the model, so the Phase B rule (no invoice content to a
  model) still holds.
- **No recipient in the mailto link:** the result has no e-mail address for the sender.
- **Review sheet:** the first 20 broken files with errors, German drafts.

## Not done

- No real model; the live check of the flow on the server (the brief's "done when") is blocked on
  the deploy.
- The 20 drafts are not scored (they need you), and they are template drafts.
- Not tested: the agent with a real API, a real model's tool use, real token counts.
- Copy to the clipboard is not tested in the browser test (the clipboard needs a permission there);
  the mailto link is.

## Interview questions

1. Why does the model only ever see `{{invoice_number}}` and not the number itself, and what does
   that cost you in draft quality?
2. Your agent summarizes earlier tool rounds instead of resending them. What could go wrong with
   that, and how would you notice?
3. Why is "no tool can write or send" tested by looking at imports and the database, and what would
   such a test still miss?
4. When the model's draft fails a check, the user gets the template without being told. Is that the
   right choice? What would you show instead?
5. How would you decide, from the 20 scored drafts, whether the model draft is worth its cost over
   the template?

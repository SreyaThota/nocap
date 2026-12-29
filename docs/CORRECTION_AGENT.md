# Correction-request agent (Phase G)

**Built 29 Dec 2026 with a fake model only. No real model has written a draft.**

When KoSIT rejects an invoice, the user has to get the sender to send a corrected one. NoCap drafts
that email; the user edits it, copies it or opens it in their own mail program. **NoCap sends
nothing**: there is no mail code, and no tool can write or send (tests/test_agent.py,
`NoWriteNoSendTest`).

- Code: [`backend/nocap/agent.py`](../backend/nocap/agent.py). API:
  `POST /v1/checks/{id}/correction-request` (contracts/openapi.yaml 0.1.7). UI: the "Absender um
  Korrektur bitten" box on a result with errors (`frontend/src/components/AskSender.tsx`).
- Tools (read-only, short answers): `get_findings`, `get_rule_text`, `get_invoice_fields`,
  `get_sender`. Invoice facts come back as placeholders (`{{invoice_number}}`); the server fills them
  in after the checks, so no invoice value ever reaches a model.
- Limits: at most 8 tool calls and 4 model rounds per draft, and at most 0.05 USD per draft counted
  as the worst case before each call (Opus 5.6 does not fit, Haiku 5.5 does). Older rounds are
  summarized, one line per tool call; each call logs `agent_call` with its context size in bytes,
  tokens, tool names, time and cost, never text.
- Checks on a draft: it names every error KoSIT reported and no other rule id; only the four
  placeholders; German drafts use "Sie" and never "du". A draft that fails gets replaced by the
  template, with the reason.
- The template: the same email built from the findings and the official rule texts, no model. It is
  what the API returns today (`source: template`): the API does not use a model at all yet.
  Switching the model on for users needs the monthly cap (nocap.spend) wired into the agent and
  Sreya's decision.
- Trace view, for Sreya, not for users: `python -m nocap.agent trace RESULT.json` (from `backend/`)
  runs the fake model on a stored result and prints each model round and tool call with its input,
  a short output, tokens, context size and time.
- Review: [AGENT_REVIEW.md](AGENT_REVIEW.md), 20 drafts for 20 broken files, boxes for correct,
  complete, polite, would send as-is. Not scored yet.

The rest of this page describes the older proposal scaffold (`backend/nocap/correction.py`), which
proposes edits to a copy of the invoice. It is separate from the email agent and unchanged.

# Correction-agent scaffold (proposals for an invoice copy)

This is a deterministic backend scaffold for proposing changes to an invoice copy. It is not an
agent that edits uploads: there is no model call, API key, external request, XML serializer, or
write to the source document. The existing result path and `KoSIT` remain the only source of a
validation verdict.

The current backlog does not define Phase G. This implementation follows the supplied Phase G
brief: proposal generation, bilingual dry-run rendering, explicit per-proposal approval, copy-only
application, metadata-only audit, and a tested serialization/revalidation hook. It adds no API or
UI surface and does not change `contracts/openapi.yaml`.

## Flow

1. `proposals_for(invoice, findings)` accepts the parsed `Invoice` and KoSIT `Finding` objects.
   Only explicitly listed error rule ids are considered. Unknown rules and non-error findings are
   ignored rather than interpreted.
2. A proposal either contains one allowlisted, deterministic surrounding-whitespace normalisation,
   or has `needs_user_input=true` with a plain German and English question. Existing values are
   available to the caller for a dry-run, and `render_dry_run(..., redact_current=True)` masks them.
3. `apply_to_copy(invoice, proposals, approvals)` requires exactly one Boolean decision per proposal.
   It rejects missing/unknown decisions, stale or forged proposals, and attempts to approve a
   needs-input proposal. It returns a new immutable `Invoice` copy; it never changes the input.
4. The audit contains only UTC timestamp, rule ids, model field paths and approved/rejected counts.
   It intentionally excludes proposal ids, values, names, source document data and KoSIT messages.
5. `revalidate_copy` has a tested serializer interface. Without a serializer it raises
   `NotImplementedError`; with one it sends the serialized copy through `result.check_file` and its
   configured KoSIT validator. It never makes up a validation result.

Every proposal requires human approval, including a low-risk normalisation. A positive decision
only means that the user approved applying that deterministic proposal to a copy; it is not a
claim that the resulting invoice is legally or tax correct.

## Deterministic allowlist

| KoSIT rule id | Model field | Behavior |
|---|---|---|
| `BR-DE-3` | `seller.city` | Ask for the missing city; trim surrounding whitespace only if a non-empty value exists. |
| `BR-DE-7` | `seller.email` | Ask for the missing email; otherwise only the same whitespace normalisation. |
| `BR-DE-15` | `buyer_reference` | Ask for the missing reference; otherwise only the same whitespace normalisation. |
| `BR-CL-01` | `type_code` | Ask which type applies; never choose a replacement code. |
| `BR-CL-04` | `currency` | Ask which currency is intended; never infer or convert currency. |
| `BR-DE-16`, `BR-S-02` | `seller.vat_id` | Ask which seller tax identifier is intended; never invent an identifier. |
| `BR-CO-10` | `totals.line_net` | Flag the line-net inconsistency and ask the user; no amount change. |
| `BR-CO-13` | `totals.without_vat` | Flag the net-total inconsistency and ask the user; no amount change. |
| `BR-CO-14` | `totals.vat` | Flag the VAT inconsistency and ask the user; no tax calculation or change. |
| `BR-CO-15` | `totals.with_vat` | Flag the gross-total inconsistency and ask the user; no amount change. |
| `BR-CO-16` | `totals.payable` | Flag the payable inconsistency and ask the user; no amount change. |

Trimming is limited to leading/trailing whitespace on string fields. No internal characters are
removed or rewritten. No arithmetic or cross-field derivation is performed. Amounts, VAT rates,
VAT categories, totals, dates, identifiers, names, addresses, currency codes and all unsupported
rules are never auto-corrected. In particular, a missing seller city stays missing until the user
provides it.

## Deliberate non-goals

- No LLM, API key, prompt, network call, cost, or model-generated value.
- No automatic changes to the uploaded bytes or user's original invoice.
- No invented names, addresses, IDs, amounts, dates, tax values or other business data.
- No assertion that a proposal or resulting document is legally, tax or accounting correct.
- No KoSIT verdict fabricated from proposal state, and no new API/UI contract.
- No full UBL/CII XML serialization yet. The `revalidate_copy` serializer hook is the boundary;
  until a safe syntax-preserving serializer exists, revalidation without one fails explicitly.

## Future proposer boundary

A future LLM proposer may be added as another source of *untrusted* proposals, not as an apply
path. It must not bypass strict schema validation, the deterministic field/rule allowlist, stale
value checks, safe-value validation, explicit per-proposal human approval, copy-only application,
metadata-only audit, and serialization followed by the existing KoSIT result path. Model confidence
or a model-generated explanation must not authorize application. Any new proposal kinds require
owner approval and tests before entering the allowlist.

## Owner decisions still needed

- Which proposal types and fields are useful enough to expose, and who is allowed to approve them?
- Should sensitive current values be redacted by default in any future UI or stored proposal view?
- Who reviews the German and English question wording, including any country-specific tax language?
- Which serializer implementation and syntax-preservation requirements are acceptable for UBL/CII?
- What audit retention, persistence, and privacy policy should apply once proposals are exposed?
- Is a future model proposer wanted at all, and what data/cost policy would govern it?

# How an explanation is made

NoCap uses Claude for one job: turning one validator error into plain German and English. The
validator (KoSIT) has already decided whether the invoice passes before any model is asked, and
nothing the model writes can change that. This page follows one error from KoSIT's report to the
text on screen. Every statement links to the code that does it.

```mermaid
flowchart TD
    UP[1 Upload: XML or PDF,<br/>format and profile read] --> KO[2 KoSIT validates:<br/>the verdict and the colour]
    KO -- each error --> GR[3 Grounding: official rule text,<br/>or KoSIT's message masked]
    KO -- the verdict --> RE[10 Result: colour from KoSIT only]
    GR --> CA{4 Explanation cache:<br/>same prompt, guards, model, input?}
    CA -- hit --> RE
    CA -- miss --> KEY{5 API key set?}
    KEY -- no --> OFF[9 Fallback: a checked written<br/>explanation, else unavailable:<br/>KoSIT's own message is shown]
    KEY -- yes --> RB[6 request_body: fixed system prompt<br/>+ one input, prompt-cache marker]
    RB --> MO[7 Model: strict JSON schema,<br/>SDK retries, timeout]
    MO -- error, refusal --> OFF
    MO --> GU{8 Guards: schema + four checks}
    GU -- fails twice --> OFF
    GU -- passes --> ST[4 Store: ready answers only] --> RE
    OFF --> RE
    MO -. every request .-> LOG[11 Cost log line]
```

Each box on the whiteboard, the code that does it, and one test that fails if it stops doing it:

| Box | Code | Proved by |
|---|---|---|
| 1 Upload | [`backend/nocap/formats.py`](../backend/nocap/formats.py) (`detect`) | [`tests/test_formats.py`](../tests/test_formats.py) (`ZugferdSamplesTest.test_minimum_and_basic_wl_are_flagged`) |
| 2 KoSIT | [`backend/nocap/result.py`](../backend/nocap/result.py) (`validate_with_kosit`), [`backend/nocap/kosit.py`](../backend/nocap/kosit.py) (`parse_report`) | [`tests/test_kosit.py`](../tests/test_kosit.py) (`ParseReportTest.test_outcome_and_reason_follow_the_contract_rules`) |
| 3 Grounding | [`backend/nocap/grounding.py`](../backend/nocap/grounding.py) (`grounding`), [`backend/nocap/prompt.py`](../backend/nocap/prompt.py) (`prompt_input`, `mask_message`) | [`tests/test_prompt_official.py`](../tests/test_prompt_official.py) (`EveryOfficialInvoiceTest.test_no_value_of_any_official_invoice_is_sent`) |
| 4 Explanation cache | [`backend/nocap/cache.py`](../backend/nocap/cache.py) (`cache_key`, `ExplanationCache`) | [`tests/test_cache.py`](../tests/test_cache.py) (`ExplainerTest.test_second_identical_finding_makes_no_api_call`), [`tests/test_cache.py`](../tests/test_cache.py) (`ExplainerTest.test_unavailable_is_asked_again_next_time`) |
| 5 API key set? | [`backend/nocap/result.py`](../backend/nocap/result.py) (`explainer_from_env`) | [`tests/test_api_off.py`](../tests/test_api_off.py) (`NoKeyTest.test_a_check_without_a_key_never_loads_the_sdk`) |
| 6 request_body | [`backend/nocap/claude.py`](../backend/nocap/claude.py) (`request_body`) | [`tests/test_claude.py`](../tests/test_claude.py) (`RequestTest.test_request_shape`) |
| 7 Model | [`backend/nocap/claude.py`](../backend/nocap/claude.py) (`ClaudeExplainer`, `parse_draft`), [`backend/nocap/explanation.py`](../backend/nocap/explanation.py) (`output_schema`) | [`tests/test_claude.py`](../tests/test_claude.py) (`RealSdkTest.test_worst_case_requests_per_error`) |
| 8 Guards | [`backend/nocap/guards.py`](../backend/nocap/guards.py) (`check`) | [`tests/test_guards.py`](../tests/test_guards.py) (`BadDraftsTest.test_verdicts_and_tax_consequences`), [`tests/test_claude.py`](../tests/test_claude.py) (`AnswerTest.test_rejected_draft_is_asked_once_more`) |
| 9 Fallback | [`backend/nocap/result.py`](../backend/nocap/result.py) (`ApiOff`, `_explain`), [`backend/nocap/written.py`](../backend/nocap/written.py) (`ReferenceExplainer`, `TemplateExplainer`) | [`tests/test_result.py`](../tests/test_result.py) (`ExplanationsTest.test_failing_explainer_gives_unavailable_not_a_failed_check`), [`tests/test_api_off.py`](../tests/test_api_off.py) (`WrittenExplanationTest.test_unavailable_as_shipped_written_explanation_once_ticked`) |
| 10 Result | [`backend/nocap/result.py`](../backend/nocap/result.py) (`check_file`) | [`tests/test_result.py`](../tests/test_result.py) (`ExplanationsTest.test_ready_explanations_are_shown_and_never_change_the_verdict`), [`tests/test_api_off.py`](../tests/test_api_off.py) (`EveryFileWithoutTheApiTest.test_every_result_is_complete`) |
| 11 Cost log | [`backend/nocap/costs.py`](../backend/nocap/costs.py) (`log_call`) | [`tests/test_costs.py`](../tests/test_costs.py) (`WiringTest.test_every_request_and_every_cache_hit_is_recorded`) |

## 1. Grounding: what the model may explain from

- The model gets one **prompt input** per error and nothing else: rule id, step (`xml`, `schema`,
  `business_rules`), category, whether KoSIT tolerates the error, the business terms (BT/BG ids),
  and the official rule text. [`backend/nocap/prompt.py`](../backend/nocap/prompt.py) (`PromptInput`,
  `prompt_input`)
- The rule texts come from the pinned validator configuration, generated by
  [`validator/rule_texts.py`](../validator/rule_texts.py) into
  [`backend/nocap/rule_texts.json`](../backend/nocap/rule_texts.json) (1,646 rules), never edited by
  hand. [`backend/nocap/grounding.py`](../backend/nocap/grounding.py)
- For a business rule, KoSIT's message is the rule text with gaps filled in from the invoice
  (`{name()}`). So the model gets the **text, not the message**: the text says everything except
  the invoice's values. Where a rule has a UBL and a CII wording, only the one KoSIT used is sent.
  [`backend/nocap/prompt.py`](../backend/nocap/prompt.py) (`prompt_input`),
  [`backend/nocap/grounding.py`](../backend/nocap/grounding.py) (`matches`)

## 2. Masking: no invoice value leaves NoCap

- Schema and XML errors have no rule text, so KoSIT's message is all there is. It is sent
  **masked**: every quoted part is replaced by `…` unless it is a name from the official XML
  schemas, and the upload path is masked too. [`backend/nocap/prompt.py`](../backend/nocap/prompt.py)
  (`mask_message`)
- "A name from the schemas" means: listed in
  [`backend/nocap/schema_names.json`](../backend/nocap/schema_names.json), which
  [`validator/schema_names.py`](../validator/schema_names.py) reads from the XSDs of the pinned
  configuration (1,419 types, 2,217 elements, 41 attributes). A bare element name is masked anyway:
  the schemas have elements called `G` or `Name`, and an invoice value could look like that.
  Default: mask.
- Why: until Sreya decides what invoice data may go to Anthropic, nothing from the invoice does.
  Two tests check it with the pinned KoSIT validator: no value of a file reaches the prompt input,
  neither for the 56 broken files [`tests/test_prompt.py`](../tests/test_prompt.py) nor for the 143
  official invoices (86 XRechnung + 57 ZUGFeRD), which carry real-looking names, addresses, IBANs and
  amounts. The second test is stricter than the product: it turns every finding into an input,
  warnings too. [`tests/test_prompt_official.py`](../tests/test_prompt_official.py)

## 3. The prompt, and its version

- One fixed **system prompt** holds every instruction: who the reader is, what the input means,
  four hard limits (explain only from the input; no verdict on the invoice and nothing about tax;
  only ids from the input; stay close to the rule text when unsure), and how to fill each field.
  [`backend/nocap/prompt.py`](../backend/nocap/prompt.py) (`SYSTEM_PROMPT`)
- Legal wording is not the model's to choose. Each category comes with one **fixed sentence**
  (English: [`docs/PROBLEM.md`](PROBLEM.md), "What this means for NoCap", point 4, word for word),
  and `why_it_matters` must start with it. A tolerated error adds "The official validator currently
  tolerates this error." [`backend/nocap/prompt.py`](../backend/nocap/prompt.py)
  (`CATEGORY_STATEMENTS`, `TOLERATED_STATEMENT`)
- `PROMPT_VERSION` (now `explain-v1`) names the prompt. A test pins a fingerprint of the system
  prompt, the input fields and the output schema; change any of them without a new version and the
  test fails. [`tests/test_prompt.py`](../tests/test_prompt.py)

## 4. Structured output

- The answer is forced into one shape with structured output (a strict JSON schema):
  `who_should_fix_it` (`sender`, `recipient` or `both`) and `de` / `en`, each with `what_is_wrong`,
  `why_it_matters`, `what_to_do`. [`backend/nocap/explanation.py`](../backend/nocap/explanation.py)
  (`ExplanationDraft`, `output_schema`), [`backend/nocap/claude.py`](../backend/nocap/claude.py)
- The schema can't say "at most 400 characters", so the answer is validated again with Pydantic
  (no empty text, at most `MAX_TEXT` = 400 characters per field). The answer is untrusted input
  either way. [`backend/nocap/explanation.py`](../backend/nocap/explanation.py)
- The model never sets `status`: our code sets `ready` only after the checks below.
- Request settings: model from `NOCAP_MODEL` (default `claude-haiku-5-5`), effort `low`, 30 s per
  attempt, the SDK retries 429/5xx/connection errors twice with backoff, and the system prompt is
  marked for the API's prompt caching (whether that really caches: section 8). [`backend/nocap/claude.py`](../backend/nocap/claude.py)
  (`DEFAULT_MODEL`, `EFFORT`, `TIMEOUT_S`, `MAX_RETRIES`)

## 5. Guards: plain checks on every answer

A prompt is a request, not a guarantee, so each hard limit is checked in code before an answer may
be shown. [`backend/nocap/guards.py`](../backend/nocap/guards.py) (`check`)

1. **fixed_sentence**: `why_it_matters` starts with the category's fixed sentence (plus the
   "tolerated" sentence where it applies), word for word, in each language.
2. **unknown_id**: every rule id and BT/BG id in the text was in the input.
3. **verdict**: no sentence about the invoice as a whole (valid, accepted, rejected, compliant…) and
   no tax consequence (input tax, deduction, legal effect), in German or English.
4. **language**: `de` reads as German and `en` as English.

An answer that fails (or doesn't fit the schema) is asked for once more, then given up
(`ATTEMPTS` = 2). When in doubt, reject: the cost is one explanation shown as `unavailable`.
`GUARDS_VERSION` (now `guards-v1`) is pinned by a fingerprint test the same way as the prompt.
[`backend/nocap/claude.py`](../backend/nocap/claude.py), [`tests/test_guards.py`](../tests/test_guards.py)

## 6. The cache key

- Each rule is explained once, not once per upload. The key is a sha256 over the prompt version,
  the guards version, the model and the whole prompt input. A new rule text, prompt, model or
  stricter guard is simply a miss, never an old answer. [`backend/nocap/cache.py`](../backend/nocap/cache.py)
  (`cache_key`)
- Only `ready` answers are stored (a timeout tonight must not mean "no explanation" forever). The
  input holds no invoice value, so neither does the cache: one user's upload can't leak into
  another user's result.
- Storage: one SQLite file (`NOCAP_EXPLANATION_CACHE`, default `~/.cache/nocap/explanations.sqlite3`).
  If it can't be read or written, it counts as a miss. With Docker Compose the file is in a volume
  of the worker, so it survives a new container.

## 7. The cost log

- Every request, and every cache hit, leaves one JSON line on logger `nocap.calls`: model, prompt
  version, rule id, attempt, outcome, milliseconds, tokens (including prompt-cache reads/writes) and
  the cost in USD from a pinned price table with the date it was read. Never the prompt, the answer
  or an error message (only the error's class name). [`backend/nocap/costs.py`](../backend/nocap/costs.py)
- `make cost-report LOG=<file>` sums a log per model: requests, cache hits, tokens, USD, latency
  median and 95th percentile. [`backend/nocap/cost_report.py`](../backend/nocap/cost_report.py)
- USD, because Anthropic prices and bills in USD ([decision of 2026-12-01](DECISIONS.md)).

## 8. Prompt caching: does it actually happen?

Short answer: **expected to, not yet seen.** Only the first real call can prove it.

- The request has no tools, so the part that can be cached is the system prompt alone: the cache
  marker sits on it, and the user message (the one finding) comes after.
  [`backend/nocap/claude.py`](../backend/nocap/claude.py) (`request_body`)
- Anthropic caches a prefix only from a minimum length: **512 tokens** for Haiku 5.5, Opus
  5.5, Opus 5.6 and Sonnet 5.6 (prompt caching page, "Cache limitations", read on 2026-12-29). A shorter prefix is sent
  without caching and without an error. [`backend/nocap/costs.py`](../backend/nocap/costs.py)
  (`CACHE_MIN_TOKENS`, `CACHE_SOURCE`, `CACHE_READ_ON`)
- Our system prompt is **3,587 bytes, 604 words**. Tokens can't be counted without a key (the
  token-count endpoint needs one), so this is a bound, not a count: at most 3,587 tokens, because a
  token is at least one byte. It would stay under 512 tokens only if its tokens averaged more than
  7 bytes each, so that most of the 604 words would have to share a token with another word. That
  would be unusual, but Claude's tokenizer is not public: hence "expected", not "proven". For the
  output schema, Anthropic adds instructions we can't see. They add tokens; they never remove any.
- How we will know: every cost-log line, and every answer a recording keeps, holds
  `cache_write_tokens`, `cache_read_tokens` and `prompt_cache_hit`. A recording sends the 49 eval
  cases one after another, so if caching works, the first case writes and the others read. If both
  numbers are 0 on every line, it doesn't cache, and this section says so.
  [`backend/nocap/evaluation.py`](../backend/nocap/evaluation.py) (`record`),
  [`backend/nocap/costs.py`](../backend/nocap/costs.py) (`call_line`)
- Why the marker stays: a cache entry lives 5 minutes. Writing it costs 1.25 times the normal input
  price, and reading it costs a tenth (Haiku) or a twentieth (Opus). So **one hit within 5 minutes
  pays for 3.6 misses on Haiku 5.5 and 3.8 on Opus 5.5**. An upload with several errors explains
  them back to back, so all but the first read. A lone error in a quiet hour pays the extra quarter
  on the system prompt: at most 0.0001 USD on Haiku 5.5 and 0.0036 USD on Opus 5.5.
- No padding: making the prompt longer to reach a minimum would cost tokens on every call. It isn't
  needed here, and wouldn't be done without asking.

## 9. Fallback: the result never depends on the model

- No `ANTHROPIC_API_KEY` → the explainer is `ApiOff`, and the SDK is not even imported.
  [`backend/nocap/result.py`](../backend/nocap/result.py) (`explainer_from_env`)
- API off, API error, refusal, an answer that fails twice, or any exception in the explainer → the
  explanation is `unavailable`, and the UI shows `kosit_message`, KoSIT's own text. The verdict,
  the colour and everything else in the result are the same. [`backend/nocap/result.py`](../backend/nocap/result.py)
  (`_explain`)
- One exception: a written explanation. If Sreya has checked the reference answer for exactly
  this rule input (ticked its box in [`docs/EVAL_REVIEW.md`](EVAL_REVIEW.md), which writes its id
  into `checked` in `data/eval/references.json`), the error gets that text instead, marked
  `source: reference` so the UI can say it was written by a person, not by AI. Only business rules,
  only an exact input match, and the guards run on it every time. With the API on, the model
  answers first and the written text is only its fallback.
  [`backend/nocap/written.py`](../backend/nocap/written.py) (`ReferenceExplainer`, `ModelThenReference`)
- Schema and XML errors get a template instead of a reference, because their message names one
  file's elements. Exactly 6 codes are covered: `cvc-complex-type.2.2`, `cvc-complex-type.2.4.a`,
  `cvc-complex-type.2.4.b` (an element is not complete), `cvc-complex-type.4` (a required attribute
  is missing), `cvc-datatype-valid.1.2.1`, and `generic-error` only when it is an XML parser error
  (`SXXP0003`). Each has one hand-written DE/EN text in
  [`data/eval/templates.json`](../data/eval/templates.json) with `{placeholders}` for the element,
  attribute or type names in KoSIT's masked message. A template is used only if its own box is
  ticked in [`docs/EVAL_REVIEW.md`](EVAL_REVIEW.md), the whole message matches its pattern, every
  name filled in is defined in the pinned XML schemas
  ([`backend/nocap/schema_names.json`](../backend/nocap/schema_names.json): an element name for an
  element, an attribute name for `{attribute}`, a type or an XML Schema built-in type like `date`
  for `{type}`), and the filled text passes the guards. Names are copied as the
  validator printed them (`cbc:IssueDate`), never translated, and never a value. Every other schema
  or XML code stays `unavailable`. Same `source: reference`: hand-written and hand-checked, not AI.
  [`backend/nocap/written.py`](../backend/nocap/written.py) (`TemplateExplainer`, `fill_in`)
- **Today nothing is ticked (`checked` is empty), so every user with the API off sees
  `unavailable` and KoSIT's own message for every error.** Written explanations appear only after
  the review. [`tests/test_written.py`](../tests/test_written.py)
  (`NothingTickedTodayTest.test_checked_is_empty_and_lists_only_known_cases`)
- See it without the API or a UI: from `backend/`, with Docker running, `python -m nocap.result FILE`
  prints the result JSON for one invoice, API off unless `ANTHROPIC_API_KEY` is set. Exit 0 for
  every completed check, a red one too; non-zero only when there is no result (2 usage, 1 validator
  failed). [`backend/nocap/result.py`](../backend/nocap/result.py) (`main`)
- Proof for the Phase 2 done-when "the app works with the API off", run exactly as a user runs it:
  `python -m nocap.result` as its own process, no key in its environment, real KoSIT in Docker, on
  one red invoice (VAT-relevant rule errors) and one green. Exit 0, the full result JSON (equal to
  the in-process result, valid against the contract), every error `unavailable` with KoSIT's message,
  the one "API off" line on stderr and nothing else there.
  [`tests/test_api_off.py`](../tests/test_api_off.py) (`RealEntryPointTest.test_python_m_nocap_result_without_a_key`)
- Proof for both API-off texts, real KoSIT, one broken file (`data/broken/ubl-no-seller-city.xml`,
  one error, BR-DE-3, the red file in [`docs/DEMO.md`](DEMO.md)). As shipped, the user's own
  command: the error is `unavailable`. Then the box for BR-DE-3 is ticked in a copy of the review
  sheet, `nocap.review_sheet` writes a copy of references.json, and the same check reads that
  copy: the error gets the written explanation word for word, `status: ready`,
  `source: reference`, valid against the contract, and nothing else in the result changes. The
  committed references.json and review sheet stay byte-identical.
  [`tests/test_api_off.py`](../tests/test_api_off.py)
  (`WrittenExplanationTest.test_unavailable_as_shipped_written_explanation_once_ticked`)
- The same for the templates, real KoSIT, the 5 broken files with schema/XML errors
  (`ubl-no-invoice-number`, `ubl-german-date-format`, `ubl-truncated`, `ubl-no-payable-amount`,
  `ubl-amount-without-currency`, 6 errors): `unavailable` as shipped; with the 6 template boxes
  ticked in a copy, each error gets its template filled in from
  KoSIT's real masked message, and nothing else in the result changes.
  [`tests/test_api_off.py`](../tests/test_api_off.py)
  (`TemplateExplanationTest.test_unavailable_as_shipped_filled_template_once_ticked`)
- The result headline ("Passes the official format and business rules." etc.) is a fixed template,
  not written by a model. [`backend/nocap/headline.py`](../backend/nocap/headline.py)

## 10. Is the AI part done? The goal, clause by clause

The goal for this part: **clear explanations in both languages, and the app works with the API
off.** Each clause, what proves it on main today, and what only the first recorded model run
([`docs/FIRST_RUN.md`](FIRST_RUN.md)) can prove.

| Clause | Proved today by | Only the recorded run can show |
|---|---|---|
| Explanations in German | An answer without its German half is refused by the schema, and English in the German half is refused by a guard: [`tests/test_explanation.py`](../tests/test_explanation.py) (`DraftTest.test_bad_drafts_are_rejected`), [`tests/test_guards.py`](../tests/test_guards.py) (`BadDraftsTest.test_a_language_missing`) | Whether the model writes German that passes. The German wording is not yet checked by a native speaker ([`docs/DE_REVIEW.md`](DE_REVIEW.md)) |
| ... and in English | The same two tests, the other way round; a ready answer reaches the result in both languages and never changes the verdict: [`tests/test_claude.py`](../tests/test_claude.py) (`EndToEndTest.test_real_file_with_a_fake_api`) | Whether the model writes English that passes |
| Clear | Clear means four parts, every one required: what is wrong, why it matters, what to do (each in DE and EN), and who should fix it: [`tests/test_explanation.py`](../tests/test_explanation.py) (`OutputSchemaTest.test_every_object_is_closed_and_fully_required`). The 43-case eval and its four checks pass on the reference answers: [`tests/test_evaluation.py`](../tests/test_evaluation.py) (`ReferenceTest.test_self_check_passes_every_case`) | The model's score on the 43 cases (the Haiku 5.5 and Opus 5.5 rows in [`docs/EVAL.md`](EVAL.md) are TODO). The references are not yet hand-checked ([`docs/EVAL_REVIEW.md`](EVAL_REVIEW.md)) |
| The app works with the API off | The real command, run as a user runs it, no key, real KoSIT: [`tests/test_api_off.py`](../tests/test_api_off.py) (`RealEntryPointTest.test_python_m_nocap_result_without_a_key`). Every test file NoCap has gives a complete result without a key: [`tests/test_api_off.py`](../tests/test_api_off.py) (`EveryFileWithoutTheApiTest.test_every_result_is_complete`). Today (0 references checked) every error shows KoSIT's own message (`unavailable`); a checked written explanation reaches the result as `source: reference` on a real KoSIT run: [`tests/test_api_off.py`](../tests/test_api_off.py) (`WrittenExplanationTest.test_unavailable_as_shipped_written_explanation_once_ticked`) | Nothing: this clause needs no model. How many errors get a written text with the API off depends on Sreya's review ([`docs/EVAL_REVIEW.md`](EVAL_REVIEW.md)), not on a model |

Also only the recorded run can show: whether prompt caching is really seen (section 8), and the
real cost (the bound in [`docs/EVAL.md`](EVAL.md) "Before recording" is an upper bound, not a
measurement).

## Not yet

- No real API call has been made: the key and spend cap, and what may be sent to Anthropic, are
  Sreya's decisions. Until then everything runs against a fake client, and CI never calls the API.
  What would be sent can be read word for word in [`docs/REQUEST_PREVIEW.md`](REQUEST_PREVIEW.md),
  generated from the code; `python -m nocap.evaluation preview OUT.json` (from `backend/`) writes
  all 49 eval requests, without a key. `python -m nocap.evaluation estimate --json` is a no-network,
  no-key dry run that emits the conservative total and per-case cost bounds.
  [`backend/nocap/evaluation.py`](../backend/nocap/evaluation.py) (`preview`)
- How good the explanations are: the method is ready and runs offline in CI (49
  reference explanations, none hand-checked yet, four plain checks per answer, the API-off fallback as baseline), but no
  model has been scored yet. Recording a model needs the key. [`docs/EVAL.md`](EVAL.md),
  section "How a model is measured"; [`backend/nocap/evaluation.py`](../backend/nocap/evaluation.py)
- The owner command for the first capped Haiku run, from `backend/` in PowerShell after loading the
  key from ignored `.env`, choosing `NOCAP_MODEL=claude-haiku-5-5`, and creating `$out` as described
  in [`docs/FIRST_RUN.md`](FIRST_RUN.md), is
  `..\.venv\Scripts\python.exe -m nocap.evaluation record --real --max-usd 0.44 $out`.
  The run refuses before creating an API client unless both `--real` and a positive `--max-usd`
  are supplied and `ANTHROPIC_API_KEY` is non-empty. The request sends only one finding's rule id,
  step/category/tolerated flag, business-term identifiers and official text, or a masked KoSIT
  schema/XML message; no invoice file or invoice values are sent. Current truth: 0 real calls and
  no money spent in this PR; reference answers are not yet owner-reviewed. The first run still
  requires the owner to provide a key, choose the cap, run it, and review the failures.

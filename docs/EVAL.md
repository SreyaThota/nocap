# Evaluation

Every metric with its test set, baseline and date, including what did NOT beat the baseline.
No numbers here until they have been measured.

## 1. Explanations of validator errors (Claude)

**Question:** when KoSIT reports an error, does the model's plain-language explanation say the
right thing, in both languages, without overstepping?

**Status (2026-12-21): no model has been measured; 0 real API calls in this PR.** The harness is
ready, but the owner has not supplied a key or chosen a spend cap. Everything below is the method
and test set; the only score is the self-check, which tests the eval itself, not a model. Reference
answers remain unreviewed (`TODO(Sreya)`; German review also pending).

### Test set

[`data/eval/references.json`](../data/eval/references.json): **49 cases**, one per distinct prompt
input that our test files produce. A prompt input is exactly what the model is sent for one error
(rule id, step, category, tolerated, business terms, official rule text, or KoSIT's masked message
for schema/XML errors; see [`backend/nocap/prompt.py`](../backend/nocap/prompt.py)). The sources:

- 52 of the 56 broken XML files in [`data/broken`](../data/broken) → 45 inputs (some rules fail in several
  files with the same input, e.g. BR-CO-15 in four); of the other 4, `not-an-invoice` has no error
  and 3 are not in the eval (2 schema codes and the CII BR-E-10 wording, see "What the eval does not
  cover");
- the 4 official KoSIT samples with errors KoSIT tolerates → 4 inputs (BR-CL-10, BR-CL-13, BR-CL-21,
  and BR-CO-16 a second time, now with `tolerated: true`).

`tolerated` is true for an error whose rule the matched KoSIT scenario lowers (`customLevel` in the
pinned configuration's scenarios.xml, read into
[`backend/nocap/tolerated_rules.json`](../backend/nocap/tolerated_rules.json)), so it stays true in a
rejected report too; on all 142 XML files in data/ (86 official, 56 broken) that gives the same flags
as "every error in an accepted report", so no case changed.

The first version had 22; six more broken files (2026-12-01) added eight rules, chosen where the
mistake is about VAT or a German XRechnung field: BR-CO-09, BR-CO-13, BR-CO-17, BR-S-08, BR-S-09,
BR-S-10, BR-DE-4, BR-DE-18. Two more (BR-DE-8 buyer city, BR-DE-9 buyer post code) followed once
the KoSIT/FeRD table (L-19) was re-read: it lists the buyer's full address (BG-8, BT-50..55) on
its own unconditional row under § 14 Abs. 4 Nr. 1 UStG, like the seller's. Adding cases means adding broken files with new rules, not inventing
inputs: a test runs every source through the
pinned KoSIT image and fails if the set of inputs differs from the references in any way.

Each case has a **reference explanation** (who_should_fix_it + what_is_wrong / why_it_matters /
what_to_do in DE and EN), written from the prompt input alone, the same limits the model has.
**Hand-checked by: TODO(Sreya).** German text: TODO(de-review).
To check them in one sitting: [`docs/EVAL_REVIEW.md`](EVAL_REVIEW.md) shows every case with its
input, the reference in both languages and a box to tick (generated from references.json by
`python -m nocap.review_sheet`; a test keeps it equal to the references, ticks and notes aside).

| Case | Category | Tolerated | who_should_fix_it |
|---|---|---|---|
| BR-CL-01 | unclassified | no | sender |
| BR-CL-04 | unclassified | no | sender |
| BR-CL-10-tolerated | unclassified | yes | sender |
| BR-CL-13-tolerated | unclassified | yes | sender |
| BR-CL-21-tolerated | unclassified | yes | sender |
| BR-CO-09 | unclassified | no | sender |
| BR-CO-10 | vat_relevant | no | sender |
| BR-CO-13 | vat_relevant | no | sender |
| BR-CO-14 | vat_relevant | no | sender |
| BR-CO-15 | vat_relevant | no | sender |
| BR-CO-16 | unclassified | no | sender |
| BR-CO-16-tolerated | unclassified | yes | sender |
| BR-CO-17 | vat_relevant | no | sender |
| BR-DE-1 | unclassified | no | sender |
| BR-DE-15 | other_business_rule | no | both |
| BR-DE-16 | vat_relevant | no | sender |
| BR-DE-18 | unclassified | no | sender |
| BR-DE-3 | vat_relevant | no | sender |
| BR-DE-4 | vat_relevant | no | sender |
| BR-DE-7 | unclassified | no | sender |
| BR-DE-8 | vat_relevant | no | sender |
| BR-DE-9 | vat_relevant | no | sender |
| BR-S-02 | vat_relevant | no | sender |
| BR-S-08 | vat_relevant | no | sender |
| BR-S-09 | vat_relevant | no | sender |
| BR-S-10 | unclassified | no | sender |
| CII-DT-097 | unclassified | no | sender |
| PEPPOL-EN16931-R054 | unclassified | no | sender |
| cvc-complex-type.2.2 | format | no | sender |
| cvc-complex-type.2.4.a | format | no | sender |
| cvc-datatype-valid.1.2.1 | format | no | sender |
| generic-error | format | no | sender |

BR-DE-15 (buyer reference, BT-10) is `both`: the sender writes it, but the value is a reference
the buyer gives (the prompt uses this as its example for `both`). BR-DE-8 and BR-DE-9 (the buyer's
city and post code) stay `sender`: the sender already needs the buyer's address to send the
invoice at all, so it is not something only the recipient knows.

### Checks

Scored by [`backend/nocap/evaluation.py`](../backend/nocap/evaluation.py). Each check is a plain rule
you can re-check by reading the answer:

1. **answered**: a draft came back that fits the schema (not cut off, refused or broken JSON).
2. **guards**: the production guards ([`backend/nocap/guards.py`](../backend/nocap/guards.py)) pass
   it: the fixed legal sentence word for word, no rule or BT id that wasn't in the input, no verdict
   on the invoice or its tax effect, German in `de` and English in `en`.
3. **who**: `who_should_fix_it` equals the reference.
4. **grounded**: `what_is_wrong` names what the rule is about, in both languages: one word from each
   `must_mention` group, case-insensitive (e.g. BR-DE-3: "city" / "Ort").

A case passes when all four pass. There is no similarity score (BLEU, embeddings): it would not say
*what* is wrong with an answer, and a word list does.

**What these checks can't see:** whether a sentence is clear, or wrong in a way that still uses the
right words. That needs a person reading the answers next to the references; the report lists
every failing case so that reading starts there.

### How a model is measured

1. Before loading a key, run `python -m nocap.evaluation estimate --json` from `backend/` to get
   the conservative full-run and per-case cost bounds. It has no network path and needs no key.
   `python -m nocap.evaluation preview OUT.json` writes the exact request bodies offline so the
   owner can inspect what would be sent.
2. The exact owner command, from `backend/` in PowerShell after loading the key from ignored `.env`
   and choosing `NOCAP_MODEL=claude-haiku-5-5`, is:

   ```powershell
   ..\.venv\Scripts\python.exe -m nocap.evaluation record --real --max-usd 0.44 $out
   ```

   `--real` is mandatory explicit opt-in; `--max-usd` and a non-empty `ANTHROPIC_API_KEY` are also
   required before an API client is created. One request per case is built by production's
   `nocap.claude.request_body`. The **first** answer is kept raw, before any guard and without
   production's one retry, with tokens, cost (USD) and latency. Up to 49 requests; paid. In this PR,
   this command has not been run: no money was spent and no real call was made.
   Each answer is saved to `<file>.partial` as it arrives; the file gets its real name only when all
   49 are in. If the run stops halfway, `record --real --resume --max-usd N <file>` sends only the
   missing cases, so no answer is paid for twice. A resume cannot increase the partial's original
   cap, and an existing recording is never overwritten.
   Before each request, the hard cap check adds that request's conservative upper bound (including
   all SDK retries) to the accumulated logged costs; an unpriced answer counts at its upper bound.
   The next call is refused if it could exceed the cap. The run also stops and reports immediately
   if accumulated actual/estimated cost reaches the cap. With N at the bound below (0.44 for Haiku
   5.5), the whole recording fits.
   When it ends (finished, resumed or stopped by `--max-usd`), `record` prints mode, cases recorded,
   each outcome, all-check pass rate, logged USD (unpriced answers counted apart), token totals,
   latency, cache tokens, and `prompt cache: seen` or `not seen`. The JSON recording includes
   per-case pass/fail for all four checks and aggregate metrics.
   That last line answers [AI.md section 8](AI.md#8-prompt-caching-does-it-actually-happen).
   The first run, step by step (key, record, resume, score, what to update):
   [FIRST_RUN.md](FIRST_RUN.md).
3. `make eval` scores every recording in `data/eval/recorded/`, offline. CI runs it on every push.
   A recording made for an older `PROMPT_VERSION` is skipped with a note: it says nothing about the
   prompt we ship now.
4. The plan ([decision of 2026-11-29](DECISIONS.md), "Which Claude model"): record Haiku 5.5 and Opus 5.5 on the same 49 cases, keep the
   cheaper one unless it scores clearly worse, and write both numbers here.

Each request sends one finding's rule id, step/category/tolerated flag, business-term identifiers,
official rule text, or a KoSIT schema/XML message with invoice values masked. No invoice file or
invoice values are sent. Raw model explanations and numeric usage data are saved in the local
recording. Logs contain only ids, outcomes, tokens, latency and cost, never a key, prompt, answer,
invoice data or exception message. The machine-readable recording declares mode, provenance, model,
prompt and guards versions, date, case count, every case's check results, and aggregated token,
cost and latency metrics. Fake outputs say `mode: fake`, `provenance: fake_transport`, and
`real_model_score: false`; their human reports explicitly say they are not real-model scores. Only
the opted-in Anthropic client run is labeled `mode: real` and `provenance: anthropic_api`.

#### Before recording: the most it can cost

An **upper bound, not a measurement**: recording Haiku 5.5 on all 49 cases costs at most
**0.44 USD**, Opus 5.5 at most **17.30 USD**, both together at most **17.74 USD**. Every step rounds
up. The token-count API needs a key, so prompt tokens are bounded by bytes: each request counts as
many tokens as its JSON body has UTF-8 bytes (a token is at least one byte; that is 6,957 to 8,137
per request, real prompts are ~1.2k tokens), plus 2,000 for framing and the output-schema
instructions Anthropic adds and we can't see (an assumption, not a measured number). Every prompt
token is priced as a cache write, the dearest input price; every request writes the full 4,096
output tokens; and every case uses all 3 requests the SDK may make (1 + 2 retries), so 147 per model,
each billed. Prices are the pinned table of 2026-12-29.
[`backend/nocap/evaluation.py`](../backend/nocap/evaluation.py) (`recording_cost_bound`,
`FRAMING_TOKENS`), [`backend/nocap/costs.py`](../backend/nocap/costs.py) (`PRICES`). A test
recomputes every number in this paragraph from the code:
[`tests/test_evaluation.py`](../tests/test_evaluation.py) (`test_eval_doc_quotes_the_bound_the_code_gives`).

### Baseline

The fallback is the baseline: with the API off, or when an answer fails a guard, the user sees
KoSIT's own message and no explanation (`unavailable`). That scores **0/49 answered** by definition,
so the real question for a model is not "does it beat 0" but how many of its answers pass all four
checks, and what fails in the rest.

Written explanations do not change that row. With the API off (or when the model gives none), a
reference from this eval can be shown instead, marked `source: reference`
([`backend/nocap/written.py`](../backend/nocap/written.py)), but only for a business-rule case whose
box is ticked in [EVAL_REVIEW.md](EVAL_REVIEW.md), and only on an exact match of the whole model
input. It is not scored here: its answers are the answer key, so it would pass by construction.
Coverage instead: with the API off, **0 of 463** error-level rules get a written explanation today
(0 cases ticked); at most **44 of 463** once all 45 business-rule cases are ticked (BR-CO-16 is two
cases). The 4 schema/XML cases are never shown: their input names one particular file's elements.
Their codes get a template instead, a separate box on the review sheet (6 templates, 0 ticked), see
[AI.md](AI.md) section 9. How often real invoices hit these rules is unknown (no real usage yet). A test recomputes these numbers:
[`tests/test_eval_scope.py`](../tests/test_eval_scope.py) (`WrittenCoverageTest`).

### Results

| Date | What | Prompt | answered | guards | who | grounded | all four |
|---|---|---|---|---|---|---|---|
| 2026-12-01 | References scored as answers (self-check of the eval, not a model) | explain-v1 | 32/32 | 32/32 | 32/32 | 32/32 | 32/32 |
| 2026-12-06 | Same self-check after 6 new cases (BR-27, BR-29, BR-30, BR-62, BR-CL-14, BR-CL-16) | explain-v1 | 38/38 | 38/38 | 38/38 | 38/38 | 38/38 |
| 2026-12-07 | Same self-check after 1 new case (BR-E-10) | explain-v1 | 39/39 | 39/39 | 39/39 | 39/39 | 39/39 |
| 2026-12-07 | Same self-check after 2 new cases (BR-AE-02, BR-AE-04) | explain-v1 | 41/41 | 41/41 | 41/41 | 41/41 | 41/41 |
| 2026-12-07 | Same self-check after 1 new case (BR-O-02) | explain-v1 | 42/42 | 42/42 | 42/42 | 42/42 | 42/42 |
| 2026-12-07 | Same self-check after 1 new case (BR-IC-02) | explain-v1 | 43/43 | 43/43 | 43/43 | 43/43 | 43/43 |
| 2026-12-07 | Same self-check after 1 new case (BR-Z-05) | explain-v1 | 44/44 | 44/44 | 44/44 | 44/44 | 44/44 |
| 2026-12-07 | Same self-check after 2 new cases (BR-DEC-23, UBL-DT-01) | explain-v1 | 46/46 | 46/46 | 46/46 | 46/46 | 46/46 |
| 2026-12-07 | Same self-check after 1 new case (CII-SR-455) | explain-v1 | 47/47 | 47/47 | 47/47 | 47/47 | 47/47 |
| 2026-12-07 | Same self-check after 1 new case (UBL-SR-34) | explain-v1 | 48/48 | 48/48 | 48/48 | 48/48 | 48/48 |
| 2026-12-08 | Same self-check after 1 new case (BR-DEX-03) | explain-v1 | 49/49 | 49/49 | 49/49 | 49/49 | 49/49 |
| — | claude-haiku-5-5 | — | TODO: not measured (no API key) | | | | |
| — | claude-opus-5-5 | — | TODO: not measured (no API key) | | | | |

The self-check proves the references, the word lists and the production guards agree with each
other. If a guard gets stricter and rejects a reference, CI fails before any model is blamed.

### What the eval does not cover

49/49 above says nothing about the rules that have no case. Counted from
[`backend/nocap/rule_texts.json`](../backend/nocap/rule_texts.json) (every rule of the pinned
XRechnung configuration, read out of the validator image), the 49 cases and
[`data/broken/cases.json`](../data/broken/cases.json); a test recomputes every number here
([`tests/test_eval_scope.py`](../tests/test_eval_scope.py)), so it fails when a case or the
configuration changes and this section doesn't.

- **463** rules in the pinned configuration can report an error (flag `fatal`, which KoSIT reports
  as an error; BR-51 is fatal in one syntax and a warning in the other and counts once). The
  other 1,183 rules only ever report a warning or information.
- **463 of 463** have an official text in rule_texts.json. That is by construction, not by effort:
  the file is read out of the same configuration. Schema and XML errors (`cvc-*`, `generic-error`)
  have no rule text at all; the model only sees KoSIT's masked message for those.
- **44 of 463** (10 %) error-level rules are exercised by the eval: the 49 cases are 45 rule inputs
  for 44 rules (BR-CO-16 twice, with and without `tolerated`), plus the 4 schema/XML inputs.
  data/broken alone triggers 41 of them; the other 3 (BR-CL-10, BR-CL-13, BR-CL-21) come from
  official samples where KoSIT tolerates them.
- **41 of 463** error-level rules are triggered by data/broken, the test files (the eval is a subset of
  them). Every one of these 41 has an eval case. The last one got its case on 2026-12-08: BR-DEX-03
  (a sub invoice line without its VAT information, on an XRechnung Extension invoice; one UBL file,
  one deletion from the official extension sample 04.02a; the first case for the BR-DEX family, which
  only fires on the extension, see the broken README). The ten before it got theirs on 2026-12-07: UBL-SR-34
  (a second note on an invoice line, which the UBL schema allows and the UBL syntax rule does not; one
  UBL file, one edit from 01.01a; the first case for the UBL-SR family), CII-SR-455
  (a second contact for the seller, which the CII schema allows and the CII syntax rule does not; one
  CII file, one edit from 01.01a, and a ZUGFeRD EN 16931 PDF of it (plus BT-24); the first case for the CII-SR family), BR-DEC-23
  and UBL-DT-01 (an invoice line net amount with 3 decimals, quantity x price not rounded to cents;
  one UBL file, one edit from 03.01a, and for BR-DEC-23 also its CII twin and a ZUGFeRD EN 16931 PDF of it (plus BT-24); the first case for the BR-DEC family), BR-Z-05
  (VAT rate 19 on an invoice line with VAT category Z (zero rated); a UBL file, its CII twin and a ZUGFeRD EN 16931 PDF, each one edit from
  03.06a, the PDF plus BT-24), BR-IC-02
  (VAT category K (intra-community supply) without the buyer VAT identifier; a UBL file, its CII twin and a ZUGFeRD EN 16931 PDF
  of the CII file, each 6 edits away from 01.01a (7 for the PDF, which also changes BT-24), because no official XRechnung sample has K), BR-O-02 (a
  seller VAT identifier on an invoice with VAT category O (not subject to VAT); a UBL file and its
  CII twin), BR-E-10 (a
  VAT breakdown with VAT category E (exempt) and no exemption reason) and BR-AE-02 + BR-AE-04 (VAT
  category AE (reverse charge) without the buyer VAT identifier; a UBL file and its CII twin each fail both, see the broken
  README), each one edit from an official sample. The 6 before them (BR-27, BR-29, BR-30, BR-62, BR-CL-14, BR-CL-16) got theirs on 2026-12-06: BR-27, BR-29, BR-30 and BR-62 are the first files for the
  core BR family; BR-CL-16 (a payment means code not in its code list) comes from one of the two
  broken ZUGFeRD files (BR-30 is the other); BR-CL-14 is a three-letter country code. Their
  references, like the last eleven, were written the same way as the first 32 (rule id and official text only)
  and, like them, wait for Sreya's tick on [EVAL_REVIEW.md](EVAL_REVIEW.md).
- Schema errors are not among the 463 (they have no rule). data/broken has 2 files for schema codes
  that no case covers, `cvc-complex-type.2.4.b` and `cvc-complex-type.4`; `NOT_IN_EVAL` in
  [`tests/test_evaluation.py`](../tests/test_evaluation.py) lists them. They have a template
  instead (2026-12-06, [AI.md](AI.md) section 9), whose example is KoSIT's real masked message, and
  a test fails if KoSIT's message changes
  ([`tests/test_api_off.py`](../tests/test_api_off.py), `TemplateExplanationTest`).
- One broken file hits a rule that has a case, but not with that case's input:
  `cii-exempt-without-reason` (2026-12-07) fails BR-E-10 like the UBL file, and KoSIT's CII rule
  text says "VAT Breakdown" where the UBL one says "VAT breakdown"; nothing else differs. The input
  is the exact rule text, so it is not the same case, and once the BR-E-10 reference is ticked the
  CII file still gets no written explanation. `OTHER_WORDING` in
  [`tests/test_evaluation.py`](../tests/test_evaluation.py) pins that only the letter case differs.

A family is the rule id up to its number (BR-DE-15 → BR-DE). 25 families have error-level rules, 17 have a case.
The five largest with **no case at all**, each with its first rule's official text:

| Family | Error-level rules | First rule (official text) |
|---|---|---|
| BR-AF | 10 | [BR-AF-01]-An Invoice that contains an Invoice line (BG-25), a Document level allowance (BG-20) or a Document level charge (BG-21) where the VAT category code (BT-151, BT-95 or BT-102) is "IGIC" shall contain in the VAT breakdown (BG-23) at least one VAT category code (BT-118) equal with "IGIC". |
| BR-AG | 10 | [BR-AG-01]-An Invoice that contains an Invoice line (BG-25), a Document level allowance (BG-20) or a Document level charge (BG-21) where the VAT category code (BT-151, BT-95 or BT-102) is "IPSI" shall contain in the VAT breakdown (BG-23) at least one VAT category code (BT-118) equal with "IPSI". |
| BR-G | 10 | [BR-G-01]-An Invoice that contains an Invoice line (BG-25), a Document level allowance (BG-20) or a Document level charge (BG-21) where the VAT category code (BT-151, BT-95 or BT-102) is "Export outside the EU" shall contain in the VAT breakdown (BG-23) exactly one VAT category code (BT-118) equal with "Export outside the EU". |
| BR-DE-CVD | 7 | [BR-DE-CVD-01] Das Element {name()} "Contract reference" (BT-12) muss übermittelt werden. |
| BR-B | 2 | [BR-B-01]-An Invoice where the VAT category code (BT-151, BT-95 or BT-102) is “Split payment” shall be a domestic Italian invoice. |

All five stay in this table. No file is planned for BR-AF, BR-AG, BR-G or BR-B; for BR-DE-CVD a
measurement is queued (its row). Each family's rule texts are
only about one kind of invoice; the code or gate is the one the pinned KoSIT schematron checks. The
test in the last column fails when that fact or the reason changes.

| Family | Rule texts only about | Why no file | Pinned by |
|---|---|---|---|
| BR-AF | VAT category "IGIC" (code L) | No XML in data/ uses L. | `NoSampleForAFamilyTest` |
| BR-AG | VAT category "IPSI" (code M) | No XML in data/ uses M. | `NoSampleForAFamilyTest` |
| BR-G | VAT category "Export outside the EU" (code G: `cbc:ID` = 'G' in UBL, `ram:CategoryCode` = 'G' in CII) | No XML in data/ uses G; [PROBLEM.md](PROBLEM.md) has no fact on who receives such invoices. | `NoSampleForExportTest` |
| BR-DE-CVD | A CVD invoice: every rule is gated by `$isCVD` (BT-24 = the CVD id below) | No file yet: BR-CL-13 no longer blocks one (it stays tolerated per scenario, below); a measurement is queued. | `NoFileForCvdTest`, `test_br_de_cvd_only_fires_on_cvd_and_br_cl_13_has_no_cvd_scheme` |
| BR-B | VAT category "Split payment" (code B: `cbc:ID` = 'B' in UBL, `ram:CategoryCode` = 'B' in CII); BR-B-01: "shall be a domestic Italian invoice" and compares the country codes with 'IT' | No XML in data/ uses B; [PROBLEM.md](PROBLEM.md) has no fact on who receives such invoices. | `NoSampleForSplitPaymentTest`, `test_br_b_only_fails_on_vat_category_b` |

The tests are in [`tests/test_eval_scope.py`](../tests/test_eval_scope.py) (classes) and
[`tests/test_rule_map.py`](../tests/test_rule_map.py) (the two `test_br_*` methods, with Docker).
The VAT category codes in data/samples and data/broken are AE, E, K, O, S, Z, so for BR-AF and BR-AG
there is no official file in which one changed value could break them.

BR-DE-CVD: the CVD id is
`urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0#compliant#urn:xeinkauf.de:kosit:xrechnung:cvd_0.9`.
BR-DE-CVD-03 asks for an item classification identifier (BT-158) with the scheme identifier 'CVD',
and BR-CL-13 wants that scheme identifier from the UNTDID 7143 list, which in the pinned schematron
has no 'CVD'. So both official CVD samples (02.01a, UBL and CII) are accepted with BR-CL-13 as a
tolerated error, and a copy of either with one BR-DE-CVD mistake still has BR-CL-13. Both CVD
scenarios in the pinned scenarios.xml lower BR-CL-13, so it stays marked tolerated when KoSIT
rejects the copy: its prompt input is the existing BR-CL-13-tolerated case, not a second full
error.

BR, the core EN 16931 rules (mandatory fields such as the invoice number), is still mostly a gap,
though it now has cases and so is not in the table: a broken file that removes a mandatory field
can hit the XML schema first (no invoice number in UBL is `cvc-complex-type.2.4.a`, not BR-02), so
the BR rule never fires. data/broken now has a file for 4 of its 58 rules, each a value that is
there but wrong (a negative item price, an invoicing period and a line period that end before they
start, a seller e-address without its scheme), so the schema passes and the BR rule is what fails.
The cases were chosen for VAT and German XRechnung fields (above), not for breadth, so a score on
these 49 says how a model explains *those* rules, not KoSIT's errors in general. The same goes for
VAT categories: data/broken has a file for S, E, AE, O, K (K synthetic, 6 edits from 01.01a) and Z, and none for
G, L or M (table and
reasons in the [broken README](../data/broken/README.md#vat-categories-with-a-broken-file)).

### What did not work / limits

- The first version had fewer cases than planned (22, not ~30), because the test files only
  produced 22 distinct inputs. Six new broken files brought it to 30, two buyer-address files to 32,
  references for the 6 rules of the core-BR and code-list files to 38, the exempt-VAT file (BR-E-10)
  to 39, the reverse-charge file (BR-AE-02, BR-AE-04) to 41, the not-subject-to-VAT file (BR-O-02) to 42, the intra-community file (BR-IC-02) to 43, the zero-rated file (BR-Z-05) to 44, the three-decimals file (BR-DEC-23, UBL-DT-01) to 46, the two-seller-contacts file (CII-SR-455) to 47, the two-notes-on-a-line file (UBL-SR-34) to 48, the extension sub-line file (BR-DEX-03) to 49.
- A wrong amount can pass. KoSIT's BR-S-08 check accepts a taxable amount per VAT rate that is less
  than 1.00 off the sum of the lines: a breakdown 0.10 too high passed the pinned validator, 1.00
  too high failed (data/broken/README.md). The eval only has mistakes KoSIT reports.
- Four of the 49 are schema/XML errors where the model sees only KoSIT's masked message, never a
  rule text; these are the hardest to explain without guessing.
- The references are written by the same team that wrote the guards. Until Sreya has checked them
  (and a native speaker the German), they are a consistency check, not ground truth.

## 2. Model comparison (Phase F)

**Question:** which model should write the explanations, and does a shorter prompt hold up? Three
models on the same 49 cases, each with two prompt versions, scored the same way.

**Status (2026-12-29): no model has been measured; 0 real API calls.** The harness runs end to end
with fake models only (`python -m nocap.compare selftest`, in CI). Every number below the fake
table is empty until Sreya runs [COMPARE_RUN.md](COMPARE_RUN.md) once.

### What is compared

| Role | Model spec | Why this one |
|---|---|---|
| frontier | `anthropic:claude-opus-5-6` | the most capable model at a price per answer we can still log |
| small | `anthropic:claude-haiku-5-5` | the production default (decision of 2026-11-29) |
| open weights | `local:<model>` (e.g. `local:qwen3:8b` through Ollama) | runs on Sreya's laptop: no sign-up, no bill, no data leaves the machine |

Prompt versions ([`backend/nocap/compare.py`](../backend/nocap/compare.py), `PROMPTS`): `explain-v1`
(what production sends) and `explain-v1-terse` (the same plus one paragraph asking for one or two
short sentences per field). The terse one is there because, once the system prompt is cached,
output tokens are most of the cost.

### What each answer gets

1. The four checks of section 1 (answered, guards, who, grounded).
2. An LLM judge ([`backend/nocap/judge.py`](../backend/nocap/judge.py), `judge-v1`): four yes/no
   questions, the same rubric Sreya scores by hand:

```
1. correct: everything the answer says about the rule agrees with the official rule text or KoSIT
   message in the input. Nothing in it contradicts the input.
2. complete: it says what is wrong, why it matters and what to do, in German and in English, and
   names who should fix it.
3. grounded: it uses only the rule id, business terms, field names and rule text given in the
   input. It invents no other rule, field, value, amount, law or deadline.
4. clear: a small business owner who has never read an e-invoice standard could act on it without
   asking what a word means.
```

3. Logged per answer: input, output and cache tokens, cost in USD (the pinned table of
   2026-12-29, `nocap.costs`), latency. The report gives p50/p95 latency (nearest rank, a value
   that really occurred) and the share of prompt tokens read from the cache.

The judge is a model too. It is trusted only as far as it agrees with Sreya: `compare sheet` picks
20 answers spread over every model and prompt (models hidden as A1..A20), Sreya ticks the same four
questions, and `compare agreement` gives agreement and Cohen's kappa per question. With 20
answers a kappa is a rough sign, not a measurement to two decimals. When the judge is Opus and
the answer is Opus, it may favour its own wording; the report names the judge.

### Results

Fake run (`python -m nocap.compare selftest`, 2026-12-29). This tests the harness, **not a model**:
`fake:reference` answers with the references, `fake:broken` breaks every fifth answer (not JSON) and
every third `who`. The fake judge says yes to everything, which is exactly why the agreement check exists.

| Model | Prompt | answered | guards | who | grounded | all four | judge |
|---|---|---|---|---|---|---|---|
| fake:broken | explain-v1 | 39/49 | 39/49 | 26/49 | 39/49 | 26/49 | 39/39 |
| fake:reference | explain-v1 | 49/49 | 49/49 | 49/49 | 49/49 | 49/49 | 49/49 |

| Model | Prompt | all four | judge | USD/case | p50 ms | p95 ms | cache read |
|---|---|---|---|---|---|---|---|
| claude-opus-5-6 | both | not measured | | | | | |
| claude-haiku-5-5 | both | not measured | | | | | |
| local open-weight | both | not measured | | | | | |
| Judge vs Sreya (20 answers) | | not measured | | | | | |

## 3. Correction-request drafts (Phase G)

**Question:** is the email NoCap drafts correct, complete and polite enough to send as it is?

**Status (2026-12-29): not scored. No model has written a draft.** [AGENT_REVIEW.md](AGENT_REVIEW.md)
holds 20 drafts for 20 broken files from data/broken (the first 20 in cases.json with errors). They
come from the template through the fake model, so they measure the template, not a model. The
checks every draft must pass before it is shown (names every reported error and no other rule,
placeholders only, "Sie") pass for both languages on every broken file with errors
(`tests/test_agent.py`, `test_the_template_passes_its_own_checks_for_every_broken_file`).

| Date | Drafts from | correct | complete | polite | would send as-is |
|---|---|---|---|---|---|
| — | template (fake model) | not scored | | | |
| — | a real model | not run | | | |

## 4. Upload classifier (Phase H)

**Question:** can a small learned model tell what kind of file was uploaded better than the rules
in `nocap.formats`?

**Answer (2026-12-29): no, not where the rules decide.** Logistic regression has the higher macro-F1 (0.915 against 0.801), and all of that
difference comes from one class. The learned models only win on telling a
PDF that is not an invoice from a PDF invoice without XML, which the rules do not try (they never
read the PDF picture), and that win rests on one narrow kind of non-invoice PDF. **The data is too
small to trust**: 315 files from 97 templates, the test set has 106 files from 27 templates, and
three classes (MINIMUM, BASIC-WL, BASIC) have no test file at all. Nothing is switched on.

Run: `ml/.venv/Scripts/python ml/dataset.py` then `ml/.venv/Scripts/python ml/train.py`
(ml/README.md). Numbers below are copied from `ml/results.json`; `tests/test_ml.py` fails if they
differ. Data: [ml/DATASHEET.md](../ml/DATASHEET.md).

Test files per class: UBL 42, CII 28, EN16931 10, EXTENDED 5, PDF no XML 10, not invoice 11; MINIMUM, BASIC-WL, BASIC 0.
Macro-F1 is over the classes present in the test set; the 95 % interval is a bootstrap over test
files (106 files, 2,000 resamples), so it ignores that files of one template are alike and is
too narrow.

| Method | Macro-F1 | 95 % CI | UBL | CII | EN16931 | EXTENDED | PDF no XML | not invoice |
|---|---|---|---|---|---|---|---|---|
| rules (nocap.formats) | 0.801 | 0.745–0.865 | 0.98 | 1.00 | 1.00 | 1.00 | 1.00 | 0.09 |
| logistic regression, seed 0 | 0.915 | 0.842–0.968 | 1.00 | 1.00 | 0.40 | 1.00 | 1.00 | 1.00 |
| logistic regression, seed 1 | 0.915 | 0.841–0.969 | 1.00 | 1.00 | 0.40 | 1.00 | 1.00 | 1.00 |
| logistic regression, seed 2 | 0.915 | 0.839–0.967 | 1.00 | 1.00 | 0.40 | 1.00 | 1.00 | 1.00 |
| MiniLM + head, seed 0 | 0.879 | 0.784–0.958 | 1.00 | 1.00 | 0.50 | 1.00 | 1.00 | 0.91 |
| MiniLM + head, seed 1 | 0.879 | 0.781–0.961 | 1.00 | 1.00 | 0.50 | 1.00 | 1.00 | 0.91 |
| MiniLM + head, seed 2 | 0.800 | 0.762–0.825 | 1.00 | 1.00 | 1.00 | 0.00 | 1.00 | 1.00 |

Recall per class in the last six columns.

- **Rules** are right on every format question except one: they call every PDF without XML a "PDF
  invoice without XML", so 10 of 11 non-invoice PDFs (FeRD validation reports) are wrong. The one
  UBL miss is `ubl-truncated.xml`, which is not well-formed; production still sends it to KoSIT.
- **Logistic regression** (TF-IDF character 3–5-grams, `class_weight=balanced`) gets the
  non-invoices right but calls 5 of 10 EN 16931 PDFs "CII XML" and 1 "BASIC": the profile is one
  field, and the rest of the text is the same CII XML. Its three seeds give the same result: the
  solver is deterministic, so the seed changes nothing.
- **MiniLM + head** (frozen all-MiniLM-L6-v2, 384→64→9 head, dropout 0.3, AdamW weight decay
  0.01, early stopping on held-out training groups) confuses EN 16931 and EXTENDED: seeds 0 and 1
  call 5 of 10 EN 16931 files EXTENDED, seed 2 calls all 5 EXTENDED files EN 16931. The seed
  changes which class fails, which says the head is not learning the profile.
- What a model could add: a yes/no "is this PDF an invoice at all" check for files with no XML,
  next to the rules. It needs real non-invoice uploads to train and test on, which NoCap does not
  have.

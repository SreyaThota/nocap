# Evaluation

Every metric with its test set, baseline and date, including what did NOT beat the baseline.
No numbers here until they have been measured.

## 1. Explanations of validator errors (Claude)

**Question:** when KoSIT reports an error, does the model's plain-language explanation say the
right thing, in both languages, without overstepping?

**Status (2026-12-01): no model has been measured.** There is no API key yet, so no real answer
exists. Everything below is the method and the test set; the only number is the self-check, which
tests the eval itself, not a model.

### Test set

[`data/eval/references.json`](../data/eval/references.json): **22 cases**, one per distinct prompt
input that our test files produce. A prompt input is exactly what the model is sent for one error
(rule id, step, category, tolerated, business terms, official rule text, or KoSIT's masked message
for schema/XML errors; see [`backend/nocap/prompt.py`](../backend/nocap/prompt.py)). The sources:

- the 18 broken files in [`data/broken`](../data/broken) → 18 inputs (some rules fail in several
  files with the same input, e.g. BR-CO-15 in three);
- the 4 official KoSIT samples with errors KoSIT tolerates → 4 inputs (BR-CL-10, BR-CL-13, BR-CL-21,
  and BR-CO-16 a second time, now with `tolerated: true`).

The task asked for about 30; 22 is how many distinct inputs these files produce. Adding cases means
adding broken files with new rules, not inventing inputs: a test runs every source through the
pinned KoSIT image and fails if the set of inputs differs from the references in any way.

Each case has a **reference explanation** (who_should_fix_it + what_is_wrong / why_it_matters /
what_to_do in DE and EN), written from the prompt input alone, the same limits the model has.
**Hand-checked by: TODO(Sreya).** German text: TODO(de-review).

| Case | Category | Tolerated | who_should_fix_it |
|---|---|---|---|
| BR-CL-01 | unclassified | no | sender |
| BR-CL-04 | unclassified | no | sender |
| BR-CL-10-tolerated | unclassified | yes | sender |
| BR-CL-13-tolerated | unclassified | yes | sender |
| BR-CL-21-tolerated | unclassified | yes | sender |
| BR-CO-10 | vat_relevant | no | sender |
| BR-CO-14 | vat_relevant | no | sender |
| BR-CO-15 | vat_relevant | no | sender |
| BR-CO-16 | unclassified | no | sender |
| BR-CO-16-tolerated | unclassified | yes | sender |
| BR-DE-1 | unclassified | no | sender |
| BR-DE-15 | other_business_rule | no | both |
| BR-DE-16 | vat_relevant | no | sender |
| BR-DE-3 | vat_relevant | no | sender |
| BR-DE-7 | unclassified | no | sender |
| BR-S-02 | vat_relevant | no | sender |
| CII-DT-097 | unclassified | no | sender |
| PEPPOL-EN16931-R054 | unclassified | no | sender |
| cvc-complex-type.2.2 | format | no | sender |
| cvc-complex-type.2.4.a | format | no | sender |
| cvc-datatype-valid.1.2.1 | format | no | sender |
| generic-error | format | no | sender |

BR-DE-15 (buyer reference, BT-10) is `both`: the sender writes it, but the value is a reference
the buyer gives (the prompt uses this as its example for `both`).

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

1. `ANTHROPIC_API_KEY=… NOCAP_MODEL=… python -m nocap.evaluation record ../data/eval/recorded/<model>-<date>.json`
   (from `backend/`): one request per case, built by the same code as production
   (`nocap.claude.request_body`). The **first** answer is kept raw, before any guard and without
   production's one retry, with tokens, cost (USD) and latency. 22 requests; paid.
2. `make eval` scores every recording in `data/eval/recorded/`, offline. CI runs it on every push.
   A recording made for an older `PROMPT_VERSION` is skipped with a note: it says nothing about the
   prompt we ship now.
3. The plan ([decision of 2026-11-29](DECISIONS.md), "Which Claude model"): record Haiku 5.5 and Opus 5.5 on the same 22 cases, keep the
   cheaper one unless it scores clearly worse, and write both numbers here.

### Baseline

The fallback is the baseline: with the API off, or when an answer fails a guard, the user sees
KoSIT's own message and no explanation (`unavailable`). That scores **0/22 answered** by definition,
so the real question for a model is not "does it beat 0" but how many of its answers pass all four
checks, and what fails in the rest.

### Results

| Date | What | Prompt | answered | guards | who | grounded | all four |
|---|---|---|---|---|---|---|---|
| 2026-12-01 | References scored as answers (self-check of the eval, not a model) | explain-v1 | 22/22 | 22/22 | 22/22 | 22/22 | 22/22 |
| — | claude-haiku-5-5 | — | TODO: not measured (no API key) | | | | |
| — | claude-opus-5-5 | — | TODO: not measured (no API key) | | | | |

The self-check proves the references, the word lists and the production guards agree with each
other. If a guard gets stricter and rejects a reference, CI fails before any model is blamed.

### What did not work / limits

- Fewer cases than planned (22, not ~30): the test files only produce 22 distinct inputs. More need
  new broken files with new rules.
- Four of the 22 are schema/XML errors where the model sees only KoSIT's masked message, never a
  rule text; these are the hardest to explain without guessing.
- The references are written by the same team that wrote the guards. Until Sreya has checked them
  (and a native speaker the German), they are a consistency check, not ground truth.

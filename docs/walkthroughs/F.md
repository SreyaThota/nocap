# Phase F: AI that can be measured and cannot overspend

Built on 29 Dec 2026 while Sreya was away, on branch `phase/f-ai-eval` (stacked on
`phase/e-deploy`, PR #134). **No real model was asked and no key was used.** Every number in this
file comes from a command run with fake models or from offline code; each says which.

## How the pieces fit

```
upload → worker → ClaudeExplainer ─┬─ Pauses: this rule failed in the last 24 h? → unavailable, no call
                                   ├─ Budget: reserve the request's worst case; no room → "capped", no call
                                   └─ Claude → real cost replaces the reservation

python -m nocap.compare ─ providers (anthropic / local / fake) × 2 prompts × 49 cases
                        ├─ the eval's four checks per answer
                        ├─ judge (another model, fixed rubric)
                        └─ 20 answers for Sreya → agreement with the judge
```

## What was built

### 1. The hard monthly cap (`backend/nocap/spend.py`)
Before every request the worker books that request's upper bound in a `claude_spend` row for the
month, with one `UPDATE ... WHERE spent + bound <= cap`, so two workers can never both take the last
euro. When the answer arrives the bound is swapped for the real cost; if nothing fits, the outcome is
`capped` and no request is sent.
The cap is `NOCAP_CLAUDE_CAP_EUR` (default 10) × `NOCAP_USD_PER_EUR`; the rate has no default, and a
worker with a key but no rate refuses to start, so it can never run uncapped.

### 2. The 24-hour pause, P4-01 (`DbPauses`)
A rule input the model failed on (error, cut off, failed guards twice) is stored for 24 hours under
the same key as the explanation cache, and asked again only after that. A `capped` answer does not
pause the rule: running out of money says nothing about the rule.

### 3. The deploy check accepts a key now (`scripts/check_production_secrets.py`)
Phase E refused every key until 1 and 2 existed. It now accepts one only with a rate, a cap of at
most 10 EUR and a model with a price, because the cap can't count an unpriced model.

### 4. One interface for three kinds of model (`backend/nocap/providers.py`)
Claude, an open-weight model behind an OpenAI-compatible server (e.g. Ollama on the laptop, standard
library HTTP only), and a fake all return the same `Reply`. The comparison never knows which model it
talks to, so adding a fourth is one class.

### 5. The judge (`backend/nocap/judge.py`)
Four yes/no questions (correct, complete, grounded, clear), fixed text, quoted in EVAL.md and checked
by a test. Yes/no so that a person's answer can be compared one to one with the judge's.

### 6. The comparison (`backend/nocap/compare.py`)
`run` asks every model × prompt × case, writes one JSON line per answer as it arrives (so a stopped
run resumes without paying twice), and stops before `--max-usd`. `report` gives the four checks,
the judge, tokens, cache-read share, USD and p50/p95 latency; `sheet` and `agreement` handle the 20
hand scores and Cohen's kappa. `make eval` runs `selftest` (fake models) in CI.

## How to run it on the laptop

```powershell
cd backend
..\.venv\Scripts\python.exe -m nocap.compare selftest
```

The real run, step by step: [docs/COMPARE_RUN.md](../COMPARE_RUN.md).

## Checks, with the real output

`python -m nocap.compare selftest` (from `backend/`, 29 Dec), fake models only:

```
| fake:broken | explain-v1 | 39/49 | 39/49 | 26/49 | 39/49 | 26/49 | 39/39 | 48682 | 9713 | 0% | 0 | 0.000000 | 5 | 5 |
| fake:broken | explain-v1-terse | 39/49 | 39/49 | 26/49 | 39/49 | 26/49 | 39/39 | 49940 | 9713 | 0% | 0 | 0.000000 | 5 | 5 |
| fake:reference | explain-v1 | 49/49 | 49/49 | 49/49 | 49/49 | 49/49 | 49/49 | 48682 | 12079 | 0% | 0 | 0.000000 | 5 | 5 |
| fake:reference | explain-v1-terse | 49/49 | 49/49 | 49/49 | 49/49 | 49/49 | 49/49 | 49940 | 12079 | 0% | 0 | 0.000000 | 5 | 5 |

FAKE: rows marked fake come from nocap.providers.FakeProvider. They test the harness, not a model.
selftest passed
```

The broken fake gets 26/49 because it breaks every fifth answer (10 not JSON) and every third `who`
(13 more). The fake judge says yes to all 39 answers it sees, including the 13 with the wrong `who`:
that is the reason a judge is only trusted after the agreement check.

Offline cost bounds (a script calling `compare.request_bound` over all 49 cases, 29 Dec), USD:
Opus 5.6 49 × 2 prompts **34.66**, Haiku 5.5 49 × 2 **0.87**, Opus 5.6 judging 49 answers **10.59**.
Upper bounds, not costs.

Tests: `python -m unittest test_spend test_compare` → `Ran 35 tests ... OK`. The quick suite
(`python tests/ci.py --fast`, 29 Dec): `925 run, OK, 8 known local skips, 32 slow tests left to CI`,
240 s. `mypy` (strict, from
`backend/`): `Success: no issues found in 135 source files`.

## Choices I made that you did not decide

- The cap books each request's worst case first and settles after (DECISIONS.md, 29 Dec).
- The cap is in EUR with a rate you set by hand; no rate, no start (DECISIONS.md, 29 Dec).
- The three models: Opus 5.6 (frontier), Haiku 5.5 (small, production default), a local
  open-weight model via Ollama (DECISIONS.md, 29 Dec). Sonnet 5.6 is priced but not in the default
  list; add `anthropic:claude-sonnet-5-6` to `--models` if you want the middle one.
- The second prompt version is "terse": one added paragraph asking for shorter fields.
- The judge is Opus 5.6 by default and uses yes/no questions, not a scale.
- A `capped` answer does not pause the rule; any other failure does.
- The secret check allows at most 10 EUR, the amount you decided on 27 Dec.
- A Phase E bug found here (`scripts/ghcr_prune.py` missing from the mypy list, which fails CI)
  was fixed on `phase/e-deploy` (d0007b6) and merged into this branch.

## Not done

- No real model has been measured; EVAL.md section 2 has no real numbers. Blocked on you
  (key, spend amount, local model): docs/COMPARE_RUN.md.
- The cap and the pause have never run against the real API or on the server; tested with fakes
  and SQLite only (not tested on PostgreSQL in this phase, though the migration is the same code).
- The OpenAI-compatible provider is tested against a fake HTTP server, never against Ollama.
- The 20 hand scores and the judge agreement do not exist yet.
- Nothing fetches an exchange rate; when it moves, the cap moves until you update it.

## Interview questions

1. Why does the cap book a request's worst-case cost before sending it, instead of adding the real
   cost afterwards? What goes wrong with the second way when two workers run at once?
2. Your judge says yes to almost everything. How would you find out, and what would you do then?
3. Why is the open-weight model's latency in your table not comparable with Claude's, and what would
   you need to make it comparable?
4. A rule fails once because of a short API outage and then stays unexplained for a day. Was the
   24-hour pause the right trade, and what would you change after a month of real data?
5. With 49 cases, how big a difference between two models would you need before you believed one
   is better? What would you add to the eval to be more sure?

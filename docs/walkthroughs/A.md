# Phase A: freeze and audit

Branch `phase/a-freeze`, 8 Dec 2026.

## Why this phase

The checking engine works, but nobody outside this repo can use it: there is no server, no web
app and no live link. For 12 days the work went into one more broken test file after another,
because the old task queue kept producing that kind of task. Phase A stops that queue, writes down
honestly what works and what does not, and makes the local test run fast enough to use after every
small step in the product phases. Without a fast run, each step of Phase C would either wait
9 to 13 minutes for the tests or skip them.

## What was built

### 1. The old task queue is switched off

The two Windows scheduled tasks that ran the hourly work are disabled, the private task board is
marked retired, and every task that was still open is in [docs/BACKLOG.md](../BACKLOG.md) with
its old id. Disabling (not deleting) the tasks keeps the decision reversible, and moving the queue
into one public file means nothing is lost when the private board is no longer read.

Unfinished design notes from the old frontend folder were saved as a local commit (cdff49f on
`fe/p0-12`) before that folder can be removed, because Phase D needs them.

### 2. A backlog instead of a queue

[docs/BACKLOG.md](../BACKLOG.md) lists each open task once: frozen (not planned), or moved to the
phase whose brief now covers it. A queue tells you what to do next; a backlog only remembers, which
is what a frozen test set needs.

### 3. `make test-fast`

[tests/ci.py](../../tests/ci.py) has a `@slow` marker. `python tests/ci.py --fast` (what
`make test-fast` runs) skips every test marked slow and allows no other new skip; CI ignores
`--fast`, so CI still runs every test. The rule "slow may only skip in a fast local run" lives in
the runner, in one place, with its own tests in [tests/test_ci.py](../../tests/test_ci.py).

Which tests are slow was measured, not guessed: one full run that recorded the time of every
test and every class setup (791 s for 695 tests, 8 Dec). Marked slow (14 classes and 1 test,
25 tests in all):

| Marked slow | Time | Why it is slow |
|---|---|---|
| `test_kosit.RunKositManyTest` | 100 s | compares the batch run with one container per broken file |
| `test_broken.BrokenPdfTest`, the real result path only | 86 s | a full check per broken PDF |
| `test_validator.KositValidatorTest` | 85 s | every official sample through the validator |
| `test_api_off.EveryFileWithoutTheApiTest` | 76 s | every file through the check without the API (setup) |
| `test_tolerated_rules.FromImageTest` | 75 s | rebuilds the tolerated-rule list from the image |
| `test_api_off.WrittenExplanationTest` | 36 s | real validator runs before and after ticking |
| `test_ubl.CreditNoteKositTest` | 35 s | builds the image, one validator run |
| `test_api_off.RealEntryPointTest` | 31 s | `python -m nocap.result` as a subprocess, with Docker |
| `test_samples.SampleValidationTest` | 29 s | every official sample (setup) |
| `test_rule_texts.GeneratedFromImageTest` | 28 s | rule texts read out of the image |
| `test_schema_names.GeneratedFromImageTest` | 14 s | schema names read out of the image |
| `test_result.RealValidatorTest` | 12 s | end to end with the real validator |
| `test_cli.UsageErrorTest` | 11 s | about 30 Python subprocesses |
| `test_prompt_official.EveryOfficialInvoiceTest` | 32 s | every official invoice through the validator (setup) |
| `test_example_sources.RecordedReportsAreCurrentTest` | 10 s | one container per malformed file (setup) |

`EveryOfficialInvoiceTest` took 6 s in the full run and 32 s in the first fast run: in the
full run an earlier slow class had already filled the cache it reads, so its cost only showed
up once that class was skipped. `RecordedReportsAreCurrentTest` is marked for its one container
per malformed file. The opposite trap also came up: the shared batch run over every broken
file costs about 17 s, but four fast classes read it, so marking the first reader slow would
only move the 17 s to the next one. It stays, and it is the most useful 17 s in the run.

test-fast still runs the real validator: one accept and one reject (`test_kosit.RunKositTest`),
the batch run over every broken file, and two checks that recorded output still matches a fresh
run (the demo report and the eval inputs).

A 59 s gap in the first measurement looked like a slow class (`test_lock_update_doc`). It was
the failed Docker build of the class before it, which is why the measurement records errors too.

### 4. docs/STATUS.md

[docs/STATUS.md](../STATUS.md) is one table: each feature, whether it works, the command that
proves it, and what that command printed on 8 Dec. Four answers only: yes, no, "fake model only"
and "written, no server", because "partly" is where a status page starts to hide things.

The honest summary: the checking engine works end to end from the command line, with the real
validator. The AI explanations, the cost tracking and the API contract exist only on paper or
against fake model answers. There is no server, web app, deployment or ML model yet.

### 5. One `docker info` per run

Seven test files each had their own `docker_available()`, and about 20 decorators and setups
called it, each one running `docker info`. That is about 1 s per call when Docker Desktop is
fine, and it took 19 to 25 s per call on the evening of 8 Dec when Docker Desktop was not. Now
one cached function in [tests/test_kosit.py](../../tests/test_kosit.py) answers for all of them.

### 6. README "What works today" = STATUS.md

The README now shows the same table as STATUS.md (feature and answer), and
[tests/test_status_doc.py](../../tests/test_status_doc.py) fails if the two differ, if a row
in STATUS.md has no command, or if an answer is anything other than the four plain ones. The
README is what a stranger reads first, so it may only claim what STATUS.md proves with a command.

## How to run it

From the repo root in PowerShell, with the venv from [docs/FIRST_RUN.md](../FIRST_RUN.md) and
Docker running:

```powershell
.venv\Scripts\python tests\ci.py --fast
.venv\Scripts\python tests\ci.py
```

The first is `make test-fast`, the second `make test` (what CI runs). The last line of each says
how many tests ran and, for the fast run, how many slow tests were left to CI.

## Done when, checked

- Both scheduled tasks disabled. `Get-ScheduledTask -TaskName "NoCap-*"` at 22:17:

  ```
  TaskName      State
  NoCap-Backend Disabled
  NoCap-Lead    Disabled
  ```

- The private task board starts with a "RETIRED 8 Dec 2026" line (it is not in git).
- docs/BACKLOG.md holds every task that was open on the old board, with its old id.
- docs/STATUS.md exists, with the command and the real output for every row.
- `make test-fast` under 3 minutes: **yes.** At 22:47 on 8 Dec, `python tests\ci.py --fast`
  printed:

  ```
  115 s total: 75 s inside tests, 40 s outside them (class/module setup, discovery)
  708 run, OK, 8 known local skips, 25 slow tests left to CI
  ```

  From about 23:05 Docker Desktop was failing (`docker info` 19 to 25 s, engine pipe errors):
  the same command took 214 s, then 197 s with one Docker error. Section 5 removes most of the
  `docker info` calls. After a Docker Desktop restart (`docker info` 0.6 to 1.9 s), at 00:46 on
  9 Dec, it printed:

  ```
  99 s total: 70 s inside tests, 30 s outside them (class/module setup, discovery)
  708 run, OK, 8 known local skips, 25 slow tests left to CI
  ```
- CI green: **not finished when this was written.** It runs on PR #123. Locally: ruff check and
  format clean (117 files), mypy strict clean (92 files).
- No new file in data/broken/: `git diff --stat main -- data/` prints nothing; data/broken has
  68 tracked files on main and on this branch.
- Walkthrough: this file.

## Not done

- CI on PR #123: not finished when this was written.
- The full local run (`make test`, 540 s) has one error on this laptop: the test that runs four
  validator containers at once loses one to Docker ("unexpected EOF"). It is not fixed; see
  [docs/FAILURES.md](../FAILURES.md), 8 Dec. CI runs the same test on Linux, where it passes.
- PR #121 waits for your merge; PR #122 is frozen.
- The DECISIONS.md entry for this phase and the 5-line status update: yours, in your words.
- Phase B: docs/STORY.md and docs/USER_RESEARCH.md are still empty.

## Looks unused (nothing deleted, your call)

In the repo:

- `backend/.gitkeep` and `validator/.gitkeep`: placeholders in folders that are no longer empty.
- `tests-e2e/.gitkeep`: an empty folder. Phase D can put its Playwright tests in `frontend/`
  instead; then this folder can go.
- No Python module in `backend/nocap/` is unreferenced: each one is imported or run by at least
  one other file.

On GitHub:

- 133 `be/*` branches that are already merged into main. They make the repo look like hundreds
  of tiny pieces of work; deleting merged branches loses nothing.
- `be/P2-61` and `dependabot/docker/validator/base-images-2adcbce36e`: branches of closed pull
  requests (#57, #67), never merged.
- Open PRs: #121 (P2-133, EVAL.md and its test) and #122 (P2-135, two new broken files, frozen).
- Seven old local worktrees of this repo (six backend ones and the frontend one, whose work is
  saved on `fe/p0-12`).

## Interview questions

1. The full suite took 9 to 13 minutes on your laptop. How did you decide which tests count as
   "slow", and why is a skipped test locally not a hole in your safety net?
2. Why skip the slow tests locally instead of making them faster, for example one validator
   container for all files, or running test classes in parallel?
3. A slow test now runs only in CI, on Linux. What could pass on GitHub and still fail on a
   Windows laptop (or the other way round), and how would you notice?
4. The README says what works, and a test checks it against STATUS.md. What can that test catch,
   and what can it not catch?
5. You froze the test set at 64 broken files and 49 eval cases. How would you know it is enough
   for the product phases, and what would make you unfreeze it?

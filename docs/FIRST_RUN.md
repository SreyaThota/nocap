# First real run: recording the eval against Claude

The exact steps for the day an Anthropic API key exists, in order, so the first paid run takes one
sitting and nothing is improvised. Everything before this day ran on a fake client; CI never calls
the API and never will.

The commands are for PowerShell on Windows, run from `backend/` (the set-up and step 1 from the repo root). Each one is checked by
[`tests/test_first_run.py`](../tests/test_first_run.py): every `python -m nocap...` line below is
parsed by its real command-line parser, and every file this page names exists.

## 0. Before anything is paid

Two answers are needed first, and neither is a technical one:

- **The key and its spend limit.** The key gets a monthly limit in the Anthropic console. The code
  has its own hard stop too (`--max-usd`, step 4), so the limit is enforced twice.
- **What may be sent.** [docs/REQUEST_PREVIEW.md](REQUEST_PREVIEW.md) shows one request word for
  word: no invoice value is in it. Recording sends 49 requests built exactly this way.

Docker is not needed: recording reads the 49 cases from
[`data/eval/references.json`](../data/eval/references.json), not from invoices.
Before preparing a key, run the no-network estimate from `backend/`:

```powershell
..\.venv\Scripts\python.exe -m nocap.evaluation estimate
```

It prints the conservative upper bound for the selected `NOCAP_MODEL`; `estimate --json` prints the
same data in machine-readable form. This does not create an API client or send anything.

What it can cost: recording Haiku 5.5 costs at most **0.44 USD** (an upper bound with every step
rounded up, not a measurement: [docs/EVAL.md](EVAL.md), "Before recording"). This page records
Haiku 5.5 only. Opus 5.5's bound is 17.30 USD; record it only after its own yes.

## Set up once: the Python environment

Steps 4, 5 and 7 run `..\.venv\Scripts\python.exe`, a Python environment in the repo root with
exactly the locked packages. `make venv` creates it, but make is not installed on Windows, so here
are the same two steps by hand, from the repo root. Skip this if `.venv\Scripts\python.exe`
already exists and the check line below prints Python 3.12.

The project needs Python 3.12 (`backend/pyproject.toml`; the lock file and CI use it too). First
see whether Windows has it:

```powershell
py -3.12 --version
```

If that says no suitable runtime was found (with the newer Python install manager the words are
`No runtime installed that matches 3.12. Try running "py install 3.12".`), install Python 3.12 for
Windows (64-bit, any 3.12.x) first: `py install 3.12` where py offers it, otherwise from
python.org. 3.13 or 3.14 are not what CI tests. Do not run the next lines until `py -3.12 --version`
prints 3.12: without it the venv is never created and PowerShell only says
`The module '.venv' could not be loaded`. Then:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install --require-hashes --no-deps -r backend\requirements-dev.lock
.venv\Scripts\python.exe -c "import sys, anthropic; print('Python', sys.version.split()[0], '| anthropic', anthropic.__version__)"
```

The install downloads every package in the lock and checks each file against its SHA-256 in the
lock, so nothing else gets in (2.5 to 4 minutes; 242 s on 2026-12-03). pip may print a notice that a newer pip exists;
ignore it. The last line must print `Python 3.12.` and an anthropic version. If it prints 3.13 or
3.14, delete `.venv` and create it again with `py -3.12`.

## 1. Put the key in `.env`

Copy [`.env.example`](../.env.example) to `.env` in the repo root and fill in `ANTHROPIC_API_KEY`
(keep `NOCAP_MODEL=claude-haiku-5-5`). `.env` is git-ignored: check before going on.

```powershell
git check-ignore .env
```

It must print `.env`. If it prints nothing, stop: the key would be committed.

## 2. Load the key into this shell

Nothing in the code reads `.env`; the commands read the environment. This line copies the two
variables from `.env` into the current PowerShell window only. Don't type the key on the command
line instead: PowerShell keeps typed commands in a history file, in plain text.

One variable per line, no comment after the value. Spaces around `=` and quotes around the value
(`ANTHROPIC_API_KEY="sk-ant-..."`) are fine: the line removes them. An empty value sets nothing.

```powershell
cd backend
Get-Content ..\.env | ForEach-Object { if ($_ -match '^\s*(ANTHROPIC_API_KEY|NOCAP_MODEL)\s*=\s*(.*?)\s*$') { $name = $Matches[1]; $value = $Matches[2] -replace '^"(.*)"$', '$1' -replace "^'(.*)'$", '$1'; if ($value) { Set-Item "env:$name" $value } } }
if ($env:ANTHROPIC_API_KEY) { "key loaded, model $env:NOCAP_MODEL" } else { "no key: check .env" }
```

## 3. Pick the file name, once

Recordings live in `data/eval/recorded/`, one file per model and day. The folder doesn't exist
until the first recording; `record` refuses to write into a missing folder, so create it.

```powershell
New-Item -ItemType Directory -Force ..\data\eval\recorded
$out = "..\data\eval\recorded\claude-haiku-5-5-$(Get-Date -Format yyyy-MM-dd).json"
```

## 4. Record

```powershell
..\.venv\Scripts\python.exe -m nocap.evaluation record --real --max-usd 0.44 $out
```

The `--real` flag is the explicit paid-run opt-in; without it, `record` refuses. This run makes up
to 49 paid requests, one per case, each answer saved to `$out.partial` the moment it arrives. The
file gets its real name only when all 49 are in. `--max-usd 0.44` is the hard stop: before each
request the code adds that request's upper bound to what the recording has cost so far, and stops
if the sum could pass 0.44. At 0.44 the whole recording always fits, so a stop here means
something is wrong.

## 5. If it stops halfway

A crash, Ctrl+C, a closed laptop: the answers that arrived are in `$out.partial`. Same command
with `--resume` sends only the missing cases, so no answer is paid twice. In a new window, repeat
step 2 and set `$out` to the same name as before (the date of the first try).

```powershell
..\.venv\Scripts\python.exe -m nocap.evaluation record --real --resume --max-usd 0.44 $out
```

If it stopped because of `--max-usd`, don't raise the limit to get past it. That is a new spending
decision, and the bound says it should not have happened: look at what the summary (step 6) says
first.

## 6. Read the summary

When `record` ends (finished, resumed or stopped), it prints one screen, from the logged answers
only:

- `mode:` `REAL API RUN` for the owner command below; fake or legacy recordings instead carry a
  `FAKE/RECORDED — NOT A REAL-MODEL SCORE` label and cannot be counted as a real score.
- `run metadata:` model, prompt version, guards version, date, and recorded/total case count.
- `N of 49 cases recorded with claude-haiku-5-5`: how many answers are kept.
- `outcomes:` how many came back ready, rejected by a guard, invalid output, refused, API error.
- `cost:` the logged USD. An answer without a price (an API error has no token count) is counted
  apart, never guessed. This is the real number to compare with the 0.44 USD bound.
- `cache tokens:` cache_write and cache_read tokens, summed.
- `tokens in/out:`: measured input and output token totals.
- `latency median/max:`: call latency in milliseconds.
- `all-check pass rate:`: overall score; the JSON recording also includes each case's individual
  check results.
- `prompt cache:` `seen` or `not seen`. This answers
  [docs/AI.md section 8](AI.md#8-prompt-caching-does-it-actually-happen): with caching, the first
  case writes the system prompt to the cache and the later cases read it.

Copy the screen somewhere: steps 8 and 9 need its numbers. (The cost report,
`python -m nocap.cost_report`, sums the app's log lines; it does not read a recording.)

## 7. Score it

Offline, no API, the same command CI runs (`make eval` where make is installed):

```powershell
..\.venv\Scripts\python.exe -m nocap.evaluation
..\.venv\Scripts\python.exe -m nocap.evaluation $out
```

The first prints the self-check (must stay 49/49) and every recording in `data/eval/recorded/`; the
second only this recording, with every failed case and why.

## 8. Write it down

- [docs/EVAL.md](EVAL.md), "Results": replace the `claude-haiku-5-5` TODO row with the date, the
  prompt version and the five numbers the score prints. Under "What did not work / limits", write
  what failed, even if it is small.
- [docs/AI.md](AI.md), section 8: replace "expected to, not yet seen" with what the summary showed
  (seen, with the cache_read tokens, or not seen), and keep the numbers next to it.
  `tests/test_ai_doc.py` checks that section, so update it in the same change.
- Commit the recording itself (it holds model answers to the 49 cases, no invoice data), so CI
  scores it on every push.

## 9. Unload the key

```powershell
Remove-Item env:ANTHROPIC_API_KEY
```

While the key is set, `python -m nocap.result` calls the API too. Closing the window does the same.

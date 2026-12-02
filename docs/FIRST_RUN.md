# First real run: recording the eval against Claude

The exact steps for the day an Anthropic API key exists, in order, so the first paid run takes one
sitting and nothing is improvised. Everything before this day ran on a fake client; CI never calls
the API and never will.

The commands are for PowerShell on Windows, run from `backend/`. Each one is checked by
[`tests/test_first_run.py`](../tests/test_first_run.py): every `python -m nocap...` line below is
parsed by its real command-line parser, and every file this page names exists.

## 0. Before anything is paid

Two answers are needed first, and neither is a technical one:

- **The key and its spend limit.** The key gets a monthly limit in the Anthropic console. The code
  has its own hard stop too (`--max-usd`, step 4), so the limit is enforced twice.
- **What may be sent.** [docs/REQUEST_PREVIEW.md](REQUEST_PREVIEW.md) shows one request word for
  word: no invoice value is in it. Recording sends 32 requests built exactly this way.

Docker is not needed: recording reads the 32 cases from
[`data/eval/references.json`](../data/eval/references.json), not from invoices.

What it can cost: recording Haiku 5.5 costs at most **0.29 USD** (an upper bound with every step
rounded up, not a measurement: [docs/EVAL.md](EVAL.md), "Before recording"). This page records
Haiku 5.5 only. Opus 5.5's bound is 11.30 USD; record it only after its own yes.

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

```powershell
cd backend
Get-Content ..\.env | Where-Object { $_ -match '^(ANTHROPIC_API_KEY|NOCAP_MODEL)=.' } | ForEach-Object { $name, $value = $_ -split '=', 2; Set-Item "env:$name" $value }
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
..\.venv\Scripts\python.exe -m nocap.evaluation record --max-usd 0.30 $out
```

32 paid requests, one per case, each answer saved to `$out.partial` the moment it arrives. The
file gets its real name only when all 32 are in. `--max-usd 0.30` is the hard stop: before each
request the code adds that request's upper bound to what the recording has cost so far, and stops
if the sum could pass 0.30. At 0.30 the whole recording always fits, so a stop here means
something is wrong.

## 5. If it stops halfway

A crash, Ctrl+C, a closed laptop: the answers that arrived are in `$out.partial`. Same command
with `--resume` sends only the missing cases, so no answer is paid twice. In a new window, repeat
step 2 and set `$out` to the same name as before (the date of the first try).

```powershell
..\.venv\Scripts\python.exe -m nocap.evaluation record --resume --max-usd 0.30 $out
```

If it stopped because of `--max-usd`, don't raise the limit to get past it. That is a new spending
decision, and the bound says it should not have happened: look at what the summary (step 6) says
first.

## 6. Read the summary

When `record` ends (finished, resumed or stopped), it prints one screen, from the logged answers
only:

- `N of 32 cases recorded with claude-haiku-5-5`: how many answers are kept.
- `outcomes:` how many came back ready, rejected by a guard, invalid output, refused, API error.
- `cost:` the logged USD. An answer without a price (an API error has no token count) is counted
  apart, never guessed. This is the real number to compare with the 0.29 USD bound.
- `cache tokens:` cache_write and cache_read tokens, summed.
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

The first prints the self-check (must stay 32/32) and every recording in `data/eval/recorded/`; the
second only this recording, with every failed case and why.

## 8. Write it down

- [docs/EVAL.md](EVAL.md), "Results": replace the `claude-haiku-5-5` TODO row with the date, the
  prompt version and the five numbers the score prints. Under "What did not work / limits", write
  what failed, even if it is small.
- [docs/AI.md](AI.md), section 8: replace "expected to, not yet seen" with what the summary showed
  (seen, with the cache_read tokens, or not seen), and keep the numbers next to it.
  `tests/test_ai_doc.py` checks that section, so update it in the same change.
- Commit the recording itself (it holds model answers to the 32 cases, no invoice data), so CI
  scores it on every push.

## 9. Unload the key

```powershell
Remove-Item env:ANTHROPIC_API_KEY
```

While the key is set, `python -m nocap.result` calls the API too. Closing the window does the same.

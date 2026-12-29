# The model comparison, run once by hand

What Sreya does, in order, to fill section 2 of [EVAL.md](EVAL.md) with real numbers. Nothing here
has been run with a real model: no key was used and no API call was made while building it. Every
step before step 4 is free.

Commands are PowerShell, run from `backend/`.

## 0. Decide first (only Sreya can)

- **How much this run may cost.** The upper bounds below are offline numbers from the code
  (2026-12-29, `nocap.spend.request_cost_bound`: every token at the dearest price, the full 4,096
  output tokens, all 3 attempts the SDK may make). Real answers cost far less, but how much less is
  unknown until a run: that is what the run measures.

  | Part | Upper bound (USD) |
  |---|---|
  | Opus 5.6, 49 cases × 2 prompts | 34.66 |
  | Haiku 5.5, 49 cases × 2 prompts | 0.87 |
  | Opus 5.6 as judge, per 49 answers | 10.59 (× 6 model/prompt pairs = 63.52) |

  `--max-usd N` is a hard stop on what the run has really logged, plus the bound of the next
  request: it never passes N. A stopped run is resumed with the same command and a higher N; no
  answer is paid twice.
- **The monthly 10 EUR cap is the server's** (the worker, `NOCAP_CLAUDE_CAP_EUR`). This run happens
  on the laptop and is limited by `--max-usd` instead. The Anthropic console's own spend limit
  covers both: set it there before step 4.
- **Which open-weight model.** Anything Ollama runs that answers with JSON; a model of about 8B
  parameters fits a laptop. The spec below says `qwen3:8b` only as an example.

## 1. The local model (free)

Install Ollama from ollama.com, then:

```powershell
ollama pull qwen3:8b
ollama serve
```

`NOCAP_LOCAL_URL` stays empty for Ollama on this machine (default `http://127.0.0.1:11434/v1`).

## 2. A free dry run

```powershell
..\.venv\Scripts\python.exe -m nocap.compare selftest
..\.venv\Scripts\python.exe -m nocap.compare run --models local:qwen3:8b --cases 3 ..\data\compare-trial.jsonl
```

The first proves the harness offline. The second asks the local model 3 cases × 2 prompts and
prints the table; if every answer is `cut` or `error`, the model does not do JSON schemas and
another one is needed. Delete `data\compare-trial.jsonl` afterwards.

## 3. The key

`ant auth login` is not used here: the run reads `ANTHROPIC_API_KEY` only. In the Anthropic console,
create a key, set the workspace spend limit, then in this PowerShell window only:

```powershell
$secret = Read-Host -AsSecureString "key"
$env:ANTHROPIC_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($secret))
```

Never put it in a file in the repo.

## 4. The paid run

A cheap trial first (5 cases, Haiku only), then the whole comparison:

```powershell
..\.venv\Scripts\python.exe -m nocap.compare run --real --max-usd 0.10 --cases 5 --models anthropic:claude-haiku-5-5 ..\data\compare-trial.jsonl
..\.venv\Scripts\python.exe -m nocap.compare run --real --max-usd 10 --models anthropic:claude-opus-5-6,anthropic:claude-haiku-5-5,local:qwen3:8b ..\data\compare.jsonl
```

Replace `10` with the amount decided in step 0. If it stops at `--max-usd`, the message says so;
run the same line with a higher amount to finish, or keep what is there.

## 5. The judge, then the hand scores

```powershell
..\.venv\Scripts\python.exe -m nocap.compare judge --real --max-usd 10 --judge anthropic:claude-opus-5-6 ..\data\compare.jsonl
..\.venv\Scripts\python.exe -m nocap.compare sheet ..\data\compare.jsonl ..\data\compare-sheet.md
```

Score the 20 answers in `compare-sheet.md` (instructions at its top), then:

```powershell
..\.venv\Scripts\python.exe -m nocap.compare agreement ..\data\compare.jsonl ..\data\compare-sheet.md
..\.venv\Scripts\python.exe -m nocap.compare report ..\data\compare.jsonl
```

Then remove the key from the window (`Remove-Item Env:ANTHROPIC_API_KEY`).

## 6. Write it down

- Copy the `report` table into EVAL.md section 2 ("Results"), with the date and the command.
- Write the agreement numbers next to it. If the judge disagrees with you on a question in more than
  a few of the 20, its column for that question is not to be trusted; say so.
- Record the model decision in DECISIONS.md: keep Haiku 5.5 unless it scores clearly worse.
- `data/compare*` is in .gitignore, so the run files and the sheet are not committed unless you decide to; they hold model answers
  about rule texts, no invoice data.

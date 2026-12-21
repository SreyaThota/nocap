# NoCap

*Invoices. No cap.*

> 🚧 In development, not deployed yet: the web app and API run on your own machine, or you can check a file in the terminal.

NoCap helps small German businesses and freelancers understand the e-invoices they receive (XRechnung and ZUGFeRD): upload a file, see whether it passes the official rules, and get every problem explained in plain German or English.

**Checks against official rules. Not tax advice.**

## Why I built it

Official errors say a rule failed, not what to fix. NoCap explains each failure in plain German or English, with the official KoSIT check as the source of truth.

## Demo

[![NoCap terminal check: an official sample passes, the same sample without the seller's city is rejected](docs/img/demo.gif)](docs/DEMO.md)

Terminal demo, not the web app: rendered from [docs/DEMO.md](docs/DEMO.md), the recorded output of `python -m nocap.result` (KoSIT validator in Docker, API off), condensed to the verdict, the counts and the findings. A test fails if that page differs from what the code prints.

## What works today

The same list as [docs/STATUS.md](docs/STATUS.md), which gives the command that proves each line and its real output. A test keeps the two in step. "Fake model only" means built and tested against recorded or made-up model answers: no real Claude API call has been made yet.

| Feature | Works? |
|---|---|
| Format detection: XRechnung UBL, XRechnung CII, ZUGFeRD PDF and its profile | yes |
| Reading a UBL invoice into one invoice model | yes |
| Reading a CII invoice (also inside a ZUGFeRD PDF) into the same model | yes |
| Valid or invalid, decided by the official KoSIT validator in Docker | yes |
| Checking one file from the command line | yes |
| Hints: overdue, due before issue, possible duplicate | yes |
| Explanation of each error in German and English | fake model only |
| Without an API key: every error keeps the validator's own message | yes |
| Cost, tokens and time logged for every model call | fake model only |
| Explanation cache | yes |
| API contract (OpenAPI) | yes |
| API server | yes |
| Upload limits, deletion after 24 hours, logs without invoice content | yes |
| Web app | yes |
| Live deployment | no |
| Own ML model | no |
| CI on every push: lint, types, audit, secret scan, image scan, all tests | yes |

Try one check yourself: [docs/FIRST_RUN.md](docs/FIRST_RUN.md). Three real runs, with their output: [docs/DEMO.md](docs/DEMO.md).

How the AI part works and what is still unproven: [docs/AI.md](docs/AI.md). Evaluation: [docs/EVAL.md](docs/EVAL.md). Dev log: [docs/DEVLOG.md](docs/DEVLOG.md). What comes next: [docs/BACKLOG.md](docs/BACKLOG.md).


## Start it

With Docker running, from the repo root:

```bash
docker compose up --build -d --wait   # web app on http://127.0.0.1:3000, API on :8000, plus worker, Postgres and KoSIT
sh scripts/smoke.sh                   # uploads a valid and a broken invoice and prints KoSIT's verdicts
docker compose down -v                # stop, and delete what was stored
```

On Windows, run the second line in Git Bash. The API is described in [contracts/openapi.yaml](contracts/openapi.yaml);
how a check travels through the server: [docs/walkthroughs/C.md](docs/walkthroughs/C.md). The web app and how to try it from a phone: [docs/walkthroughs/D.md](docs/walkthroughs/D.md).

## Setup

```bash
git config core.hooksPath .githooks
```

Tests need Python 3.12 and Docker. `make venv` installs exactly the locked packages; then:

```bash
make test-fast   # the quick local run, under 3 minutes: tests marked slow are left to CI
make test        # every test, as CI runs them
```

Windows has no make. The same in PowerShell, with the venv that [docs/FIRST_RUN.md](docs/FIRST_RUN.md) sets up:

```powershell
.venv\Scripts\python tests\ci.py --fast
.venv\Scripts\python tests\ci.py
```

## License

MIT © Sreya Thota

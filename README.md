# NoCap

*Invoices. No cap.*

> 🚧 In development, not deployed yet: the web app and API run on your own machine, or you can check a file in the terminal.

NoCap helps small German businesses and freelancers understand the e-invoices they receive (XRechnung and ZUGFeRD): upload a file, see whether it passes the official rules, and get every problem explained in plain German or English.

**Checks against official rules. Not tax advice.**

## Why I built it

Official errors say a rule failed, not what to fix. NoCap explains each failure in plain German or English, with the official KoSIT check as the source of truth.

> **NEEDS SREYA:** one line pitch for recruiters and founders, and why you built it, in your own words.

**Live:** NEEDS SREYA (no server yet: the deploy files exist, nothing is live; see [docs/DEPLOY.md](docs/DEPLOY.md)).

## Screenshots

The web app on this laptop, fed with the API contract's recorded answers (`contracts/examples/`), taken by `frontend/e2e/readme-shots.spec.ts`. The invoice is an official KoSIT sample with the buyer reference removed; the explanation in the second picture is a recorded example, not a live model answer.

| Upload | Result: KoSIT rejects, NoCap explains | Draft email to the sender |
|---|---|---|
| ![Upload page](docs/img/web-upload.png) | ![Invalid result](docs/img/web-result-invalid.png) | ![Draft email](docs/img/web-draft-email.png) |

## How it works

```mermaid
flowchart LR
    U[Browser: Next.js web app] -->|upload| A[API: FastAPI]
    A -->|file + queued row| P[(Postgres + upload volume)]
    W[Worker] -->|picks up the check| P
    W -->|XML| K[KoSIT validator<br/>official rules, decides valid or invalid]
    W -.->|optional, off without a key| C[Claude: explains each error]
    U -->|polls, then shows| A
```

The services are those in `docker-compose.yml` (`web`, `api`, `worker`, `postgres`, `kosit`); production adds a Caddy proxy (`infra/production.compose.yml`). How one check travels: [docs/walkthroughs/C.md](docs/walkthroughs/C.md).

## How the AI is kept honest

From [docs/AI.md](docs/AI.md), where every point links to its code and a test:

- KoSIT decides valid or invalid before any model is asked; nothing a model writes can change the verdict.
- The model only sees the official rule text or KoSIT's message with every invoice value masked.
- Every answer must pass a JSON schema and four plain checks, or it is dropped and KoSIT's own message is shown.
- Without an API key the whole product works; no real Claude API call has been made yet.
- A monthly spending cap is built into the worker: the worst case of each request is reserved before it is sent (`backend/nocap/spend.py`, 10 EUR by default; `scripts/check_production_secrets.py` refuses a cap above 10 EUR).
- The email to the sender is a draft the user edits and sends; NoCap sends nothing.

## Results

Only numbers that are in the repo, with the file they come from:

| What | Date | Result | Source |
|---|---|---|---|
| Hand-written reference explanations through the production checks (self-check, not a model) | 2026-12-08 | 49/49 pass all four checks | docs/EVAL.md section 1 |
| Claude explanations, three models compared | — | not measured (no real API call yet) | docs/EVAL.md section 2, docs/COMPARE_RUN.md |
| Correction-request drafts | — | 20 template drafts ready, not scored | docs/EVAL.md section 3, docs/AGENT_REVIEW.md |
| Upload classifier, macro-F1 on 106 held-out files | 2026-12-29 | rules 0.801, logistic regression 0.915, MiniLM 0.879 / 0.879 / 0.800; the rules stay | docs/EVAL.md section 4, ml/results.json |

## Not done yet

- No live server: nothing is deployed, and the privacy and imprint pages still have TODOs.
- No real model answer: explanations, the model comparison and the AI email draft are tested with a fake model only.
- No user research is written up yet (docs/USER_RESEARCH.md). NEEDS SREYA.
- The full list: [docs/BACKLOG.md](docs/BACKLOG.md).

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
| Draft email asking the sender for a corrected invoice | yes |
| Live deployment | written, no server |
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

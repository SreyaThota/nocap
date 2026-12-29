# Status

What works today. Reviewed on 21 Dec 2026; the commands below were last checked on 8 Dec 2026 on the branch `phase/a-freeze`, on a Windows 11 laptop
with Python 3.12.15 and Docker 29.8.0. Every answer comes with the command that proves it, and
the notes say what that command printed when I ran it. Commands run in PowerShell from the repo
root; `python` means the project's own `.venv\Scripts\python` (set up as in
[FIRST_RUN.md](FIRST_RUN.md)). Docker must be running for the validator.

"Fake model only" means built and tested against recorded or made-up model answers: no real
Claude API call has been made yet.

The rows about hints, the API contract, the API server and its limits were checked on 10 Dec 2026
on the branch `phase/c-api`, the web app row on 10 Dec on `phase/d-web`; the other rows are from 8 Dec.

## What works today

| Feature | Works? | Command that proves it | Notes |
|---|---|---|---|
| Format detection: XRechnung UBL, XRechnung CII, ZUGFeRD PDF and its profile | yes | `python -m unittest discover -s tests -p test_formats.py` | 17 tests OK. MINIMUM and BASIC-WL are flagged as not valid e-invoices. XML is only read through `backend/nocap/safexml.py`. |
| Reading a UBL invoice into one invoice model | yes | `python -m unittest discover -s tests -p test_ubl.py` | 19 tests OK, including a synthetic credit note that the real validator accepts. |
| Reading a CII invoice (also inside a ZUGFeRD PDF) into the same model | yes | `python -m unittest discover -s tests -p test_cii.py` | 20 tests OK. |
| Valid or invalid, decided by the official KoSIT validator in Docker | yes | `powershell -ExecutionPolicy Bypass -File validator\validate.ps1 -File validator\fixtures\01.01a-INVOICE_ubl.xml` | Exit 0, "Acceptable: 1 Rejected: 0". The same with `validator\fixtures\broken-no-buyer-reference_ubl.xml`: exit 1, REJECT, [BR-DE-15]. KoSIT 1.6.3 and the XRechnung configuration are both pinned. |
| Checking one file from the command line | yes | `cd backend; ..\.venv\Scripts\python -m nocap.result ..\data\broken\ubl-no-seller-city.xml --day 2026-12-08` | Prints the whole result as JSON: outcome invalid, assessment reject, one error, BR-DE-3. [DEMO.md](DEMO.md) shows three full runs. |
| Hints: overdue, due before issue, possible duplicate | yes | `python -m unittest discover -s tests -p test_hints.py` | 19 tests OK. A hint never changes the verdict. The duplicate hint compares with the same session's earlier checks, which the server keeps for 24 hours. |
| Explanation of each error in German and English | fake model only | `cd backend; ..\.venv\Scripts\python -m nocap.evaluation; ..\.venv\Scripts\python -m nocap.evaluation estimate --json` | Scores the 49 hand-written reference answers with the checks a model answer must pass: 49/49. Estimate is offline and no-key. Still no model answer recorded (no `data/eval/recorded/`), 0 real API calls, and none of the 49 references is ticked as reviewed. |
| Without an API key: every error keeps the validator's own message | yes | `cd backend; ..\.venv\Scripts\python -m nocap.result ..\data\broken\ubl-no-seller-city.xml --day 2026-12-08` | With no `ANTHROPIC_API_KEY` set, BR-DE-3 gets the explanation status `unavailable`, so the validator's own message is shown, and the command says "API off" on stderr. |
| Cost, tokens and time logged for every model call | fake model only | `python -m unittest discover -s tests -p test_costs.py` | 19 tests OK, on made-up calls. `python -m nocap.cost_report LOG` sums a log; there is no log of real calls yet. |
| Explanation cache | yes | `python -m unittest discover -s tests -p test_cache.py` | 19 tests OK. The key covers the prompt version, the model, the guards version and the whole prompt input. |
| API contract (OpenAPI) | yes | `python -m unittest discover -s tests -p test_api_contract.py` | 14 tests OK: all 25 examples of OpenAPI 0.1.6 come out of a running server (KoSIT replaced there by its recorded reports). |
| API server | yes | `docker compose up --build -d --wait; & "C:\Program Files\Git\bin\sh.exe" scripts/smoke.sh` | Four containers (api, worker, postgres, kosit; on `phase/d-web` the web app is a fifth); the script printed one real accept and one real reject. On this laptop only, nothing is deployed. |
| Upload limits, deletion after 24 hours, logs without invoice content | yes | `python -m unittest discover -s tests -p test_api_guard.py; python -m unittest discover -s tests -p test_worker.py` | 10 and 23 tests OK. Deletion is tested with a moved clock, not by waiting a day. |
| Web app | yes | `$env:NOCAP_UPLOADS_PER_MINUTE="60"; docker compose up --build -d --wait; cd frontend; npm.cmd ci; npx.cmd playwright install chromium; npx.cmd playwright test` | 74 browser tests passed (11 Dec): every screen state, a file just under 10 MB, and one valid and one broken invoice checked for real, in German and English, at phone and desktop width. `npm run lighthouse`: accessibility 100 on four pages. Tried on a real phone over Wi-Fi (11 Dec): a valid and a broken file showed the right result. Privacy and imprint still have TODOs. On this laptop only. |
| Draft email asking the sender for a corrected invoice | yes | `python -m unittest discover -s tests -p test_agent.py` | 21 tests OK (29 Dec, `phase/i-launch`). The API and web app give a template draft built from KoSIT's errors; NoCap sends nothing. The AI agent behind it is fake model only and switched off for users (Phase G). |
| Live deployment | written, no server | `Get-ChildItem -Force infra` | 29 Dec, `phase/i-launch`: `Caddyfile`, `README.md`, `caddy`, `production.compose.yml`. The deploy files and checks exist (Phase E); no server has been bought, so nothing is live. |
| Own ML model | no | `python -m unittest discover -s tests -p test_ml.py` | 8 tests OK (29 Dec). An upload classifier was trained and measured (ml/, Phase H) but is not used: it does not beat the rules where they decide (macro-F1 rules 0.801, logistic regression 0.915, MiniLM 0.879 / 0.879 / 0.800, ml/results.json; docs/EVAL.md section 4). |
| CI on every push: lint, types, audit, secret scan, image scan, all tests | yes | `gh run list --branch main --limit 1` | Run 48151648547 on main (a8f2a9e): success, 14m11s. |

## Tests

832 tests, measured on this laptop on 10 Dec on `phase/c-api`, with Docker running:

| Run | Command | Time | Result |
|---|---|---|---|
| Quick local run | `python tests\ci.py --fast` (`make test-fast`) | 90 s | 832 run, OK, 8 known local skips, 32 slow tests left to CI |
| Full run, as CI runs it | `python tests\ci.py` (`make test`) | 465 s | 832 run, OK, 8 known local skips |

- The 8 known local skips are the tests that need `make` (not installed on Windows) and a time
  zone database. `tests/ci.py` allows exactly these, locally only; in CI every skip fails.
- The full run was measured under coverage.py, as in CI: 97.1% of lines and branches, above the
  floor of 96%.
- The test that runs four validator containers at once failed on 8 Dec ([FAILURES.md](FAILURES.md))
  and passed in both full runs on 10 Dec. Nothing was changed for it, so it may come back.
- The time of a full run moves a lot with what else the laptop is doing: it was 791 s and 540 s on
  the evening of 8 Dec. The slow tests were picked from a run that timed every test and every class
  setup; the list and the reasons are in [walkthroughs/A.md](walkthroughs/A.md).
- On `phase/d-web` the quick run has 838 tests: 100 s on 11 Dec. On the evening of 10 Dec it took 216
  to 272 s, over the 3-minute limit, with the laptop short of memory (1.4 of 15.7 GB free).

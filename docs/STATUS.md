# Status

What works today. Reviewed on 21 Dec 2026; the commands below were last checked on 8 Dec 2026 on the branch `phase/a-freeze`, on a Windows 11 laptop
with Python 3.12.15 and Docker 29.8.0. Every answer comes with the command that proves it, and
the notes say what that command printed when I ran it. Commands run in PowerShell from the repo
root; `python` means the project's own `.venv\Scripts\python` (set up as in
[FIRST_RUN.md](FIRST_RUN.md)). Docker must be running for the validator.

"Fake model only" means built and tested against recorded or made-up model answers: no real
Claude API call has been made yet.

## What works today

| Feature | Works? | Command that proves it | Notes |
|---|---|---|---|
| Format detection: XRechnung UBL, XRechnung CII, ZUGFeRD PDF and its profile | yes | `python -m unittest discover -s tests -p test_formats.py` | 17 tests OK. MINIMUM and BASIC-WL are flagged as not valid e-invoices. XML is only read through `backend/nocap/safexml.py`. |
| Reading a UBL invoice into one invoice model | yes | `python -m unittest discover -s tests -p test_ubl.py` | 19 tests OK, including a synthetic credit note that the real validator accepts. |
| Reading a CII invoice (also inside a ZUGFeRD PDF) into the same model | yes | `python -m unittest discover -s tests -p test_cii.py` | 20 tests OK. |
| Valid or invalid, decided by the official KoSIT validator in Docker | yes | `powershell -ExecutionPolicy Bypass -File validator\validate.ps1 -File validator\fixtures\01.01a-INVOICE_ubl.xml` | Exit 0, "Acceptable: 1 Rejected: 0". The same with `validator\fixtures\broken-no-buyer-reference_ubl.xml`: exit 1, REJECT, [BR-DE-15]. KoSIT 1.6.3 and the XRechnung configuration are both pinned. |
| Checking one file from the command line | yes | `cd backend; ..\.venv\Scripts\python -m nocap.result ..\data\broken\ubl-no-seller-city.xml --day 2026-12-08` | Prints the whole result as JSON: outcome invalid, assessment reject, one error, BR-DE-3. [DEMO.md](DEMO.md) shows three full runs. |
| Hints: overdue, due before issue, possible duplicate | yes | `python -m unittest discover -s tests -p test_hints.py` | 19 tests OK. A hint never changes the verdict. The duplicate hint needs earlier checks to compare with, which only exist once there is a server. |
| Explanation of each error in German and English | fake model only | `cd backend; ..\.venv\Scripts\python -m nocap.evaluation` | Scores the 49 hand-written reference answers with the checks a model answer must pass: 49/49. No model answer is recorded yet (there is no `data/eval/recorded/`), and none of the 49 references is ticked as reviewed yet. |
| Without an API key: every error keeps the validator's own message | yes | `cd backend; ..\.venv\Scripts\python -m nocap.result ..\data\broken\ubl-no-seller-city.xml --day 2026-12-08` | With no `ANTHROPIC_API_KEY` set, BR-DE-3 gets the explanation status `unavailable`, so the validator's own message is shown, and the command says "API off" on stderr. |
| Cost, tokens and time logged for every model call | fake model only | `python -m unittest discover -s tests -p test_costs.py` | 19 tests OK, on made-up calls. `python -m nocap.cost_report LOG` sums a log; there is no log of real calls yet. |
| Explanation cache | yes | `python -m unittest discover -s tests -p test_cache.py` | 19 tests OK. The key covers the prompt version, the model, the guards version and the whole prompt input. |
| API contract (OpenAPI) | written, no server | `python -m unittest discover -s tests -p test_openapi.py` | 23 tests OK (and 18 in `test_contract_examples.py`). OpenAPI 0.1.6: 5 paths, 25 examples. Nothing serves it yet. |
| API server | no | `Test-Path backend\nocap\api` | False. Phase C. |
| Web app | no | `Get-ChildItem -Force frontend` | Only `.gitkeep`. Phase D. |
| Live deployment | no | `Get-ChildItem -Force infra` | Only `.gitkeep`. Phase E. |
| Own ML model | no | `Get-ChildItem -Force ml` | Only `.gitkeep`. Phase H. |
| CI on every push: lint, types, audit, secret scan, image scan, all tests | yes | `gh run list --branch main --limit 1` | Run 48151648547 on main (a8f2a9e): success, 14m11s. |

## Tests

708 tests, measured on this laptop with Docker running:

| Run | Command | Time | Result |
|---|---|---|---|
| Quick local run | `python tests\ci.py --fast` (`make test-fast`) | 99 s | 708 run, OK, 8 known local skips, 25 slow tests left to CI |
| Full run, as CI runs it | `python tests\ci.py` (`make test`) | 540 s | 707 OK, 1 error, 8 known local skips |

The quick run is from 9 Dec at 00:46, after a Docker Desktop restart: `docker info` answered in
0.6 to 1.9 s, and the command printed "99 s total: 70 s inside tests, 30 s outside them". The
full run is from about 22:45 to 23:00 on 8 Dec, while Docker answered normally. Between the two,
Docker Desktop was failing on this laptop (`docker info` took 19 to 25 s instead of about 1 s, and
the engine pipe dropped connections): two quick runs then took 214 s and 197 s, and the second
lost the validator image build to the same Docker errors. Since then, `docker info` is asked once
per run instead of about 20 times.

- The 8 known local skips are the tests that need `make` (not installed on Windows) and a time
  zone database. `tests/ci.py` allows exactly these, locally only; in CI every skip fails.
- The 1 error in the full run is the test that runs four validator containers at once: Docker
  lost one container ("unexpected EOF", exit 125). It failed in both full runs after 22:00 that
  day and in a run of that test file alone; it passed at 20:42. Not fixed yet, see [FAILURES.md](FAILURES.md) (8 Dec).
  CI runs the same test on Linux, where it passes.
- The time of a full run moves a lot with what else the laptop is doing: 791 s and 540 s on
  the same evening. The slow tests were picked from a run that timed every test and every class
  setup; the list and the reasons are in [walkthroughs/A.md](walkthroughs/A.md).

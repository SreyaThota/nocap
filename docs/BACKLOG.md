# Backlog

Work that is not part of the current phase. On 8 Dec 2026 the plan changed: the test set in
data/broken/ and data/eval/ is frozen, and the work moved from "more test files" to building
the product (phases A to I). Every task that was still open on the old task board is listed
here once, with its old id, so nothing is lost.

- **frozen**: not planned. It can come back if a later phase needs it.
- **moved to Phase X**: that phase's brief covers it.

## Test set and evaluation

- P2-132: frozen. Proposal: which calculation rules (BR-CO: totals, sums, rounding) are one
  value edit away from a broken file that fails that single rule.
- P2-133: done, PR #121 merged on 10 Dec. EVAL.md gives one table for why each rule family
  without a test file has none (EVAL.md and its test only).
- P2-135: frozen. PR #122: two broken files made from official sample 01.01a, without the
  seller name (BR-06) and without the buyer's legal entity (BR-07). Not merged because the
  test set is frozen; the closed pull request keeps the work.
- P2-136: frozen. The same for BR-09 and BR-11 (seller and buyer country).
- P2-137: frozen. The same for BR-25 (item name on line 2).
- P2-138: frozen. Measurement: which BR-DE-CVD rule one schema-legal deletion in official
  sample 02.01a-cvd breaks on its own.
- P2-58 follow-up: frozen. Check on Monday 14 Dec that the weekly scheduled CI run still runs
  only the dependency audit and the image scan (seen working on 7 Dec, about 12 hours late).
- P2-10: frozen. The old "Phase 2 is done" check; the phases A to I replace the old phases.

## Moved to a later phase

- P2-26: Phase F harness ready: provenance, offline estimate, and capped real-run guard are in
  place. Still pending: owner provides a key, chooses the cap, runs the model eval, and reviews
  failures; no real eval has been made or marked done.
- P4-01: decided on 10 Dec, built 29 Dec in Phase F (`backend/nocap/spend.py`, `DbPauses`): after a
  failed explanation the same rule input is not asked again for 24 hours. Tested with fakes only
  (`tests/test_spend.py`); never seen with a real model.
- Found in Phase A, done in Phase C: four validator containers at once made Docker lose one on
  this laptop ("unexpected EOF", exit 125; docs/FAILURES.md, 8 Dec). The server starts no container
  per upload: the worker asks a KoSIT service that checks one file at a time, and asks once more
  when it gets no answer.

- Found in Phase C: CI scans only the validator image. The server image (`backend/Dockerfile`,
  Python on Debian) is not scanned. Add it to the `image-scan` job before it runs on a public server
  (Phase E).

## Frontend (moved to Phase D)

Done in Phase D (docs/walkthroughs/D.md): P0-11, P1-21 (every result example is rendered by a test),
P0-12, P0-16 (docs/UI.md), P1-08, P1-09, P1-10, P1-15, P1-17, P2-11, P2-12, P2-14, P2-84, and P1-16
without vitest: lint, types and the browser tests, no separate unit test runner.

## Web app, left out of Phase D

- A page listing this browser's past checks. The API has the list; no screen uses it.
- A landing page with the 2025 / 2027 / 2028 dates, if users need it to understand what NoCap is for.
- A test with a real screen reader. The automatic checks find only part of the problems.
- The browser tests run in Chromium only. Playwright can also run them in the engines of Safari (iPhones)
  and Firefox; each needs its own download.
- Dependabot does not watch the npm packages of `frontend/` (only its base image).
- ESLint 9 is deprecated; ESLint 10 did not install with the Next.js lint rules on 10 Dec.
- Lighthouse 13 asks for Node 22.19 or newer; this laptop has 22.16 and gets a warning (it runs).
- `tests-e2e/` at the top of the repository is an empty placeholder; the browser tests are in
  `frontend/e2e/`.

## Before a public server (Phase E)

- ~~Send `/v1` from the load balancer straight to the API and set `FORWARDED_ALLOW_IPS`, so the upload
  limit counts visitors, not the web server (docs/DECISIONS.md, 10 Dec).~~ Solved another way in
  Phase E: Caddy replaces `X-Forwarded-For`, web passes it on, the API trusts only web (tested 27 Dec,
  docs/walkthroughs/E.md).
- Scan the server and web images as the validator image is scanned.
- Fill in the privacy and imprint TODOs and have both pages checked.
- Done in Phase E (29 Dec): `scripts/log-leak-check.sh`, run by CI's smoke job, uploads two invoices
  with a random marker and searches every container's log; it found none (walkthrough E). Without a
  model key the explanation step uses the written texts, so a Claude call is not in that path yet.
  The original item: no test follows a marker value from the upload through the worker, KoSIT and the
  explanation and then reads every container's log. The worker and API tests read the log inside the
  test process (`tests/test_worker.py`, `tests/test_api_guard.py`), and only the KoSIT runner's test
  reads a container's log (`tests/test_kosit_runner.py`). Write it before real invoices are uploaded
  to a public server.
- Found in Phase E, built 29 Dec in Phase F: the worker's 10 EUR monthly Claude cap (`DbBudget`,
  table `claude_spend`) and P4-01. The secret check now accepts a key only with `NOCAP_USD_PER_EUR`,
  a cap of at most 10 EUR and a priced model. Not tested with a real key.
- Phase H, open: a yes/no "is this PDF an invoice at all" check for PDFs without XML is the only
  place a model could add something (docs/EVAL.md section 4). It needs real non-invoice uploads
  and real PDF invoices without XML, which NoCap does not have. Not built.
- Phase H, open: MINIMUM, BASIC-WL and BASIC have 2, 2 and 3 public files and no test file; more
  public samples are needed before anything can be said about them.
- Phase G, open: the correction-request agent runs on a fake model only. The API answers with the
  template; a real model needs the monthly cap wired into `nocap.agent.Agent` (today it has its own
  per-draft limit only) and Sreya's decision. Then: 20 real drafts scored in docs/AGENT_REVIEW.md.
- Phase G, open: the result has no e-mail address for the sender (BT-43 is not in the contract), so
  the mailto link has no recipient; the user adds it.
- Phase F, open: the model comparison (`python -m nocap.compare`, docs/COMPARE_RUN.md) has run with
  fake models only. Sreya runs it once with a key; then EVAL.md section 2 gets its numbers.
- Phase F, open: the cap converts EUR with a rate Sreya sets by hand (`NOCAP_USD_PER_EUR`). If the rate
  moves, the cap moves with it until the setting is changed. Nothing fetches a rate.
- Found in Phase E, mostly done 29 Dec: `.github/workflows/monitor.yml` + `scripts/server-health.sh`
  check disk, backup age, certificate, containers and a smoke test daily; a failed run emails the
  owner. Still missing: an alert for rising error rates inside the app. Not run on a real server.
- Found in Phase E, done 29 Dec (not run for real): the Monday image cleanup in monitor.yml
  (`scripts/ghcr_prune.py`), a dry run until the repository variable GHCR_PRUNE is "apply".
- Found in Phase E: `scripts/server-setup.sh` and the deploy over SSH have not run on a real server;
  the rollback drill ran on the laptop only. Repeat it on the server with a deliberately broken
  commit on a test branch, dispatched by hand.

## Sreya's own (Phase B)

- P0-02: docs/STORY.md in her own words.
- P0-03 and P1-11: 3 to 5 interviews, written up in docs/USER_RESEARCH.md.
- P0-04: a native German speaker to review the UI strings, before Phase D ends (docs/DE_REVIEW.md
  lists the web app texts in most doubt).

## Found in Phase A

- done in Phase C: on Windows, `write_json` in `backend/nocap/evaluation.py` failed now and then
  with `PermissionError: [WinError 5]` on `os.replace`: another process held the file for a moment.
  The replacement is now retried (`backend/nocap/atomic.py`).

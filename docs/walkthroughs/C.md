# Phase C: the API server

Branch `phase/c-api`, 9 and 10 Dec 2026.

## Why this phase

The engine could check a file from the command line, and nothing else could use it. The web app
(Phase D) needs something that takes an upload, checks it, and keeps the result for a day. Phase C
builds that server around the checking code that already existed: the verdict, the findings and the
explanations come from the same functions the command line uses.

## The job flow

```
1. upload   client -> api      the file is stored, a row "queued" is added; 202 with an id, at once
2. job      the row in the Postgres table `checks` is the job
3. worker   takes the oldest queued row and marks it "reading"
              reads the file: format, profile, XML only through safexml
              "validating":  posts the XML to the kosit service, gets KoSIT's two reports
              "explaining":  explains each error (the model only if a key is set)
              stores the reports and the result: "done"   (or "failed": the file was not judged)
4. result   client asks GET /v1/checks/{id} until "done", then GET /v1/checks/{id}/result
```

Four containers: `api` and `worker` (one image, two commands), `postgres`, and `kosit`.

## What was built

### 1. KoSIT as a service

The worker runs in a container and must not hold the Docker socket (that is the keys to the host),
so it cannot start a validator container per file. `kosit` is the pinned validator image running a
small [Java runner](../../validator/runner/KositRunner.java) that starts the same KoSIT command line
for each file. The runner's reports were compared with the command line's and are the same apart
from timestamps. It is only slightly faster, because KoSIT's own start is most of the time: median
6.14 s against 6.81 s per file over 150 files ([PERFORMANCE.md](../PERFORMANCE.md)). KoSIT's daemon
mode would be faster and was not chosen ([DECISIONS.md](../DECISIONS.md), 9 Dec).

### 2. One table, one folder

[`db.py`](../../backend/nocap/db.py) has one table, `checks`, created by an Alembic migration.
[`storage.py`](../../backend/nocap/storage.py) keeps one folder per check (the upload and KoSIT's
reports) behind a small interface, so S3 can replace the folder in Phase E. There is no account: a
random cookie marks the session, and the database holds only its hash. Another session gets the
same 404 as for a check that never existed.

### 3. The API

[`api/app.py`](../../backend/nocap/api/app.py) serves the seven operations of
[`openapi.yaml`](../../contracts/openapi.yaml): upload, history, status, delete, result, KoSIT's
report, and a CSV or PDF export. Errors are RFC 9457 problem details with the contract's codes.

### 4. The worker

[`worker.py`](../../backend/nocap/worker.py) claims a job by changing its status only if it is
still "queued", so two workers never take the same one. A job left behind by a crashed worker is
queued once more, then marked failed. If KoSIT gives no answer, the worker asks once more before
the check fails. A check deleted while it runs keeps nothing. Every minute it
deletes checks older than 24 hours (`NOCAP_RETENTION_HOURS`), rows and files.

### 5. Limits and logs

[`api/guard.py`](../../backend/nocap/api/guard.py): 10 uploads a minute per address and per session
(429 with Retry-After), and a request over the size limit is refused before its body is read (413).
Logs are one JSON object per line with a request id. They hold ids, sizes, statuses and, for a
crash, the exception's type and place in the code, never its message and never a file name.

### 6. Compose and tests

[`docker-compose.yml`](../../docker-compose.yml): `postgres` and `kosit` sit on a network with no
way out, only the API is published, and only on this machine.
[`tests/test_api_contract.py`](../../tests/test_api_contract.py) gets all 25 contract examples out
of a running server. [`tests/test_postgres.py`](../../tests/test_postgres.py) (slow) runs the
database code on the real Postgres image, including two workers competing for 60 jobs. A new CI job,
`smoke`, starts the containers and runs the smoke script.

## How to run it

From the repo root in PowerShell, with Docker running. The first line takes longer the first time,
because it builds the images.

```powershell
docker compose up --build -d --wait
```

```powershell
& "C:\Program Files\Git\bin\sh.exe" scripts/smoke.sh
```

```powershell
docker compose logs worker
```

```powershell
docker compose down -v
```

The last line also deletes what the containers stored. Without `-v` it is kept. If
`ANTHROPIC_API_KEY` is set in your shell or in `.env`, the worker uses it and each rejected upload
costs API calls.

## Done when, checked

- `docker compose up` and `scripts/smoke.sh` show a real accept and a real reject: **yes.**
  Printed on 10 Dec:

  ```
  validator/fixtures/01.01a-INVOICE_ubl.xml
    done after about 4 s
    KoSIT: accept (outcome valid, 0 errors)
    rules in the findings: BR-DE-TMP-32

  data/broken/ubl-no-buyer-reference.xml
    done after about 5 s
    KoSIT: reject (outcome invalid, 1 errors)
    rules in the findings: BR-DE-15 BR-DE-TMP-32

  smoke test passed: one real accept, one real reject
  ```

- Contract tests pass: **yes**, 14 tests, all 25 examples.
- `make test-fast` under 3 minutes: **yes.** `python tests\ci.py --fast` on 10 Dec:

  ```
  90 s total: 68 s inside tests, 22 s outside them (class/module setup, discovery)
  832 run, OK, 8 known local skips, 32 slow tests left to CI
  ```

  Later runs the same day with the same command: 91 s (834 tests), then 95 s, 203 s and 185 s
  (835 tests). One run of the same quick tests through `python -m unittest discover` took 121 s.
  The two slow runs are not explained: the validator image starts as fast as before, and
  `docker info` took 0.7 to 1.6 s. The margin under 3 minutes is not safe on this laptop.

- The full run, slow tests included, under coverage.py as CI runs it:

  ```
  464 s total: 340 s inside tests, 124 s outside them (class/module setup, discovery)
  832 run, OK, 8 known local skips
  TOTAL    3109     59    692     42  97.1%
  ```

- CI green: see the checks on pull request #125. The first run failed in `image-scan` on a new
  glibc advisory (CVE-2026-136270) in the validator's base image, nothing from this phase. The
  image now takes Ubuntu's fixed packages (docs/DECISIONS.md, 10 Dec).

## Choices I made that you did not decide

- The CSV is semicolon-separated with a byte order mark, so German Excel opens it in columns.
- An empty file goes to KoSIT like any other and is rejected by it, as on the command line.
- The PDF export added 13 German labels. They are in [DE_REVIEW.md](../DE_REVIEW.md) and need your
  review.
- FastAPI's own `/docs` and `/openapi.json` pages are off: the contract file is the specification.
- The result of a failed check answers 409, like one that is still running.
- A history cursor that cannot be read gives an empty page.
- Replacing a file is retried for about 2 s: on Windows another process can hold it open for a
  moment, which made tests fail now and then, also in the older evaluation tool.
- Coverage is now counted by folder instead of by package name. Alembic loads the migration files
  under names of its own, so they showed as never run although the tests run them. The floor stays
  at 96%.

## Not done

- No call to the real Claude API: with a key, the worker would make paid calls, and that was not run.
- Not tried on another person's machine. The CI `smoke` job runs it from a fresh checkout on Linux.
- Behind a load balancer (Phase E) the rate limit would see the balancer's address for everyone.
  The API must then be told to trust the forwarded address.
- One worker checks one file at a time, about 6 s each, so uploads beyond that rate wait in line.
- Uploaded files are not encrypted on disk.
- No daily spending limit for the model, and no ceiling for an explanation that keeps failing
  (backlog P4-01): each such upload asks the model again. Needs your decision before a key is used
  on a public server.
- With two workers, a check that runs longer than 10 minutes (many slow model answers) could be
  taken a second time. There is one worker today.

## Interview questions

1. The queue is a Postgres table. How does a worker make sure no other worker runs the same check,
   and what happens to a check whose worker dies halfway?
2. Why is KoSIT a separate service the worker calls over HTTP, and what did you have to show before
   you trusted its verdicts?
3. A user deletes a check while KoSIT is validating it. What happens to the row and the files, step
   by step?
4. Your logs must never contain invoice content. Where could it get in anyway, and how would you
   notice?
5. The rate limit lives in the API's memory. What changes when you run two API containers behind a
   load balancer?

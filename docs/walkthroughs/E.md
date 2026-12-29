# Phase E: deploy to one server

Branch `phase/e-deploy`. Written 27 Dec 2026. Brief: one AWS Lightsail 4 GB server in Frankfurt,
the same Docker Compose, Caddy for HTTPS, deploy from GitHub Actions, daily backup, spending limits.

**Status: everything that needs no server and no money is built and tested on the laptop. Nothing is
live.** No server, domain, bucket, budget or key exists yet; those are your steps in
[DEPLOY.md](../DEPLOY.md), "What you do yourself". The phase's "done when" (your phone, the live URL)
can only be checked after them.

## How the pieces fit

```
phone ──HTTPS──▶ Caddy (80, 443) ──▶ web ──/v1──▶ api ──▶ postgres
                 preview login                    worker ──▶ kosit
merge to main ─▶ CI green ─▶ deploy.yml: build, push to GHCR ─SSH─▶ scripts/deploy.sh on the server
03:17 UTC daily ─▶ scripts/backup.sh ─▶ S3 (Frankfurt, encrypted, kept 23 h + 1-day lifecycle rule)
```

## What was built

### 1. Caddy in front of the web app
`infra/Caddyfile` and the `caddy` service in `infra/production.compose.yml`. Caddy is now the only
service with host ports (80, 443). It gets and renews the HTTPS certificate by itself, writes no
access log, and replaces any `X-Forwarded-For` a visitor sends with the address it saw. The merged
overlay had put `web` only on an `internal: true` network, which publishes no port (tested 26 Dec), so
Caddy sits on both a normal `edge` network and the internal `proxy` network.

### 2. A preview login until the legal pages are done
`infra/caddy/preview.caddy` puts a login in front of every page and every `/v1` call;
`infra/caddy/public.caddy` does not. `NOCAP_SITE_MODE` picks one, and
`scripts/check_production_secrets.py` refuses `public` while the privacy or imprint page still has a
`<Todo`. A rule in code cannot be forgotten on launch day, and an unlisted address can still be found.

### 3. Every production setting in `.env.example`
Domain, site mode, preview login, smoke login, image names, backup bucket and key. No real values.
The old S3 lines described nothing the app reads and are gone. The secret check refuses any Claude
key until the worker's monthly cap exists (`CLAUDE_CAP_BUILT = False`).

### 4. The deploy workflow and the deploy script
`.github/workflows/deploy.yml` starts after CI passed on a push to main (what a merge is) or by hand
with a commit of main (that is the rollback). Its first job checks for the three secrets and ends
green with "Deploy skipped" if one is missing, so nothing happens until you add them. Then it builds
three images tagged with the commit, pushes them to GHCR with GitHub's own short-lived token, and runs
`scripts/deploy.sh <commit>` on the server over SSH, with a pinned host key.
`deploy.sh` checks out the commit, pulls, migrates, starts, waits for every health check, and runs the
smoke test through Caddy. If any step fails it starts the commit that was live before and exits 1.

### 5. Backup, restore test and the 24-hour deletion of backups
`scripts/backup.sh` writes a `pg_dump` to S3 and deletes backups older than 23 hours;
`scripts/restore-test.sh` restores the newest one into a throwaway database and compares it with the
live one; `scripts/backup-get.sh` downloads it for a real restore. They sign their S3 requests with
curl's built-in AWS signing, so the server needs no AWS tool. `tests/fake_s3.py` is a local bucket
that checks that signature, the payload hash and the encryption header: the tests never touch a real
bucket.

### 6. The live smoke test
`scripts/smoke.sh` now takes `NOCAP_SMOKE_AUTH` (the preview login, read by curl from a private file,
never a command line) and `NOCAP_SMOKE_RESOLVE` (the server checks its own Caddy under its real name).
The invalid invoice must now be rejected **with BR-DE-15**, not only rejected.

### 7. Server setup script
`scripts/server-setup.sh`, run once by you: automatic security updates, Docker from Docker's apt
repository, a `deploy` user with only the deploy key, SSH with keys only and no root login, the
repository with a private `.env`, and the backup cron job. **Not run on a real server.**

### 8. Runbook
[DEPLOY.md](../DEPLOY.md) is rewritten for the one server: your 13 steps, deploy, roll back, read the
logs, backups, restore, the 24-hour check, rotating each key, monitoring, cost. It corrects the old
backup claim: "at most 24 hours" with 12-hour backups was really up to 36 hours; the true bound now is
48 hours (24 in the database, up to about 24 in the bucket).

## How to run it on the laptop

The production stack, behind Caddy on `https://localhost` (self-signed certificate):

```sh
cd /e/NoCap/nocap
H=$(docker run --rm caddy:2.11.9-alpine caddy hash-password --plaintext 'local-only-password')
export POSTGRES_PASSWORD="$(openssl rand -hex 24)" NOCAP_DOMAIN=localhost NOCAP_PREVIEW_USER=me \
  NOCAP_PREVIEW_HASH="$H" COMPOSE_PROJECT_NAME=zznocapprod ANTHROPIC_API_KEY=
sh scripts/production-compose.sh up -d --build --wait
NOCAP_SMOKE_AUTH=me:local-only-password NOCAP_SMOKE_INSECURE=1 sh scripts/smoke.sh https://localhost
sh scripts/production-compose.sh stop
```

The backup tests: `cd tests && ../.venv/Scripts/python -m unittest test_backup test_deploy_prep`.

## Checks, with the real output

All on 27 Dec 2026 (UTC times in the logs show 26 Dec, 23:xx), Docker Desktop on the laptop.

**Only Caddy answers, and only with the login** (`curl` against the production stack):
```
no login:         401
wrong login:      401
right login:      200
api without login:401
plain http:       308 -> https://localhost/
port 8000: 000
```
Port 3000 first answered 200: that was the ordinary dev stack (`nocap-web-1`), not the production
one (`docker compose -p zznocapprod port web 3000` → "no port 3000/tcp"). Headers: HSTS
`max-age=31536000`, the app's own Content-Security-Policy, no `Server`.

**Smoke test through Caddy with the login** (`NOCAP_SMOKE_AUTH=... NOCAP_SMOKE_INSECURE=1 sh scripts/smoke.sh https://localhost`):
```
validator/fixtures/01.01a-INVOICE_ubl.xml
  KoSIT: accept (outcome valid, 0 errors)
data/broken/ubl-no-buyer-reference.xml
  KoSIT: reject (outcome invalid, 1 errors)
  rules in the findings: BR-DE-15 BR-DE-TMP-32
smoke test passed: one real accept, one real reject
```
Without the login it stops with "asks for the preview login".

**The upload limit counts visitors, not Caddy** (`NOCAP_UPLOADS_PER_MINUTE=2`, three containers on
the `edge` network uploading at once, 3 uploads each; visitor C sent a different fake
`X-Forwarded-For` each time):
```
visitor A (172.23.0.3): 202 202 429
visitor B (172.23.0.4): 202 202 429
visitor C (172.23.0.5): 202 202 429
```
A first attempt that also trusted Caddy's address made all visitors share one limit; an echo server in
the API's place showed why (web already passes Caddy's header on), so only web is trusted.

**The public switch is refused while the pages have TODOs** (`NOCAP_SITE_MODE=public sh scripts/production-compose.sh config --quiet`):
```
Production secret check: NOCAP_SITE_MODE=public is refused: frontend/src/app/privacy/page.tsx still has a TODO
Production secret check: NOCAP_SITE_MODE=public is refused: frontend/src/app/imprint/page.tsx still has a TODO
```

**Rollback drill** (`scripts/deploy.sh` in a throwaway clone, a good commit, then one whose api never
starts; full log lines in [FAILURES.md](../FAILURES.md), 27 Dec): the broken commit failed its health
check, the good commit was started again and passed the smoke test, the script exited 1, all six
services healthy. The drill found three real bugs in the script, fixed in their own commits.
Not covered: GHCR, SSH and GitHub Actions (images were tagged locally, `NOCAP_DEPLOY_PULL=0`).

**Backup and restore of the real database into the fake bucket** (`sh scripts/backup.sh`, then
`sh scripts/restore-test.sh`, against the production stack):
```
backup: uploaded backups/1798328837.dump (9435 bytes)
restore-test: tables:    live [alembic_version checks]  restored [alembic_version checks]
restore-test: migration: live 0001  restored 0001
restore-test: rows in checks: 22
restore-test: passed: the newest backup restores and matches the live schema
```
The live table had 22 rows at the time; the throwaway database was gone afterwards (count 0).

**Backup tests** (`python -m unittest test_backup`): 4 tests, OK: signed and encrypted upload; a 30-
and a 24-hour-old backup deleted, a 2-hour-old one kept; a wrong key fails and stores nothing;
missing settings and an empty dump are refused.

**Quick suite** (`python tests/ci.py --fast`): `875 run, OK, 8 known local skips, 32 slow tests left
to CI`, 137 s. A first run while the production stack was still busy took 246 s and had one failure:
`test_security_doc.test_ci_never_gets_a_key` forbade any secret in any workflow (see the next section).

## Added on 29 Dec: alerts, image cleanup, log leak check

**Daily health check** (`scripts/server-health.sh`, run over SSH by `.github/workflows/monitor.yml`).
It checks disk, the age of the newest backup in the bucket, the certificate, every container and a
real accept and reject through Caddy, and fails the workflow on any problem. Why this way: GitHub
already emails the owner when a workflow fails, so the alert needs no new service or sign-up.

**Image cleanup** (`scripts/ghcr_prune.py`, Mondays in monitor.yml). Keeps the newest five image
versions plus the live and previous commits and deletes the rest, but only prints what it would do
until the repository variable `GHCR_PRUNE` is `apply`. Why: deleting is the one step here that
cannot be undone, so you see one dry run before it does anything.

**Log leak check** (`scripts/log-leak-check.sh`, in CI's smoke job). Uploads two invoices with a
random marker in the buyer name, invoice number and (broken file) currency, then searches every
container's log for it. Why: SECURITY.md promises no invoice content in logs, and until now no test
read the real containers' logs after a real upload.

Checks, run on 29 Dec on this laptop:

- `python -m unittest test_server_health` (in tests/): 5 tests OK (disk under/over the limit; a
  3-hour-old backup OK; none, or only a 27-hour-old one, is a problem; a bucket it cannot read is a
  problem, not a pass; every check runs after a problem).
- `python -m unittest test_ghcr_prune`: 6 tests OK (newest and protected kept; dry run sends only
  GETs; apply deletes exactly the chosen version in each of the three images; `--keep 1` refused).
- `docker compose up -d --wait` then `sh scripts/log-leak-check.sh`:

  ```
  checks finished: valid file done, broken file done
  searched 947 log lines from every service for the marker
  log leak check passed: no log line contains the invoice values
  ```

  The first try reported "a check did not finish": a check can only be read with the cookie of the
  browser that uploaded it, and the script had none. Fixed with a cookie jar. To make sure the marker
  really went through, a hand upload of the same broken file showed the marker in the result (buyer
  name and currency) and KoSIT's BR-CL-04 for the currency: the values reached KoSIT and came back,
  and still no log had them.
- Not run: `server-health.sh`'s cert, services and smoke checks (they need the production stack
  behind Caddy with a real domain), monitor.yml itself, and any deletion in GitHub's registry.

## Choices I made that you did not decide

All in [DECISIONS.md](../DECISIONS.md), 27 Dec:

- The **preview login** (Caddy basic auth) is how "non-public" is done, and a check refuses public mode.
- **curl's AWS signing** instead of the AWS command-line tool.
- Backups kept **23 hours** by the script (so one is left after each daily run) plus a **1-day**
  lifecycle rule; the backup key may put, get, list and delete under `backups/` only. Your decision 2
  said "a key that can only write there"; deleting and the restore test need more, so I widened it to
  exactly those four actions.
- **Rollback on the same server**, by commit, with a minute or two of downtime per deploy.
- The **migration runs in a worker container**, because the api's fixed address is taken.
- The guard `test_ci_never_gets_a_key` now allows **only `deploy.yml`, and only its four secrets**
  (server address, SSH key, host key, GitHub's token); no workflow may name a Claude or AWS key.
- The Claude cap in the worker and P4-01 are **not built** in this phase: your list for this run did
  not include them. Instead the secret check refuses any Claude key on the server.
- 29 Dec: the alert is a failed GitHub workflow (an email), not a paid monitoring service; image
  cleanup keeps 5 versions and starts as a dry run; monitor.yml has its own concurrency group, so it
  can never replace a queued deploy.

## Not done

- Nothing is live: no server, domain, bucket, budget alert, GitHub secrets or Claude limit (your steps).
- `server-setup.sh`, the SSH deploy, GHCR and the whole workflow have **not run** anywhere real. The
  deploy workflow file only runs from main, so it is first exercised after you merge.
- The rollback drill ran on the laptop, not on the server through GitHub Actions.
- The 24-hour deletion check on the live server (DEPLOY.md) is not done.
- The worker's 10 EUR monthly cap and P4-01 (backlog).
- monitor.yml and server-health.sh have not run on a server; no alert for rising error rates in the app.
- Privacy and imprint pages: TODOs left as they are, as you asked; they need the 48-hour backup sentence.
- Image cleanup is a dry run until you set `GHCR_PRUNE=apply`; never run against the real registry.

## Interview questions

1. Caddy replaces `X-Forwarded-For`, and the API trusts that header only from the web container. What
   would a visitor be able to do if the API also trusted Caddy's address, and how did the test show it?
2. `deploy.sh` rolls back by starting the previous commit. Which kind of database migration would make
   that rollback fail too, and how do you avoid writing one?
3. Why does the deploy job have no AWS key at all, and what does the server use to pull the images?
4. A deleted invoice can live in a backup for up to 48 hours. Walk through where that number comes
   from, and what would change it.
5. The rollback drill found three bugs that the unit tests did not. What kind of bug only shows up
   when you run the whole thing, and what does that say about testing shell scripts?

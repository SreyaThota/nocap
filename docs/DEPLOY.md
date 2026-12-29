# Deployment runbook

NoCap runs on **one AWS Lightsail server (4 GB, Ubuntu 24.04 LTS) in Frankfurt (eu-central-1)**, an
EU/EEA region, with the same Docker Compose as on a laptop plus `infra/production.compose.yml`.
There is no Terraform. Everything that costs money or needs an account is done by the owner, by hand,
in the order of the list below. Nothing in this repository buys, creates or signs up for anything.

```
phone ──HTTPS──▶ Caddy :443 ──▶ web :3000 ──/v1──▶ api :8000 ──▶ postgres
 (Lightsail firewall:            (preview login     worker ──▶ kosit
  80, 443, 22 only)               until launch)
GitHub Actions ──SSH (deploy key)──▶ scripts/deploy.sh      images: GHCR (private)
cron 03:17 UTC ──▶ scripts/backup.sh ──▶ S3 bucket in Frankfurt (private, encrypted, 1-day expiry)
```

Only Caddy has host ports (80 and 443). Web, API, Postgres and KoSIT have none; they talk on Docker
networks. Always use `sh scripts/production-compose.sh ...` on the server: it runs the secret check
first, so a missing password or a public site with unfinished legal pages cannot start.

## What you do yourself, in this order

1. **AWS account.** Sign up, turn on MFA for the root user, and do day-to-day work as a separate
   IAM user with MFA, not as root.
2. **Budget alert** (AWS Billing → Budgets → Create budget → Monthly cost budget): 30 EUR a month
   (30 USD if the account shows dollars), email alerts at 80 % of actual cost and 100 % of forecast
   cost. Do this before anything else costs money.
3. **Lightsail server** (Lightsail → Create instance): region Frankfurt (eu-central-1), platform
   Linux, blueprint "OS only → Ubuntu 24.04 LTS", plan 4 GB RAM. Then:
   - Networking → create a **static IP** and attach it to the instance.
   - Networking → IPv4 firewall: keep **SSH (22), HTTP (80), HTTPS (443)** and delete every other
     rule. Do the same for IPv6.
   - SSH: Lightsail gives you a key for the `ubuntu` user. Keep it safe; it is your own way in.
4. **Domain.** Buy one, then add an **A record** for the name you will use (e.g. `nocap.example.de`)
   pointing at the static IP. Caddy can get its certificate only once this record resolves.
5. **S3 bucket for backups** (S3 → Create bucket): region eu-central-1, *Block all public access* on,
   default encryption SSE-S3, **versioning off** (versioning would keep deleted backups). Then:
   - Management → Lifecycle rule: prefix `backups/`, *expire current versions after 1 day*. This
     deletes backups even if the server stops running.
   - IAM → Users → create `nocap-backup` (no console access) with this inline policy, then create
     one access key for it ("application running outside AWS"):

     ```json
     {
       "Version": "2012-10-17",
       "Statement": [
         { "Effect": "Allow", "Action": ["s3:PutObject", "s3:GetObject", "s3:DeleteObject"],
           "Resource": "arn:aws:s3:::YOUR-BUCKET/backups/*" },
         { "Effect": "Allow", "Action": "s3:ListBucket", "Resource": "arn:aws:s3:::YOUR-BUCKET",
           "Condition": { "StringLike": { "s3:prefix": "backups/*" } } }
       ]
     }
     ```

     The key can touch only `backups/` in this bucket. It goes into the server's `.env` (step 7),
     never into GitHub.
6. **Deploy key and server setup.** On your laptop make a key only for GitHub Actions:

   ```sh
   ssh-keygen -t ed25519 -N "" -C github-deploy -f nocap-deploy
   ```

   Log in as `ubuntu` (Lightsail's browser SSH or `ssh -i <lightsail key> ubuntu@<static IP>`), then
   download, **read**, and run the setup script with the public half (`nocap-deploy.pub`):

   ```sh
   curl -fsSLO https://raw.githubusercontent.com/SreyaThota/nocap/main/scripts/server-setup.sh
   less server-setup.sh
   sudo sh server-setup.sh 'ssh-ed25519 AAAA... github-deploy'
   ```

   It turns on automatic security updates, installs Docker, creates the `deploy` user with only that
   key, switches SSH to keys only (no passwords, no root login), clones the repository into
   `/home/deploy/nocap`, writes `.env` with a generated database password, and adds the daily backup.
7. **Fill in the server's `.env`** (`sudo -u deploy nano /home/deploy/nocap/.env`; it is chmod 600):
   - `NOCAP_DOMAIN` — the name from step 4.
   - `NOCAP_SITE_MODE=preview` and a preview login. Make the hash on the server:

     ```sh
     docker run --rm caddy:2.11.9-alpine caddy hash-password
     ```

     `NOCAP_PREVIEW_USER=<name>`, `NOCAP_PREVIEW_HASH='<hash>'` (**single quotes**: the hash has `$`
     signs), and `NOCAP_SMOKE_AUTH='<name>:<password>'` for the deploy's smoke test.
   - `NOCAP_IMAGES=ghcr.io/sreyathota/nocap` (lower case).
   - `NOCAP_BACKUP_BUCKET`, `NOCAP_BACKUP_KEY_ID`, `NOCAP_BACKUP_SECRET` from step 5.
   - `ANTHROPIC_API_KEY` stays **empty** until you decide to switch explanations on. With a key, the
     secret check also requires `NOCAP_USD_PER_EUR` (USD for one EUR) and a `NOCAP_CLAUDE_CAP_EUR` of
     at most 10 (empty = 10); the worker refuses to start without them.
8. **GitHub secrets** (repository → Settings → Secrets and variables → Actions → New repository secret):
   - `DEPLOY_HOST` — the static IP.
   - `DEPLOY_SSH_KEY` — the whole private key file `nocap-deploy` (then delete it from your laptop,
     or keep it in a password manager).
   - `DEPLOY_KNOWN_HOSTS` — the server's host key, so GitHub can tell it is really your server. On
     your laptop run `ssh-keyscan -t ed25519 <static IP>`, and compare its fingerprint
     (`ssh-keyscan -t ed25519 <static IP> | ssh-keygen -lf -`) with the one the server shows in its
     own browser SSH (`ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`). Paste the keyscan line only
     if the two match.

   Until all three exist, the deploy workflow ends green with "Deploy skipped" and does nothing.
9. **First deploy.** Actions → deploy → Run workflow, with the full commit id of main
   (`git rev-parse origin/main`). After it is green, open `https://<domain>` on your phone, log in
   with the preview login, and upload one valid and one invalid invoice (Phase E's "done when").
   Then check GitHub → your profile → Packages: the three `nocap-*` packages must be **private**.
10. **Backup check, once.** On the server, as `deploy`:
    `cd ~/nocap && sh scripts/backup.sh && sh scripts/restore-test.sh`. Both must end with "done" /
    "passed".
    Then Actions → monitor → Run workflow: it must end green ("server health: all checks OK"), and
    check that GitHub emails you about failed workflow runs (section Monitoring).
11. **24-hour deletion check, once:** the section of that name below.
12. **Legal pages, then public.** Fill in the privacy and imprint TODOs (including the backup
    sentence under "Backups" below) and have them, the retention and backup periods, the host region
    and the subprocessors (AWS, GitHub; Anthropic once explanations are on) checked in a **legal
    review**. Only then set `NOCAP_SITE_MODE=public` and redeploy. The secret check refuses public
    mode while either page still contains a `<Todo`.
13. **Claude, only when explanations should go live:** in the Anthropic Console set a monthly spend
    limit of about 10.70 USD (10 EUR), and only after the worker's own cap exists put the key in
    `.env`. Never in GitHub.

## Deploy

A merged pull request is a push to main. When CI passes on it, `.github/workflows/deploy.yml`:

1. builds the backend, web and validator images and pushes them to GHCR as
   `ghcr.io/sreyathota/nocap-<name>:<commit>`, using GitHub's own short-lived token (no AWS key in GitHub);
2. logs in to the server as `deploy` over SSH, checking the host key, hands the registry token over
   on standard input, and runs `sh scripts/deploy.sh <commit>`;
3. `deploy.sh` checks out the commit, pulls its images, migrates the database, starts everything,
   waits for every health check, and runs `scripts/smoke.sh` through Caddy with the preview login.

Deploys never run at the same time; a second one waits. Migrations must stay backward compatible
(add columns, do not drop or rename them in the same release), because a rollback starts the old
code on the new schema.

## Roll back

- **Automatic:** if any step of a deploy fails, `deploy.sh` starts the commit that was live before
  (`.deployed` in the checkout), checks it the same way, and exits 1, so the job is red and GitHub
  emails you. The drill on the laptop, with its log, is in docs/FAILURES.md (27 Dec).
- **By hand, from GitHub:** Actions → deploy → Run workflow, with an older commit of main. Its images
  are already in GHCR, so nothing is rebuilt.
- **By hand, on the server:** `cd ~/nocap && sh scripts/deploy.sh <commit>` (then
  `NOCAP_DEPLOY_PULL=0` if the images are already on the server and GHCR is not logged in).
- **First deploy failed** (nothing to roll back to): read the logs, fix, merge again.
- If an old commit cannot run on the new schema, restore the last backup (below) first.

Never run `down -v` on the server: it deletes the database volume.

## Read the logs

```sh
cd ~/nocap
sh scripts/production-compose.sh ps
sh scripts/production-compose.sh logs --since 30m --tail 200 api worker web kosit caddy
cat ~/backup.log
```

**Log retention:** each container keeps at most 7 files of 10 MB (json-file driver). Caddy writes
no access log, so no visitor address is stored. The app never logs invoice content, file names or
request bodies.

## Backups

**What:** once a day at 03:17 UTC, `scripts/backup.sh` writes a `pg_dump` of the database to
`s3://<bucket>/backups/<epoch>.dump` (encrypted by S3), then deletes every backup older than 23 hours.
The bucket's lifecycle rule deletes anything older than one day as well, in case the server is down.

**How long data lives:** an invoice's database row is deleted 24 hours after upload, and a backup
copy lives at most about 24 hours, so a deleted invoice is gone from every backup **within 48 hours**
of upload. Earlier versions of this runbook claimed at most 24 hours with a 12-hour backup every 12
hours; that was wrong (a copy taken just before deletion lived 36 hours). The privacy page should
say, in its own words: "Uploads and results are deleted after 24 hours; backup copies are deleted
after at most 48 hours." Backups hold the database only; uploaded files are not backed up.

**Restore test** (once on the server, and after any change to the backup):

```sh
cd ~/nocap && sh scripts/restore-test.sh
```

It restores the newest backup into a throwaway database, compares its tables and migration with the
live database, prints the row counts and drops the copy. Tested on the laptop on 27 Dec against the
fake bucket of `tests/fake_s3.py` (docs/walkthroughs/E.md).

**Restore for real** (lost or broken database):

```sh
cd ~/nocap
sh scripts/production-compose.sh stop api worker web caddy
sh scripts/backup-get.sh nocap.dump
sh scripts/production-compose.sh exec -T postgres pg_restore -U nocap -d nocap --clean --if-exists --no-owner < nocap.dump
rm nocap.dump
sh scripts/production-compose.sh up -d --wait
```

## 24-hour deletion check

Once on the live server, with a test invoice from `validator/fixtures/`, never a real one:

1. Upload it through the site and note the check id: the last part of the result page's address
   (`/check/<id>`).
2. More than 24 hours later (plus a minute for the cleanup loop), both must succeed:

   ```sh
   sh scripts/production-compose.sh exec -T postgres psql -U nocap -d nocap -Atc "SELECT count(*) FROM checks WHERE id = 'CHECK_ID'"   # prints 0
   sh scripts/production-compose.sh exec -T api sh -c 'test ! -e /data/uploads/CHECK_ID && echo gone'
   ```

3. Another day later, the backup taken while it existed is gone too: `restore-test.sh` restores
   the newest backup, and the oldest key under `backups/` is less than 24 hours old.

## Rotate a key

- **Deploy SSH key:** make a new pair, put the public half in `/home/deploy/.ssh/authorized_keys`
  (replacing the old line), the private half in the `DEPLOY_SSH_KEY` secret, then run a deploy.
- **Server host key** (only after a rebuild): update `DEPLOY_KNOWN_HOSTS` as in step 8.
- **Backup key:** IAM → `nocap-backup` → create a second key, put it in `.env`, run
  `sh scripts/backup.sh`, then deactivate and delete the old key.
- **Database password:** change it inside Postgres first
  (`... exec postgres psql -U nocap -c "ALTER USER nocap PASSWORD '<new>'"`), then in `.env`, then
  `sh scripts/production-compose.sh up -d --wait`.
- **Preview login:** new hash and `NOCAP_SMOKE_AUTH` in `.env`, then `... up -d --wait caddy`.
- **Claude key:** revoke it in the Anthropic Console, put the new one in `.env`, `... up -d --wait worker`.

All real secrets live only in the server's `.env` (chmod 600) and in GitHub secrets, never in git.

## Monitoring

`.github/workflows/monitor.yml` runs every day at 06:41 UTC (or by hand: Actions → monitor → Run
workflow). It logs in with the deploy key and runs `sh scripts/server-health.sh`, which checks:

| Check | Problem when |
|---|---|
| disk | the root disk is 80 % full or more |
| backup | the newest `backups/<epoch>.dump` in the bucket is 26 hours old or older, or none can be read |
| cert | the certificate Caddy serves expires within 14 days (Caddy renews at 30, so renewal is failing) |
| services | a container is not running or not healthy |
| smoke | the real accept and reject through Caddy fails |

A problem fails the workflow, and GitHub emails you about the failed run: that email is the alert.
Make sure GitHub → Settings → Notifications → Actions sends failed workflows by email. Run the same
check by hand on the server: `cd nocap && sh scripts/server-health.sh`.

Not covered: rising error rates inside the app, and anything between two daily runs. GitHub turns a
scheduled workflow off after 60 days without a commit to the repository (it emails first); a
commit or "Enable workflow" turns it back on.

Image cleanup: on Mondays the same workflow lists old image versions in GitHub's registry and
keeps the newest five plus the live and previous commits (`scripts/ghcr_prune.py`). It only
prints what it would delete until you set the repository variable `GHCR_PRUNE` to `apply`
(Settings → Secrets and variables → Actions → Variables). Read one dry run's output first. Not
tested against the real registry: whether GitHub's own token may delete versions of a
user-owned package depends on the package's settings ("Manage Actions access": give this
repository the Admin role).

## Cost

Lightsail 4 GB: about 22 EUR a month, which includes the static IP, 80 GB disk and 4 TB transfer
(AWS price list, 26 Dec 2026, at 1.0704 USD per EUR). S3 for one small dump a day: cents. GHCR: check
GitHub's current Packages storage pricing before the first deploy; every deployed commit adds three
images; the Monday cleanup in monitor.yml keeps the newest five once you switch it on (Monitoring). Domain: whatever the
registrar charges. The budget alert (step 2) is the guard; the Claude cap (step 13) the second.
Any spending decision is the owner's.

## Host notes

- The host disk is not a backup; S3 is. Do not turn on Lightsail automatic snapshots: they would
  keep invoice data longer than the privacy page promises.
- Docker's `proxy` network uses `172.31.0.0/24`. If that ever overlaps another network on the host,
  change the subnet, the addresses of web (`.2`), api (`.3`), caddy (`.4`) and `FORWARDED_ALLOW_IPS`
  together, then run the tests.
- TLS: Caddy gets and renews the certificate itself (Let's Encrypt) and stores it in the
  `caddy_data` volume. HTTP redirects to HTTPS. DNS must point at the server first.
- Upload limits stay per visitor behind Caddy: Caddy replaces any `X-Forwarded-For` a visitor sends,
  and the API trusts that header only from the web container (tested 27 Dec: three visitors each got
  their own limit, and faking the header gained nothing).

## Before going public

- [ ] Steps 1–11 done; the deploy and the backup are green.
- [ ] Privacy and imprint pages without TODO, with the real controller details, and a legal review
      of both, of retention and backups, of the host region and of the subprocessors.
- [ ] `NOCAP_SITE_MODE=public` set and deployed (the check refuses it before the pages are done).

Until then the site stays behind the preview login. Do not share the address or accept real invoices.

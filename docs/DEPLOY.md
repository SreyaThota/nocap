# Deployment runbook (preparation only)

This runbook prepares the existing `web`, `api`, `worker`, `postgres` and `kosit` services for a
future host. It does not choose a provider or domain, create infrastructure, or authorize a launch.
The host-level TLS reverse proxy is intentionally outside Compose; Compose publishes only the web
service on `127.0.0.1:3000` (or `NOCAP_WEB_PORT`). The API, PostgreSQL and KoSIT have no host port.
The production overlay is `infra/production.compose.yml`; use
`sh scripts/production-compose.sh ...` so production-secret checks cannot be skipped accidentally.

## EU/EEA host selection

The owner must compare providers before buying anything. Require a documented EU/EEA region for the
compute, disk, snapshots and backups; a data-processing agreement and subprocessor list; support for
encrypted storage, security updates, firewall rules and export/deletion; and an incident contact and
clear billing limits. Confirm the provider's control-plane/support access and transfer terms with
legal counsel. Record the selected region and provider in the final privacy notice. No provider,
region, price, host size or public IP is selected here.

The app's current storage is a local named volume, not S3. Keep the host disk encrypted and
capacity-monitored; do not treat Docker volumes as backups. A lost upload is not recoverable from the
database dump alone.

## DNS, TLS and request routing

1. Owner-only: choose and pay for a domain and host, then point the required DNS records at the
   provider-assigned address. Do not copy a sample or placeholder address into DNS.
2. Install and maintain a host-level reverse proxy with inbound TCP 80/443 only. Configure its
   upstream as `http://127.0.0.1:3000` (or the chosen loopback `NOCAP_WEB_PORT`) and enable HTTPS
   with an automatically renewed certificate. Redirect HTTP to HTTPS and test renewal before launch.
3. Configure the proxy to **replace** `X-Forwarded-For` with the connecting client address and set
   `X-Forwarded-Proto` from the TLS connection. Do not pass client-supplied values through or append
   untrusted forwarding chains. If a trusted CDN/load balancer is later introduced, document and
   verify its exact trust chain first.
4. The overlay gives `web` the private address `172.31.0.2` and trusts forwarded IP/scheme headers
   only from that address. The `proxy` bridge is internal; the API is attached to it and to the
   existing internal service network. Confirm `172.31.0.0/24` does not overlap a host/VPN/network
   range before starting the stack. If it does, update the subnet and both container addresses and
   the API `FORWARDED_ALLOW_IPS` value together, then rerun the config and tests.
5. Verify the public firewall has no direct route to ports 3000, 8000, 5432 or 8080. Only the
   host reverse proxy should accept public web traffic; no hostname or public IP is baked into this
   repository.

## Environment and secrets

Create a local `.env` from `.env.example`; do not commit it. The repository ignores `.env` and
`.env.*`. Keep it readable only by the deployment operator (`chmod 600 .env`). Before each
production Compose command, the wrapper validates secrets without printing their values.

- Set `POSTGRES_PASSWORD` to a unique, generated value of at least 32 alphanumeric characters.
  The URL format used by the existing app requires alphanumeric characters. Local defaults,
  examples, repeated characters and placeholder values are rejected.
- `ANTHROPIC_API_KEY` may remain empty (written explanations still work); if enabled, set only the
  real owner-provisioned key. Do not put it in CI. The compose model gives it only to `worker`.
- Review retention (24 hours), upload limit, model name and loopback web port. Leave the API,
  database and KoSIT unbound to host ports.
- Store secret-bearing backups separately, encrypted, access-controlled and with a deletion policy
  that preserves the 24-hour invoice-data limit. Do not use CI configuration output as a place to
  inspect interpolated secrets.

Safe, non-starting configuration check:

```sh
POSTGRES_PASSWORD="$(python3 -c 'import secrets; print(secrets.token_hex(24))')" \
  sh scripts/production-compose.sh config --quiet
```

This generates a throwaway configuration-only value; the wrapper validates it and Compose starts no
containers. Never use a generated test value to start services.

## Database backup and restore drill

Run this on the chosen host after real secrets have been set. The example uses a local protected
directory; select a provider-approved encrypted destination before launch. The backup contains
invoice-derived results and identifiers, so use a backup cadence of at least every 12 hours and
expire each copy no later than 12 hours after creation. This bounds a copied row's lifetime to at
most 24 hours from upload. Alert on missed backup and missed backup deletion. Do not retain snapshots
or WAL archives longer without changing the user-facing retention promise and getting legal review.

```sh
umask 077
mkdir -p "$HOME/nocap-backups"
sh scripts/production-compose.sh exec -T postgres \
  pg_dump -U nocap -d nocap -Fc > "$HOME/nocap-backups/nocap.dump"
```

For the drill, restore into a temporary database on the same protected host, verify the expected
schema and row count, then drop the drill database and securely remove the dump before its 12-hour
expiry. Do not restore into production as a test:

```sh
sh scripts/production-compose.sh exec -T postgres createdb -U nocap nocap_restore_drill
sh scripts/production-compose.sh exec -T postgres \
  pg_restore -U nocap -d nocap_restore_drill --no-owner < "$HOME/nocap-backups/nocap.dump"
sh scripts/production-compose.sh exec -T postgres \
  psql -U nocap -d nocap_restore_drill -c 'SELECT count(*) FROM checks;'
sh scripts/production-compose.sh exec -T postgres dropdb -U nocap nocap_restore_drill
```

Record only the drill time, success/failure, duration and backup age; do not copy invoice rows or
query output into a ticket or log. The database backup does not include the `uploads` or `cache`
volumes. Users must keep their original invoices; restore of the database alone does not restore
reports or pending uploads. A full-service recovery plan would need a separate, equally short-lived
encrypted backup of uploads and its own restore/deletion drill.

## Deploy and rollback

Before launch, take a fresh backup and confirm that the active deploy revision can be recovered.
The first start runs the existing Alembic migrations through the API image. Check release notes for
schema compatibility before rolling back an image; a backup restore may be needed if a migration is
not backward-compatible.

```sh
sh scripts/production-compose.sh config --quiet
sh scripts/production-compose.sh up -d --build --wait --wait-timeout 180
sh scripts/production-compose.sh ps
```

Rollback: stop the affected stack, restore the last known-good code/image revision and redeploy
using the same wrapper. Do not delete the named database volume during rollback. If the schema
cannot be used by the old image, restore the protected pre-deploy database backup to an isolated
database first, verify it, and only then coordinate a controlled recovery. Never run `down -v` on
production.

## Health, smoke checks and monitoring

```sh
sh scripts/production-compose.sh ps
curl -fsS http://127.0.0.1:3000/
curl -fsS https://OWNER_DOMAIN/
sh scripts/smoke.sh http://127.0.0.1:3000
sh scripts/production-compose.sh logs --since 15m --tail 200 api worker web postgres kosit
```

The loopback URL is for the host proxy/operator; replace `OWNER_DOMAIN` only after the owner has
chosen a real domain. Check all five Compose health states, then run the smoke test through `web`;
it uploads one valid and one intentionally invalid fixture through the same `/v1` path as a browser.
Never use a real invoice as a smoke fixture. Check certificate renewal, disk free space, memory/CPU,
PostgreSQL reachability, worker backlog/failures, KoSIT health, 5xx/rate-limit trends and backup
age. Minimum alerts: any unhealthy service, disk above 80%, failed backup/deletion, TLS renewal
failure or a sustained rise in worker/API failures. Alert delivery and contacts are owner decisions.

## Log retention, data retention and deletion verification

The overlay caps each Docker JSON log at 10 MiB with at most seven files. This is a size cap, not a
time guarantee; configure host log rotation and the reverse proxy's logs to expire within seven
days. Keep reverse-proxy access logs disabled or anonymized so they do not persist client IPs or
request contents contrary to the current privacy-page draft. Never log request bodies, cookies,
invoice names, invoice markers or query strings. Restrict log and backup access to the operator.

Before launch, verify automatic deletion with a synthetic, non-personal test upload and its check ID:

1. Confirm the API reports `delete_after` approximately 24 hours after upload and the file exists
   under `/data/uploads/<check-id>` in the shared upload volume.
2. After `delete_after` plus the worker cleanup interval (60 seconds), check that PostgreSQL has
   no matching `checks` row and that the upload directory no longer exists:

   ```sh
   sh scripts/production-compose.sh exec -T postgres \
     psql -U nocap -d nocap -Atc "SELECT count(*) FROM checks WHERE id = 'CHECK_UUID';"
   sh scripts/production-compose.sh exec -T api \
     sh -c 'test ! -e "/data/uploads/CHECK_UUID"'
   ```

   Replace `CHECK_UUID` with the test check's UUID. Both checks must succeed (row count `0`, file
   absent). Record only pass/fail and elapsed time. Also verify the corresponding backup copy and
   any temporary dump expire on schedule; deleting the live row does not erase older backups.

## Cost limits

No host, domain, paid account, storage bucket or model key is configured by this change. Before
purchase, the owner must set a monthly budget and billing alerts. The overlay bounds container CPU,
memory, PIDs and Docker log size. Keep the model key empty unless explanations are intentionally
enabled; model calls are paid per rejected finding. The API upload rate limit and 10 MiB file limit
remain in effect. Monitor disk/backups and shut down non-production test stacks promptly.

## Owner-only pre-launch gate

Public launch is blocked until the owner completes and records every item below:

- [ ] Choose and pay for the EU/EEA host and domain; set real DNS records and a public firewall.
- [ ] Add actual controller identity and contact/address details to the privacy and imprint pages.
      The current `TODO` values are deliberate; no identity or address is fabricated here.
- [ ] Have both legal pages, retention/backups, subprocessors, transfers and the actual host region
      reviewed by qualified legal counsel; publish only after the review is complete.
- [ ] Generate and install real production secrets in a protected `.env` (and the optional model
      key only if intended); run the secret check and config validation.
- [ ] Complete the encrypted backup/restore and 24-hour deletion drills, configure monitoring and
      alert contacts, and verify HTTPS renewal and proxy header replacement.

Until every box is checked, do not point public DNS at the service or accept real invoices.

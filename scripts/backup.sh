#!/bin/sh
# Daily database backup on the server (cron, installed by scripts/server-setup.sh):
#
#   sh scripts/backup.sh
#
# 1. pg_dump of the live database (custom format, compressed) into a private temporary file.
# 2. Upload to the private S3 bucket in Frankfurt, encrypted there (SSE-S3), as backups/<epoch>.dump.
# 3. Delete every backup older than NOCAP_BACKUP_KEEP_HOURS (default 23, so with one run a day
#    only the newest copy is left). The bucket's lifecycle rule (1 day) is the second line of
#    defence if this server stops running: docs/DEPLOY.md.
#
# Invoice rows live at most 24 hours in the database and a copy at most about 24 hours in the
# bucket, so a deleted invoice is gone from every backup after at most 48 hours.
#
# Settings come from .env (read as text, never executed): NOCAP_BACKUP_BUCKET,
# NOCAP_BACKUP_KEY_ID, NOCAP_BACKUP_SECRET; optional NOCAP_BACKUP_KEEP_HOURS and NOCAP_BACKUP_URL
# (another S3 address, for the fake bucket in tests/test_backup.py).
# Tests only: NOCAP_BACKUP_DUMP_FILE uploads that file instead of making a dump.
#
# Needs curl 7.75 or newer (AWS request signing built in); Ubuntu 24.04 has 8.5.
set -eu
cd "$(dirname "$0")/.."
. scripts/s3.sh

work=$(mktemp -d)
trap 'rm -rf "$work" "$s3_config"' EXIT # replaces the trap of s3.sh
chmod 700 "$work"
dump=$work/nocap.dump
now=$(date -u +%s)
keep_hours=$(setting NOCAP_BACKUP_KEEP_HOURS)
keep_hours=${keep_hours:-23}

log() { printf '%s backup: %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*"; }

if [ -n "${NOCAP_BACKUP_DUMP_FILE:-}" ]; then
    cp "$NOCAP_BACKUP_DUMP_FILE" "$dump"
else
    sh scripts/production-compose.sh exec -T postgres pg_dump -U nocap -d nocap --format=custom >"$dump"
fi
size=$(wc -c <"$dump" | tr -d ' ')
if [ "$size" -lt 100 ]; then
    log "the dump has only $size bytes: not uploading it"
    exit 1
fi

key=backups/$now.dump
s3_put "$key" "$dump"
log "uploaded $key ($size bytes)"

for old in $(s3_list backups/); do
    stamp=${old#backups/}
    stamp=${stamp%.dump}
    case $stamp in *[!0-9]* | "") continue ;; esac
    if [ $((now - stamp)) -gt $((keep_hours * 3600)) ]; then
        s3_delete "$old"
        log "deleted $old ($(((now - stamp) / 3600)) hours old)"
    fi
done
log "done"

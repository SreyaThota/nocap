#!/bin/sh
# Proves the newest backup can be restored, without touching the live database:
#
#   sh scripts/restore-test.sh
#
# Downloads the newest backups/<epoch>.dump, restores it into a throwaway database
# (nocap_restore_test) in the same Postgres container, compares its migration version and tables
# with the live database, prints the row counts, and drops the throwaway database again.
# Run it once after the first backup on the server, and after any change to the backup.
# Restoring for real (after a lost disk) is a different, manual procedure: docs/DEPLOY.md.
set -eu
cd "$(dirname "$0")/.."
. scripts/s3.sh

work=$(mktemp -d)
trap 'rm -rf "$work" "$s3_config"; drop_scratch' EXIT
chmod 700 "$work"
scratch=nocap_restore_test

log() { printf '%s restore-test: %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*"; }
psql_in() { # psql_in DATABASE SQL
    sh scripts/production-compose.sh exec -T postgres psql -U nocap -d "$1" -v ON_ERROR_STOP=1 -tAc "$2"
}
drop_scratch() { psql_in nocap "DROP DATABASE IF EXISTS $scratch" >/dev/null 2>&1 || true; }

newest=$(s3_list backups/ | sort -t / -k 2 -n | tail -n 1)
if [ -z "$newest" ]; then
    log "no backup in the bucket yet: run sh scripts/backup.sh first"
    exit 1
fi
s3_get "$newest" "$work/nocap.dump"
log "downloaded $newest ($(wc -c <"$work/nocap.dump" | tr -d ' ') bytes)"

drop_scratch
psql_in nocap "CREATE DATABASE $scratch" >/dev/null
sh scripts/production-compose.sh exec -T postgres \
    pg_restore -U nocap -d "$scratch" --no-owner --exit-on-error <"$work/nocap.dump"
log "restored into $scratch"

tables="SELECT string_agg(table_name, ' ' ORDER BY table_name) FROM information_schema.tables WHERE table_schema = 'public'"
version="SELECT version_num FROM alembic_version"
live_tables=$(psql_in nocap "$tables")
copy_tables=$(psql_in "$scratch" "$tables")
live_version=$(psql_in nocap "$version")
copy_version=$(psql_in "$scratch" "$version")
log "tables:    live [$live_tables]  restored [$copy_tables]"
log "migration: live $live_version  restored $copy_version"
for table in $copy_tables; do
    log "rows in $table: $(psql_in "$scratch" "SELECT count(*) FROM \"$table\"")"
done
if [ "$live_tables" != "$copy_tables" ] || [ "$live_version" != "$copy_version" ]; then
    log "FAILED: the restored copy does not match the live schema"
    exit 1
fi
log "passed: the newest backup restores and matches the live schema"

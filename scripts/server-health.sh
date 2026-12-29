#!/bin/sh
# Daily health check on the server, run over SSH by .github/workflows/monitor.yml:
#
#   sh scripts/server-health.sh
#
# Checks, each printed as OK or PROBLEM:
#   disk     the root disk is below NOCAP_HEALTH_DISK_PERCENT full (default 80)
#   backup   the newest backups/<epoch>.dump in the bucket is younger than 26 hours
#            (the cron runs once a day; 2 hours of margin)
#   cert     the certificate Caddy serves for NOCAP_DOMAIN is valid for 14 more days
#            (Caddy renews 30 days before the end, so 14 means renewal has been failing for weeks)
#   services every container is running and, where it has a health check, healthy
#   smoke    scripts/smoke.sh through Caddy: one real accept and one real reject
#
# Exit 1 when any check has a problem. The workflow then fails, and GitHub emails the owner:
# that email is the alert. NOCAP_HEALTH_CHECKS picks checks by name (tests run only some).
# Prints no invoice data and no setting values, only the check names and numbers.
set -u
cd "$(dirname "$0")/.."

env_value() { # env_value NAME: one value from .env, read as text (as in scripts/deploy.sh)
    [ -f .env ] || return 0
    sed -n "s/^$1=//p" .env | tail -n 1 | sed "s/^'\(.*\)'\$/\1/; s/^\"\(.*\)\"\$/\1/"
}

checks=${NOCAP_HEALTH_CHECKS:-disk backup cert services smoke}
problems=0
report() { # report CHECK OK|PROBLEM TEXT
    printf '%-9s %-8s %s\n' "$1" "$2" "$3"
    if [ "$2" = PROBLEM ]; then problems=$((problems + 1)); fi
}

check_disk() {
    limit=${NOCAP_HEALTH_DISK_PERCENT:-80}
    used=$(df -P "${NOCAP_HEALTH_DISK_PATH:-/}" | awk 'NR == 2 { sub("%", "", $5); print $5 }')
    if [ -z "$used" ]; then
        report disk PROBLEM "could not read the disk usage"
    elif [ "$used" -ge "$limit" ]; then
        report disk PROBLEM "$used % used (limit $limit %): docker system prune, old images, logs"
    else
        report disk OK "$used % used (limit $limit %)"
    fi
}

check_backup() {
    newest=$( (
        . scripts/s3.sh
        s3_list backups/
    ) 2>&1 | sed -n 's#^backups/\([0-9][0-9]*\)\.dump$#\1#p' | sort -n | tail -n 1)
    if [ -z "$newest" ]; then
        report backup PROBLEM "no backup found in the bucket (or the bucket could not be read)"
        return
    fi
    hours=$((($(date -u +%s) - newest) / 3600))
    if [ "$hours" -ge 26 ]; then
        report backup PROBLEM "newest backup is $hours hours old: read /var/log/syslog for the cron run"
    else
        report backup OK "newest backup is $hours hours old"
    fi
}

check_cert() {
    domain=$(env_value NOCAP_DOMAIN)
    pem=$(printf '' | openssl s_client -connect 127.0.0.1:443 -servername "$domain" 2>/dev/null |
        openssl x509 2>/dev/null)
    if [ -z "$pem" ]; then
        report cert PROBLEM "Caddy served no certificate for $domain"
    elif printf '%s\n' "$pem" | openssl x509 -noout -checkend 1209600 >/dev/null; then
        report cert OK "valid for 14 more days ($(printf '%s\n' "$pem" | openssl x509 -noout -enddate))"
    else
        report cert PROBLEM "expires within 14 days: docker compose logs caddy"
    fi
}

check_services() {
    states=$(sh scripts/production-compose.sh ps --all --format '{{.Service}} {{.State}} {{.Health}}' 2>/dev/null)
    if [ -z "$states" ]; then
        report services PROBLEM "no containers found"
        return
    fi
    bad=$(printf '%s\n' "$states" | awk '$2 != "running" || ($3 != "" && $3 != "healthy") { print $1 }' | tr '\n' ' ')
    if [ -n "$bad" ]; then
        report services PROBLEM "not running or not healthy: $bad"
    else
        report services OK "$(printf '%s\n' "$states" | wc -l | tr -d ' ') containers running and healthy"
    fi
}

check_smoke() {
    domain=$(env_value NOCAP_DOMAIN)
    if NOCAP_SMOKE_AUTH=$(env_value NOCAP_SMOKE_AUTH) NOCAP_SMOKE_RESOLVE="$domain:443:127.0.0.1" \
        sh scripts/smoke.sh "https://$domain" >/dev/null 2>&1; then
        report smoke OK "one real accept and one real reject through Caddy"
    else
        report smoke PROBLEM "the smoke test failed: run sh scripts/smoke.sh by hand to see why"
    fi
}

for name in $checks; do
    case $name in
    disk | backup | cert | services | smoke) "check_$name" ;;
    *) report "$name" PROBLEM "unknown check" ;;
    esac
done
if [ "$problems" -gt 0 ]; then
    echo "server health: $problems problem(s)"
    exit 1
fi
echo "server health: all checks OK"

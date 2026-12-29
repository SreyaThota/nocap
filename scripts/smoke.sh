#!/bin/sh
# Upload one valid and one broken invoice to a running NoCap and print what KoSIT said.
#
#   docker compose up --build -d --wait
#   sh scripts/smoke.sh                        (or: sh scripts/smoke.sh http://127.0.0.1:8000)
#   sh scripts/smoke.sh http://127.0.0.1:3000  (through the web app, as in production)
#   NOCAP_SMOKE_AUTH=user:password sh scripts/smoke.sh https://your.domain   (the live server in
#                                              preview mode; the deploy job does this after a deploy)
# NOCAP_SMOKE_RESOLVE=host:443:127.0.0.1 sends the requests to that address instead of the DNS
# answer, with the real name and certificate (scripts/deploy.sh: the server checks its own Caddy).
#
# NOCAP_SMOKE_AUTH: the preview login, sent as HTTP basic auth (curl reads it from a file, so it
# shows up in no process list). NOCAP_SMOKE_INSECURE=1 accepts a self-signed certificate: only for a
# local test of the production setup with NOCAP_DOMAIN=localhost, never for the live URL.
#
# Needs sh and curl (Git Bash on Windows has both). Exit 0 only when KoSIT accepted the first
# file and rejected the second.
set -eu

base=${1:-http://127.0.0.1:${NOCAP_PORT:-8000}}
cd "$(dirname "$0")/.."
cookies=$(mktemp)
config=$(mktemp)
trap 'rm -f "$cookies" "$config"' EXIT
chmod 600 "$config"
if [ -n "${NOCAP_SMOKE_AUTH:-}" ]; then
    printf 'user = "%s"\n' "$NOCAP_SMOKE_AUTH" >"$config"
fi
if [ -n "${NOCAP_SMOKE_RESOLVE:-}" ]; then # host:443:address, e.g. the server checking itself
    printf 'resolve = "%s"\n' "$NOCAP_SMOKE_RESOLVE" >>"$config"
fi
if [ "${NOCAP_SMOKE_INSECURE:-}" = 1 ]; then
    printf 'insecure\n' >>"$config"
fi

request() {
    curl -K "$config" -sS --fail-with-body --max-time 30 -b "$cookies" -c "$cookies" "$@"
}

field() { # field NAME JSON: the first text value of "NAME"
    printf '%s' "$2" | grep -o "\"$1\":\"[^\"]*\"" | head -n 1 | cut -d '"' -f 4
}

check() { # check FILE EXPECTED [RULE]: upload, wait, print, compare KoSIT's assessment (and rule)
    printf '\n%s\n' "$1"
    created=$(request -F "file=@$1" "$base/v1/checks") || {
        printf '  upload refused: %s\n' "$created"
        return 1
    }
    id=$(field id "$created")
    status=queued
    seconds=0
    while [ "$status" != done ] && [ "$status" != failed ]; do
        seconds=$((seconds + 1))
        if [ "$seconds" -gt 180 ]; then
            printf '  still %s after 180 s (docker compose logs worker)\n' "$status"
            return 1
        fi
        sleep 1
        current=$(request "$base/v1/checks/$id")
        status=$(field status "$current")
    done
    if [ "$status" = failed ]; then
        printf '  failed: %s\n' "$(field detail "$current")"
        return 1
    fi
    result=$(request "$base/v1/checks/$id/result")
    assessment=$(field assessment "$result")
    errors=$(printf '%s' "$result" | grep -o '"counts":{"error":[0-9]*' | cut -d : -f 3)
    rules=$(printf '%s' "$result" | grep -o '"rule_id":"[^"]*"' | cut -d '"' -f 4 | tr '\n' ' ')
    printf '  done after about %s s\n' "$seconds"
    printf '  KoSIT: %s (outcome %s, %s errors)\n' "$assessment" "$(field outcome "$result")" "$errors"
    printf '  rules in the findings: %s\n' "${rules:-none}"
    if [ "$assessment" != "$2" ]; then
        printf '  EXPECTED %s\n' "$2"
        return 1
    fi
    if [ -n "${3:-}" ] && ! printf '%s' " $rules" | grep -q " $3 "; then
        printf '  EXPECTED rule %s\n' "$3"
        return 1
    fi
}

answer=$(curl -K "$config" -s -o /dev/null -w '%{http_code}' --max-time 10 "$base/v1/checks" || true)
if [ "$answer" = 401 ]; then
    echo "$base asks for the preview login: set NOCAP_SMOKE_AUTH=user:password (it was missing or wrong)"
    exit 1
fi
if [ "$answer" != 200 ]; then
    echo "NoCap is not answering at $base (HTTP ${answer:-none}). Start it: docker compose up --build -d --wait"
    exit 1
fi
failures=0
check validator/fixtures/01.01a-INVOICE_ubl.xml accept || failures=$((failures + 1))
check data/broken/ubl-no-buyer-reference.xml reject BR-DE-15 || failures=$((failures + 1))
printf '\n'
if [ "$failures" -gt 0 ]; then
    echo "smoke test FAILED"
    exit 1
fi
echo "smoke test passed: one real accept, one real reject"

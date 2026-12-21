#!/bin/sh
# Upload one valid and one broken invoice to a running NoCap and print what KoSIT said.
#
#   docker compose up --build -d --wait
#   sh scripts/smoke.sh                        (or: sh scripts/smoke.sh http://127.0.0.1:8000)
#   sh scripts/smoke.sh http://127.0.0.1:3000  (through the web app, as in production)
#
# Needs sh and curl (Git Bash on Windows has both). Exit 0 only when KoSIT accepted the first
# file and rejected the second.
set -eu

base=${1:-http://127.0.0.1:${NOCAP_PORT:-8000}}
cd "$(dirname "$0")/.."
cookies=$(mktemp)
trap 'rm -f "$cookies"' EXIT

request() {
    curl -sS --fail-with-body --max-time 30 -b "$cookies" -c "$cookies" "$@"
}

field() { # field NAME JSON: the first text value of "NAME"
    printf '%s' "$2" | grep -o "\"$1\":\"[^\"]*\"" | head -n 1 | cut -d '"' -f 4
}

check() { # check FILE EXPECTED: upload, wait, print, and compare KoSIT's assessment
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
}

if ! curl -fsS --max-time 10 "$base/v1/checks" >/dev/null; then
    echo "NoCap is not answering at $base. Start it: docker compose up --build -d --wait"
    exit 1
fi
failures=0
check validator/fixtures/01.01a-INVOICE_ubl.xml accept || failures=$((failures + 1))
check data/broken/ubl-no-buyer-reference.xml reject || failures=$((failures + 1))
printf '\n'
if [ "$failures" -gt 0 ]; then
    echo "smoke test FAILED"
    exit 1
fi
echo "smoke test passed: one real accept, one real reject"

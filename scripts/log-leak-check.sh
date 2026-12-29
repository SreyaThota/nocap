#!/bin/sh
# Does invoice content end up in a log? Upload two invoices that carry a random marker in the
# buyer name, the invoice number and (in the broken one) the currency code, wait until NoCap has
# checked them, then search every container's log for the marker.
#
#   docker compose up --build -d --wait
#   sh scripts/log-leak-check.sh            (local stack, API on port 8000; CI's smoke job runs this)
#
# NOCAP_COMPOSE replaces "docker compose" for reading the logs (another project or file).
#
# Exit 0 only when both checks finished and no log line contains the marker. The marker is random
# per run, so an old log cannot hide a new leak and a found marker can only come from this run.
# The broken file makes KoSIT write an error about the marker value itself, which is the most
# likely way for an invoice value to slip into a log (an error message that is logged whole).
set -eu

base=${1:-http://127.0.0.1:${NOCAP_PORT:-8000}}
compose=${NOCAP_COMPOSE:-docker compose}
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
marker=LEAKCHECK$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n' | tr a-f A-F)

request() { # the cookie jar: a check can only be read by the browser that uploaded it
    curl -sS --fail-with-body --max-time 30 -b "$work/cookies" -c "$work/cookies" "$@"
}

field() { # field NAME JSON: the first text value of "NAME"
    printf '%s' "$2" | grep -o "\"$1\":\"[^\"]*\"" | head -n 1 | cut -d '"' -f 4
}

upload() { # upload FILE: wait until the check is done or failed, print its final status
    created=$(request -F "file=@$1" "$base/v1/checks") || {
        printf 'upload refused'
        return 0
    }
    id=$(field id "$created")
    status=queued
    seconds=0
    while [ "$status" != done ] && [ "$status" != failed ]; do
        seconds=$((seconds + 1))
        if [ "$seconds" -gt 180 ]; then
            break
        fi
        sleep 1
        status=$(field status "$(request "$base/v1/checks/$id" || true)")
    done
    printf '%s' "$status"
}

source=validator/fixtures/01.01a-INVOICE_ubl.xml
sed "s|\[Buyer name\]|Buyer $marker|; s|<cbc:ID>123456XX</cbc:ID>|<cbc:ID>INV-$marker</cbc:ID>|" \
    "$source" >"$work/valid.xml"
sed "s|<cbc:DocumentCurrencyCode>EUR<|<cbc:DocumentCurrencyCode>$marker<|" "$work/valid.xml" >"$work/broken.xml"
for file in "$work/valid.xml" "$work/broken.xml"; do
    if ! grep -q "$marker" "$file"; then
        echo "could not put the marker into $file: the fixture changed"
        exit 1
    fi
done

first=$(upload "$work/valid.xml")
second=$(upload "$work/broken.xml")
echo "checks finished: valid file $first, broken file $second"
if [ "$first" != done ] || [ "$second" != done ]; then
    echo "log leak check FAILED: a check did not finish, so the logs prove nothing"
    exit 1
fi

$compose logs --no-color --timestamps >"$work/logs.txt" 2>&1
lines=$(wc -l <"$work/logs.txt" | tr -d ' ')
found=$(grep -c "$marker" "$work/logs.txt" || true)
echo "searched $lines log lines from every service for the marker"
if [ "$found" -gt 0 ]; then
    echo "log leak check FAILED: $found log lines contain invoice content (marker shown as ***):"
    grep "$marker" "$work/logs.txt" | sed "s/$marker/***/g" | head -n 20
    exit 1
fi
echo "log leak check passed: no log line contains the invoice values"

#!/bin/sh
# Runs on the server, in the checkout of this repository (/home/deploy/nocap):
#
#   sh scripts/deploy.sh <commit>
#
# .github/workflows/deploy.yml calls it over SSH after every merge to main; a rollback by hand is
# the same command with an older commit. Steps: check out the commit, pull its images, migrate the
# database, start everything, wait for the health checks, then run scripts/smoke.sh through Caddy.
# If any step fails, it starts the commit that was live before (.deployed) and exits 1.
#
# NOCAP_DEPLOY_PULL=0 skips `docker compose pull` (only for the local rollback drill, where the
# images are built on the laptop and there is no registry).
set -eu

# The checkout below changes this very file. sh reads a script while it runs it, so run a copy.
if [ -z "${NOCAP_DEPLOY_COPY:-}" ]; then
    repo=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
    copy=$(mktemp)
    cp "$0" "$copy"
    NOCAP_DEPLOY_COPY=$copy NOCAP_DEPLOY_REPO=$repo exec sh "$copy" "$@"
fi
trap 'rm -f "$NOCAP_DEPLOY_COPY"' EXIT
cd "$NOCAP_DEPLOY_REPO"

target=${1:?usage: sh scripts/deploy.sh <commit>}
case $target in
    *[!0-9a-f]* | "") echo "deploy: give a full commit id (40 hex characters), not '$target'"; exit 2 ;;
esac
[ ${#target} -eq 40 ] || { echo "deploy: give a full commit id (40 hex characters)"; exit 2; }
previous=$(cat .deployed 2>/dev/null || true)

env_value() { # env_value NAME: one value from .env, read as text (the file is never executed)
    sed -n "s/^$1=//p" .env | tail -n 1 | sed "s/^'\(.*\)'\$/\1/; s/^\"\(.*\)\"\$/\1/"
}

log() { printf '%s deploy: %s\n' "$(date -u +%H:%M:%S)" "$*"; }

compose() { sh scripts/production-compose.sh "$@"; }

start() { # start COMMIT: check out, pull, migrate, start, wait, smoke
    # `if start` turns set -e off inside this function, so every step says `|| return 1`.
    log "checking out $1"
    git fetch -q origin "$1" 2>/dev/null || true # a local drill has the commit already
    git checkout -q --detach "$1" || return 1
    NOCAP_IMAGE_TAG=$1
    export NOCAP_IMAGE_TAG
    if [ "${NOCAP_DEPLOY_PULL:-1}" != 0 ]; then
        log "pulling the images of $1"
        compose pull --quiet || return 1
    fi
    log "migrating the database"
    compose up -d --no-build --wait --wait-timeout 120 postgres || return 1
    # worker: same image and database as api, but no fixed address that the live api holds
    compose run --rm --no-deps worker python -m nocap.db || return 1
    log "starting all services"
    compose up -d --no-build --wait --wait-timeout 300 --remove-orphans || return 1
    log "smoke test through Caddy"
    domain=$(env_value NOCAP_DOMAIN)
    NOCAP_SMOKE_AUTH=$(env_value NOCAP_SMOKE_AUTH) \
        NOCAP_SMOKE_RESOLVE="$domain:443:127.0.0.1" \
        NOCAP_SMOKE_INSECURE=${NOCAP_SMOKE_INSECURE:-} \
        sh scripts/smoke.sh "https://$domain" || return 1
}

if start "$target"; then
    if [ "$previous" != "$target" ]; then
        printf '%s\n' "$previous" >.deployed.previous
    fi
    printf '%s\n' "$target" >.deployed
    log "live: $target"
    exit 0
fi

log "FAILED: $target did not come up healthy"
if [ -z "$previous" ] || [ "$previous" = "$target" ]; then
    log "no earlier commit to go back to; the server is left as it is (docs/DEPLOY.md, Roll back)"
    exit 1
fi
log "rolling back to $previous"
if start "$previous"; then
    log "rolled back: $previous is live again"
else
    log "ROLLBACK FAILED as well: see docs/DEPLOY.md, Read the logs"
fi
exit 1

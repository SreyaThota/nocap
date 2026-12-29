#!/bin/sh
set -eu

repo=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
cd "$repo"
python3 scripts/check_production_secrets.py
# The images of the commit that is live (scripts/deploy.sh writes .deployed), so a hand-typed
# `logs`, `ps` or `up` uses them too. An exported NOCAP_IMAGE_TAG wins.
if [ -z "${NOCAP_IMAGE_TAG:-}" ] && [ -f .deployed ]; then
    NOCAP_IMAGE_TAG=$(cat .deployed)
    export NOCAP_IMAGE_TAG
fi
exec docker compose -f docker-compose.yml -f infra/production.compose.yml "$@"

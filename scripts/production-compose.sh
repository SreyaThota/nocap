#!/bin/sh
set -eu

repo=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
cd "$repo"
python3 scripts/check_production_secrets.py
exec docker compose -f docker-compose.yml -f infra/production.compose.yml "$@"

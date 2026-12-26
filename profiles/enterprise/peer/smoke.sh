#!/usr/bin/env bash
# CI only. Run against the local gun-peer image on a disposable runner.
set -euo pipefail
cd "$(dirname "$0")/.."
export SPANOPTICON_CONFIG_DIR="${RUNNER_TEMP:?}" COMPOSE_FILE=compose.s3rch-peer.yaml
export COMPOSE_PROJECT_NAME="gun-peer-smoke-${GITHUB_RUN_ID:?}"
echo "S3RCH_TEST_ORIGIN_ID=$(cat /proc/sys/kernel/random/uuid)" > "$RUNNER_TEMP/s3rch-peer.env"
trap 'docker compose down -v' EXIT
docker compose up --pull never --wait --wait-timeout 90
docker compose exec -T s3rch-peer node --input-type=module - write < peer/smoke.mjs
docker compose up --pull never --force-recreate --wait --wait-timeout 90
docker compose exec -T s3rch-peer node --input-type=module - read < peer/smoke.mjs

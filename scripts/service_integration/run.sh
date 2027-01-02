#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/../.."
export GRANT_TMP
GRANT_TMP=$(mktemp -d)
pids=()
cleanup() {
  for pid in "${pids[@]}"; do kill "$pid" 2>/dev/null || true; done
  wait || true
  if [[ -n ${db:-} ]]; then docker rm -f "$db" >/dev/null; fi
  rm -rf -- "$GRANT_TMP"
}
trap cleanup EXIT

release() {
  local repo=$1 tag=$2 dest="$GRANT_TMP/$3"
  git init -q "$dest"
  git -C "$dest" fetch -q --depth=1 "https://github.com/hyperme-sh/$repo.git" "refs/tags/$tag"
  git -C "$dest" checkout -q --detach FETCH_HEAD
  printf "Testing %s %s (%s)\n" "$repo" "$tag" "$(git -C "$dest" rev-parse HEAD)"
  local builder="$PWD/scripts/service_integration/wheels.py"
  (cd "$dest" && "$(uv python find 3.13)" "$builder")
}
uv python install 3.13
release plane v0.2.213 plane
release acl-service v0.2.26 acl
release gateway v0.2.17 gateway
release marketplace-service v0.2.1 marketplace

export POSTGRES_PASSWORD
POSTGRES_PASSWORD=$(openssl rand -hex 24)
db=$(docker run -d --rm -e POSTGRES_PASSWORD -p 127.0.0.1::5432 postgres:17.12-alpine)
export GRANT_DB
GRANT_DB=$(docker port "$db" 5432/tcp)
for attempt in {1..30}; do
  if docker exec "$db" pg_isready -h 127.0.0.1 -U postgres >/dev/null; then break; fi
  sleep 1
done
export SSL_CERT_FILE="$GRANT_TMP/cert" NO_PROXY=127.0.0.1
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=127.0.0.1 \
  -addext subjectAltName=IP:127.0.0.1 -keyout "$GRANT_TMP/key" -out "$SSL_CERT_FILE" 2>/dev/null
run() {
  "$GRANT_TMP/$1/.venv/bin/python" -m scripts.service_integration.run "$2"
}
run plane seed
for role in issuer plane acl; do
  env=plane
  if [[ $role == acl ]]; then env=acl; fi
  "$GRANT_TMP/$env/.venv/bin/python" -m scripts.service_integration.run "$role" &
  pids+=("$!")
done
for port in 9443 9444 9445; do
  curl --silent --show-error --fail --retry 12 --retry-delay 1 --retry-connrefused \
    --cacert "$SSL_CERT_FILE" "https://127.0.0.1:$port/docs" >/dev/null
done
run plane matrix
run gateway gateway
run plane squad
run marketplace marketplace
if [[ $# == 1 ]]; then
  NODE_EXTRA_CA_CERTS="$SSL_CERT_FILE" node "$1"
fi

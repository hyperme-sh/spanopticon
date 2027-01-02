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

candidate() {
  local repo=$1 sha=$2 dest="$GRANT_TMP/$3"
  git init -q "$dest"
  git -C "$dest" fetch -q --depth=1 "https://github.com/hyperme-sh/$repo.git" "$sha"
  git -C "$dest" checkout -q --detach "$sha"
  local builder="$PWD/scripts/service_integration/wheels.py"
  (cd "$dest" && "$(uv python find 3.13)" "$builder" "$GRANT_TMP/components")
}
candidate plane 253f575ea600b89e6dd4ae0bfbd4dd1390deadb6 plane
candidate plane 91f8532d843d8c61b2b3d993d18832a6ec1fd1bc squad
candidate acl-service c80c90daed55760be153a1e0e8859c4c3d268faf acl
candidate gateway 9d4a25abeedde01d38c4e2d111641c8c336e5bcf gateway
candidate marketplace-service 03f879cf0b9a915bcf387e59b752c1f9b9506519 marketplace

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
run squad seed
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
for role in gateway squad marketplace; do run "$role" "$role"; done
if [[ $# == 1 ]]; then
  NODE_EXTRA_CA_CERTS="$SSL_CERT_FILE" node "$1"
fi

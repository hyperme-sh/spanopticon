#!/usr/bin/env bash
set -euo pipefail
dir=${1:?disposable network}
src=$PWD/profiles/enterprise/genesis
export SERVICE_CONFIG="$dir/config" SERVICE_PRIVATE="$dir/private" SERVICE_DELIVERY="$dir/delivery"
export RECONCILER_ADMIN_KEY="$dir/admin.key" SERVICE_FIXTURE="${2:?fixture bundle}"
umask 077
export FIXTURE_TLS="$dir/tls"
mkdir "$FIXTURE_TLS"
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-384 -nodes -days 1 \
  -subj /CN=fixture -addext subjectAltName=DNS:fixture \
  -keyout "$FIXTURE_TLS/fixture.key" -out "$FIXTURE_TLS/fixture.crt"
node "$SERVICE_FIXTURE" prepare "$dir"
compose=(docker compose -p "service-delivery-${GITHUB_RUN_ID:-local}" -f "$src/compose.services.yaml" -f "$src/compose.fixture.yaml")
trap '"${compose[@]}" down --remove-orphans' EXIT
"${compose[@]}" up -d fixture
fixture_request() {
  "${compose[@]}" exec -T -e NODE_EXTRA_CA_CERTS=/tls/fixture.crt fixture \
    node --input-type=module -e '
      const response = await fetch("https://fixture:8080/fixture/" + process.argv[1], {
        method: process.argv[2], headers: { authorization: "Bearer disposable" },
        signal: AbortSignal.timeout(10000),
      });
      if (response.status !== 204) throw new Error("Fixture client check failed");
    ' "$1" "$2"
}
SERVICE_ACTION=create "${compose[@]}" run --rm service-reconciler
fixture_request drift POST
"${compose[@]}" run --rm service-reconciler &
first=$!
"${compose[@]}" run --rm service-reconciler
wait "$first"
fixture_request check GET
echo "Verified exactly one client repair across concurrent redeploys"
node "$SERVICE_FIXTURE" check "$dir"

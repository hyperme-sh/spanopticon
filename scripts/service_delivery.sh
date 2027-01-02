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
"${compose[@]}" config | node "$src/scan-output.mjs"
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
expect_missing() {
  local setting=$1 output
  shift
  if output=$("$@" 2>&1); then
    echo "Expected failure for $setting" >&2
    exit 1
  fi
  [[ $output == *"Missing or invalid $setting"* ]]
}
renderer="$src/compose-consumers.mjs"
expect_missing SERVICE_CONFIG/services.json node "$renderer"
expect_missing KEYCLOAK_SERVICE node "$renderer" "$SERVICE_CONFIG/services.json" ""
printf '%s\n' '{"services":[{"name":"alpha"},{"name":""}]}' >"$dir/invalid.json"
expect_missing 'services[1].name' node "$renderer" "$dir/invalid.json" fixture
expect_missing SERVICE_KEY env -u SERVICE_KEY node "$SERVICE_FIXTURE" consume alpha
expect_missing KEYCLOAK_CLIENT_KEY_ID env SERVICE_KEY=placeholder KEYCLOAK_CLIENT_KEY_ID= node "$SERVICE_FIXTURE" consume alpha
node "$src/compose-consumers.mjs" "$SERVICE_CONFIG/services.json" fixture >"$dir/consumers.json"
consumers=("${compose[@]}" -f "$src/compose.consumers.fixture.yaml" -f "$dir/consumers.json")
# Stale env files alone must never let a consumer bypass a failed Job.
mv "$SERVICE_CONFIG/admin.json" "$dir/disabled.json"
if "${consumers[@]}" up -d alpha beta; then
  echo "Expected reconciliation to fail without admin configuration" >&2
  exit 1
fi
for service in alpha beta; do
  id=$("${consumers[@]}" ps -aq "$service")
  [[ -z $id || $(docker inspect -f '{{.State.Status}}' "$id") == created ]]
done
mv "$dir/disabled.json" "$SERVICE_CONFIG/admin.json"
"${consumers[@]}" rm -f service-reconciler
"${consumers[@]}" up -d alpha beta
for service in alpha beta; do
  id=$("${consumers[@]}" ps -aq "$service")
  [[ $(docker wait "$id") == 0 ]]
done
echo "Verified Compose startup ordering and per-client key delivery"

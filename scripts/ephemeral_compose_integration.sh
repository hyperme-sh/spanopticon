#!/usr/bin/env bash
# Disposable Compose integration smoke for enterprise presets on GitHub-hosted runners.
set -euo pipefail
repo_root=$(cd "$(dirname "$0")/.." && pwd -P)
cd "$repo_root"
enterprise="$repo_root/profiles/enterprise"
network="spanopticon-ephemeral-${RANDOM}"
postgres_name="spanopticon-postgres"
keycloak_name="spanopticon-keycloak"
realm_volume=
keycloak_id=
active_project=
active_compose_files=()
cleanup() {
  status=$?
  if [[ -n ${active_project:-} ]] && ((${#active_compose_files[@]})); then
    compose_cmd --project-name "$active_project" "${active_compose_files[@]}" down --volumes --remove-orphans \
      >/dev/null 2>&1 || status=1
  fi
  if [[ -n ${keycloak_id:-} ]]; then docker rm -f "$keycloak_id" >/dev/null 2>&1 || status=1; fi
  if [[ -n ${realm_volume:-} ]]; then docker volume rm "$realm_volume" >/dev/null 2>&1 || status=1; fi
  docker rm -f "$postgres_name" >/dev/null 2>&1 || status=1
  docker network rm "$network" >/dev/null 2>&1 || true
  exit "$status"
}
trap cleanup EXIT
require_cmd() {
  command -v "$1" >/dev/null || {
    echo "Missing required command: $1" >&2
    exit 1
  }
}
for command in docker python3 curl jq openssl; do
  require_cmd "$command"
done
docker network create "$network" >/dev/null
pg_password=$(openssl rand -hex 24)
docker run -d --name "$postgres_name" --network "$network" --network-alias "$postgres_name" \
  -e POSTGRES_PASSWORD="$pg_password" postgres:17 >/dev/null
for attempt in {1..45}; do
  if docker exec "$postgres_name" pg_isready -h 127.0.0.1 -U postgres >/dev/null 2>&1; then break; fi
  sleep 2
done
docker exec "$postgres_name" pg_isready -h 127.0.0.1 -U postgres >/dev/null
root=$(mktemp -d)
issuer_cfg="$root/keycloak-config"
python3 profiles/minimum/keycloak_check.py prepare "$issuer_cfg" --audience enterprise-api
realm_volume=$(docker volume create)
start_keycloak() {
  [[ -z ${keycloak_id:-} ]] || docker rm -f "$keycloak_id" >/dev/null
  keycloak_id=$(docker run -d --name "$keycloak_name" --network "$network" --network-alias keycloak \
    -p "127.0.0.1:$1:8080" \
    --mount "type=volume,src=$realm_volume,dst=/opt/keycloak/data" \
    --mount "type=bind,src=$issuer_cfg/realm.json,dst=/opt/keycloak/data/import/minimum.json,readonly" \
    quay.io/keycloak/keycloak:26.8.3@sha256:d4b6ba7b426d96b94d4b47d631d6eaa435c86a4857785491522aec92c51bc222 \
    start-dev --import-realm)
  issuer_endpoint=$(docker port "$keycloak_id" 8080/tcp)
  curl -fsS --retry 45 --retry-all-errors --retry-delay 2 \
    "http://${issuer_endpoint}/realms/minimum/.well-known/openid-configuration" \
    -o "$root/discovery.json" # NOSONAR - disposable loopback Keycloak for CI only
  jq -e --arg issuer "http://${issuer_endpoint}/realms/minimum" '.issuer == $issuer' "$root/discovery.json" >/dev/null
  export EPHEMERAL_ISSUER="http://keycloak:8080/realms/minimum"
  export EPHEMERAL_ISSUER_EXTERNAL="http://${issuer_endpoint}/realms/minimum"
}
start_keycloak 0
python3 profiles/minimum/keycloak_check.py trust "$issuer_cfg" --issuer "$EPHEMERAL_ISSUER_EXTERNAL"
database_url="postgresql://postgres:${pg_password}@${postgres_name}:5432/postgres"
config_dir="$root/enterprise-config"
python3 scripts/ephemeral_enterprise_test_config.py \
  --config-dir "$config_dir" \
  --issuer "$EPHEMERAL_ISSUER" \
  --discovery-issuer "$EPHEMERAL_ISSUER_EXTERNAL" \
  --database-url "$database_url"
export SPANOPTICON_CONFIG_DIR="$config_dir"
export EPHEMERAL_DOCKER_NETWORK="$network"
network_file=(-f "$enterprise/ci/ephemeral.network.yaml")
gateway_smoke=(-f "$enterprise/ci/gateway.smoke.yaml")
hyperme_image="hyperme-health:ci"
docker build -t "$hyperme_image" "$enterprise/ci/fixtures/hyperme-health"
compose_cmd() {
  docker compose --env-file /dev/null "${network_file[@]}" "$@"
}
compose_exec() {
  compose_cmd --project-name "$active_project" "${active_compose_files[@]}" exec -T "$@"
}
assert_healthy_project() {
  local unhealthy
  unhealthy=$(docker ps --filter "label=com.docker.compose.project=$active_project" --format '{{.Status}}' |
    grep -E 'unhealthy|Restarting' || true)
  [[ -z $unhealthy ]]
}
http_probe() {
  local service=$1
  local path=$2
  case $service in
    gateway|edge|auth|user|acl|storage|plane|payment|verification)
      compose_exec "$service" /app/.venv/bin/python -c \
        "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000${path}', timeout=15)"
      ;;
    hyperme-web|portal|s3rch-web)
      compose_exec "$service" node -e \
        "fetch('http://127.0.0.1:8080${path}').then((response)=>process.exit(response.ok?0:1)).catch(()=>process.exit(1))"
      ;;
    *)
      echo "No probe target for service $service" >&2
      return 1
      ;;
  esac
}
down_active() {
  if [[ -n ${active_project:-} ]] && ((${#active_compose_files[@]})); then
    compose_cmd --project-name "$active_project" "${active_compose_files[@]}" down --volumes --remove-orphans
  fi
  active_project=
  active_compose_files=()
}
run_preset() {
  local preset=$1
  shift
  down_active
  active_project="enterprise-${preset}-${RANDOM}"
  local args=(-f "$enterprise/compose.${preset}.yaml")
  while (($#)); do args+=("$1"); shift; done
  active_compose_files=("${args[@]}")
  compose_cmd --project-name "$active_project" "${active_compose_files[@]}" config --quiet
  compose_cmd --project-name "$active_project" "${active_compose_files[@]}" up -d --wait --wait-timeout 600
  assert_healthy_project
}
run_spanopticon_gateway_smoke() {
  compose_cmd --project-name "validate-spanopticon-gateway" \
    -f "$enterprise/compose.spanopticon.yaml" --profile gateway config --quiet
  down_active
  active_project="enterprise-spanopticon-gateway-${RANDOM}"
  active_compose_files=(-f "$repo_root/fleet/gateway/compose.yaml")
  compose_cmd --project-name "$active_project" "${active_compose_files[@]}" config --quiet
  compose_cmd --project-name "$active_project" "${active_compose_files[@]}" up -d --wait --wait-timeout 300
  assert_healthy_project
  compose_exec gateway /app/.venv/bin/python -c \
    "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health/', timeout=15)"
}
run_opensource_smoke() {
  down_active
  active_project="enterprise-opensource-${RANDOM}"
  active_compose_files=(-f "$enterprise/compose.opensource.yaml" "${gateway_smoke[@]}")
  compose_cmd --project-name "$active_project" "${active_compose_files[@]}" config --quiet
  compose_cmd --project-name "$active_project" "${active_compose_files[@]}" \
    up -d --wait --wait-timeout 600 portal gateway
  assert_healthy_project
  http_probe portal /signed-out
  http_probe gateway /api/v1/health/
}
echo "Rendering all enterprise compose presets"
for preset in spanopticon hyperme s3rch opensource; do
  compose_cmd --project-name "render-${preset}" -f "$enterprise/compose.${preset}.yaml" config --quiet
done
run_preset s3rch
compose_cmd --project-name "$active_project" "${active_compose_files[@]}" ps --status running | grep -q 's3rch-web'
down_active
HYPERME_WEB_IMAGE="$hyperme_image" run_preset hyperme -f "$enterprise/ci/hyperme.local.yaml"
http_probe hyperme-web /api/health
down_active
run_spanopticon_gateway_smoke
down_active
run_opensource_smoke
down_active
echo "Ephemeral enterprise compose integration passed"
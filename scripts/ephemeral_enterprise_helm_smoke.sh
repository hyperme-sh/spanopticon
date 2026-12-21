#!/usr/bin/env bash
# Disposable kind smoke for the enterprise Helm chart (issue #192).
set -euo pipefail
repo_root=$(cd "$(dirname "$0")/.." && pwd -P)
cd "$repo_root"
enterprise="$repo_root/profiles/enterprise"
chart="$enterprise/helm"
cluster="enterprise-helm-${RANDOM}"
export KUBECONFIG
root=$(mktemp -d)
KUBECONFIG="$root/kubeconfig"
issuer_id=
forward=
realm_volume=
cleanup() {
  status=$?
  if [[ -n ${forward:-} ]]; then kill "$forward" 2>/dev/null || true; fi
  if [[ -n ${issuer_id:-} ]]; then docker rm -f "$issuer_id" >/dev/null 2>&1 || status=1; fi
  if [[ -n ${realm_volume:-} ]]; then docker volume rm "$realm_volume" >/dev/null 2>&1 || status=1; fi
  if command -v kind >/dev/null 2>&1; then kind delete cluster --name "$cluster" >/dev/null 2>&1 || status=1; fi
  rm -rf -- "$root"
  exit "$status"
}
trap cleanup EXIT
issuer_cfg="$root/keycloak-config"
python3 profiles/minimum/keycloak_check.py prepare "$issuer_cfg" --audience enterprise-api
realm_volume=$(docker volume create)
issuer_port=$(( 18000 + RANDOM % 1000 ))
start_issuer() {
  issuer_id=$(docker run -d -p "0.0.0.0:${issuer_port}:8080" \
    --mount "type=volume,src=$realm_volume,dst=/opt/keycloak/data" \
    --mount "type=bind,src=$issuer_cfg/realm.json,dst=/opt/keycloak/data/import/minimum.json,readonly" \
    quay.io/keycloak/keycloak:26.8.3@sha256:d4b6ba7b426d96b94d4b47d631d6eaa435c86a4857785491522aec92c51bc222 start-dev --import-realm)
  host_gateway=${DOCKER_HOST_GATEWAY:-172.17.0.1}
  issuer="http://${host_gateway}:${issuer_port}/realms/minimum"
  discovery_url="http://127.0.0.1:${issuer_port}/realms/minimum/.well-known/openid-configuration"
  external_issuer="http://127.0.0.1:${issuer_port}/realms/minimum"
  for attempt in {1..45}; do
    if python3 scripts/ephemeral_ci_http.py fetch-discovery \
      --url "$discovery_url" \
      --expected-issuer "$external_issuer" \
      --output "$root/discovery.json" 2>/dev/null; then
      break
    fi
    sleep 2
  done
  python3 scripts/ephemeral_ci_http.py fetch-discovery \
    --url "$discovery_url" \
    --expected-issuer "$external_issuer" \
    --output "$root/discovery.json"
  export EPHEMERAL_ISSUER="$issuer"
}
start_issuer
python3 profiles/minimum/keycloak_check.py trust "$issuer_cfg" --issuer "http://127.0.0.1:${issuer_port}/realms/minimum"
db_password=$(openssl rand -hex 24)
database_url="postgresql://postgres:${db_password}@enterprise-postgres:5432/postgres"
config_dir="$root/enterprise-config"
python3 scripts/ephemeral_enterprise_test_config.py \
  --config-dir "$config_dir" \
  --issuer "$EPHEMERAL_ISSUER" \
  --database-url "$database_url"
kind create cluster --name "$cluster" --image kindest/node:v1.37.0 --wait 120s
kubectl create namespace enterprise
kubectl create secret generic enterprise-postgres --from-literal=password="$db_password" -n enterprise
for service in gateway plane edge portal; do
  kubectl create configmap "${service}-config" --from-env-file="$config_dir/${service}.env" -n enterprise
  kubectl create secret generic "${service}-secrets" --from-env-file="$config_dir/${service}.env" -n enterprise
done
kubectl apply -n enterprise -f - <<POSTGRES
apiVersion: v1
kind: Service
metadata:
  name: enterprise-postgres
spec:
  selector:
    app: enterprise-postgres
  ports:
    - port: 5432
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: enterprise-postgres
spec:
  selector:
    matchLabels:
      app: enterprise-postgres
  template:
    metadata:
      labels:
        app: enterprise-postgres
    spec:
      automountServiceAccountToken: false
      containers:
        - name: postgres
          image: postgres:17
          env:
            - name: POSTGRES_PASSWORD
              valueFrom:
                secretKeyRef:
                  name: enterprise-postgres
                  key: password
          readinessProbe:
            exec:
              command: [pg_isready, -h, 127.0.0.1, -U, postgres]
POSTGRES
kubectl rollout status deployment/enterprise-postgres -n enterprise --timeout=3m
helm_args=(
  helm template enterprise "$chart" -n enterprise
  -f "$chart/values.yaml"
  -f "$enterprise/helm/values.spanopticon.yaml"
  --set services.gateway.enabled=true
  --set services.plane.enabled=true
  --set services.edge.enabled=true
  --set services.portal.enabled=true
)
rendered=$("${helm_args[@]}")
hash=$(printf '%s' "$rendered" | python3 -c '
import hashlib, sys
sys.path.insert(0, sys.argv[1])
from deployment.runtime import canonical, kube_documents
items = kube_documents(sys.stdin.buffer.read())
print(hashlib.sha256(canonical(items)).hexdigest())
' "$repo_root")
gate="$root/post-renderer"
printf '%s\n' "#!/bin/sh" "exec python3 \"$repo_root/scripts/helm_bundle_gate.py\" \"$hash\" ephemeral-ci \"\" False" >"$gate"
chmod +x "$gate"
helm upgrade --install enterprise "$chart" -n enterprise \
  -f "$chart/values.yaml" \
  -f "$enterprise/helm/values.spanopticon.yaml" \
  --set services.gateway.enabled=true \
  --set services.plane.enabled=true \
  --set services.edge.enabled=true \
  --set services.portal.enabled=true \
  --post-renderer "$gate" --create-namespace --wait --timeout 15m
kubectl get pods -n enterprise -o json | jq -e '[.items[] | select(.status.phase != "Running")] | length == 0' >/dev/null
kubectl -n enterprise port-forward service/enterprise-gateway :8000 >"$root/forward.log" 2>&1 &
forward=$!
for attempt in {1..45}; do
  grep -q 'Forwarding from 127.0.0.1:' "$root/forward.log" && break
  sleep 1
done
endpoint_port=$(sed -nE 's/^Forwarding from 127\.0\.0\.1:([0-9]+).*/\1/p' "$root/forward.log" | head -1)
[[ -n $endpoint_port ]]
python3 scripts/ephemeral_ci_http.py probe \
  --url "http://127.0.0.1:${endpoint_port}/api/v1/health/"
echo "Enterprise Helm preset smoke passed"
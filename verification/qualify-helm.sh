#!/usr/bin/env bash
set -euo pipefail
umask 077
repo_root=$(pwd -P)
root=$(mktemp -d)
cluster="verification-$(openssl rand -hex 5)"
export KUBECONFIG="$root/kubeconfig"
issuer_id=
forward=
cleanup() {
  status=$?
  if [[ -n $forward ]]; then kill "$forward" || true; fi
  if [[ -n $issuer_id ]]; then docker rm -f "$issuer_id" >/dev/null || status=1; fi
  if [[ -n ${realm_volume:-} ]]; then docker volume rm "$realm_volume" >/dev/null || status=1; fi
  kind delete cluster --name "$cluster" || status=1
  rm -rf -- "$root"
  exit "$status"
}
trap cleanup EXIT
cfg="$root/config"
run_verification() (
  cd "$cfg"
  PYTHONPATH="$repo_root" python3 -P -m "$@"
)
python3 profiles/minimum/keycloak_check.py prepare "$cfg" --audience verification-api
if [[ ${1:-local} == local ]]; then
  run_verification verification.human_helm_check prepare
fi
realm_volume=$(docker volume create)
admin_env=()
if [[ ${1:-local} == local ]]; then
  KC_BOOTSTRAP_ADMIN_PASSWORD=$(openssl rand -hex 32)
  export KC_BOOTSTRAP_ADMIN_PASSWORD
  admin_env=(-e KC_BOOTSTRAP_ADMIN_USERNAME=rollover-admin -e KC_BOOTSTRAP_ADMIN_PASSWORD)
fi
start_issuer() {
  issuer_id=$(docker run -d "${admin_env[@]}" -p "$1:8080" --mount "type=volume,src=$realm_volume,dst=/opt/keycloak/data" \
    --mount "type=bind,src=$cfg/realm.json,dst=/opt/keycloak/data/import/check.json,readonly" \
    quay.io/keycloak/keycloak:26.5 start-dev --import-realm)
  issuer_endpoint=$(docker port "$issuer_id" 8080/tcp)
  issuer="http://$issuer_endpoint/realms/minimum"
  curl -fsS --retry 45 --retry-all-errors --retry-delay 2 "$issuer/.well-known/openid-configuration" -o "$root/discovery.json"
  jq -e --arg issuer "$issuer" '.issuer==$issuer' "$root/discovery.json" >/dev/null
}
start_issuer "127.0.0.1:"
python3 profiles/minimum/keycloak_check.py trust "$cfg" --issuer "$issuer"
openssl rand 32 > "$cfg/secret"
image="local-contact:$(git rev-parse HEAD)"
docker build -f verification/Dockerfile -t "$image" .
kind create cluster --name "$cluster" --image kindest/node:v1.37.0 --wait 120s
node="$cluster-control-plane"
kind load docker-image --name "$cluster" "$image"
mode=${1:-local}
adapter_options=()
if [[ $mode == operator ]]; then
  adapter="test-delivery:$(git rev-parse HEAD)"
  docker build -t "$adapter" verification/fixtures/operator
  kind load docker-image --name "$cluster" "$adapter"
  adapter_options=(--set delivery.mode=operator --set-string delivery.adapterImage="$adapter"
    --set-json 'delivery.startupCommand=["python","/adapter-test.py","ready"]'
    --set delivery.hourlyLimits.subject=3,delivery.hourlyLimits.recipient=1,delivery.hourlyLimits.operator=4)
elif [[ $mode != local ]]; then
  exit 2
fi
kubectl create secret generic verification-config --from-file="$cfg/issuer.pub" --from-file="$cfg/secret"
helm install contact verification/chart --set-string image="$image" --set imagePullPolicy=IfNotPresent --set existingSecret=verification-config \
  --set-string issuer="$issuer" --set audience=verification-api "${adapter_options[@]}" --wait --timeout 3m
start_forward() {
  kubectl port-forward service/contact :8000 > "$root/forward.log" 2>&1 &
  forward=$!
  for attempt in {1..30}; do
    grep -q 'Forwarding from 127.0.0.1:' "$root/forward.log" && break
    sleep 1
  done
  endpoint_port=$(sed -nE 's/^Forwarding from 127\.0\.0\.1:([0-9]+).*/\1/p' "$root/forward.log" | head -1)
  [[ -n $endpoint_port ]]
  endpoint="127.0.0.1:$endpoint_port"
  api_url="http://127.0.0.1:$endpoint_port"
}
start_forward
if [[ $mode == operator ]]; then
  python3 -m verification.operator_helm_check "$cfg" "$issuer" "http://$endpoint" "$node"
else
  run_verification verification.keycloak_helm_check "$issuer" "$api_url"
  kill "$forward"
  wait "$forward" || true
  forward=
  bash verification/rehearse-helm-restore.sh "$image" "$root/contact.tar"
  start_forward
  run_verification verification.keycloak_helm_check "$issuer" "$api_url" --restored
  kill "$forward"
  wait "$forward" || true
  forward=
  run_verification verification.helm_recovery "$issuer"
  start_forward
  run_verification verification.helm_recovery "$issuer" "$api_url"
  run_verification verification.human_helm_check check "$issuer" "$api_url"
  docker stop "$issuer_id" >/dev/null
  docker rm "$issuer_id" >/dev/null
  issuer_id=
  start_issuer "$issuer_endpoint"
  run_verification verification.human_helm_check retry "$issuer" "$api_url"
  run_verification verification.rollover_check rotate "$issuer" "$api_url"
  python3 profiles/minimum/keycloak_check.py trust "$cfg" --issuer "$issuer"
  # Patch only the issuer key. The erasure authority in this Secret has its own lifecycle.
  jq -n --rawfile key "$cfg/issuer.pub" '{stringData:{"issuer.pub":$key}}' |
    kubectl patch secret verification-config --type=merge --patch-file=/dev/stdin
  kill "$forward"
  wait "$forward" || true
  forward=
  kubectl rollout restart deployment/contact
  kubectl rollout status deployment/contact --timeout=120s
  start_forward
  run_verification verification.rollover_check verify "$issuer" "$api_url"
fi

#!/usr/bin/env bash
# Disposable integration only. No external wallet, service account or hosted environment.
set -euo pipefail
umask 077
mode=${1:?compose or helm}
cluster=${2:-}
root=$(mktemp -d)
trap 'rm -rf -- "$root"' EXIT
src=$PWD/profiles/enterprise/genesis
image="genesis-check:${GITHUB_RUN_ID:-ephemeral}"
export GENESIS_IMAGE=$image
export GENESIS_UID=$(id -u) GENESIS_GID=$(id -g)
bash "$src/build.sh" "$PWD/candidates/genesis/typescript/ids" "$root/app"
base=$(awk '$1 == "FROM" {print $2; exit}' "$root/app/Dockerfile")
docker pull -q "$base"
inherited=$(docker image inspect --format '{{json .RootFS.Layers}}' "$base")
docker build -q -t "$image" "$root/app"
scan_output() {
  node "$src/scan-output.mjs"
}
echo "Checking image metadata"
docker image inspect "$image" | scan_output
docker history --no-trunc --format '{{.CreatedBy}}' "$image" | scan_output
docker save -o "$root/image.tar" "$image"
python3 "$src/image-layers.py" "$inherited" <"$root/image.tar" | scan_output
if [[ $mode == helm ]]; then
  kind load docker-image "$image" --name "${cluster:?}"
fi
for source in generated frozen operator wallet; do
  echo "Genesis: $mode / $source"
  dir="$root/$source"
  mkdir "$dir"
  export GENESIS_NETWORK="example.$source" GENESIS_BACKUP="$dir/offline" GENESIS_RECOVERY_BACKUP="$dir/recovery"
  export GENESIS_WALLET_SIGNER="$dir/sign" GENESIS_FIXTURE="$root/app/fixture.mjs"
  # Keep stdout and stderr private until scanned, including failed runs.
  output="$root/$source.log"
  (
  node "$root/app/fixture.mjs" "$dir" "$source"
  export GENESIS_STATE="$dir/state" GENESIS_PINS="$dir/pins.json"
  node "$root/app/bootstrap.mjs" create "$dir/settings.json" "$GENESIS_STATE" "$GENESIS_PINS"
  node "$root/app/fixture.mjs" "$dir" check
  if [[ $mode == compose ]]; then
    docker compose -f "$src/compose.yaml" config | scan_output
    docker compose -f "$src/compose.yaml" -p "enterprise-genesis-$source" run --rm reconciler
    if [[ $source == generated ]]; then bash scripts/service_delivery.sh "$dir" "$root/app/compose-fixture.mjs"; fi
  else
    ns="genesis-$source"
    if [[ $source == generated ]]; then bash scripts/helm_service_job.sh "$dir" "$root/app" "$cluster"; fi
    kubectl create namespace "$ns"
    kubectl -n "$ns" create secret generic service-delegate --from-file="$GENESIS_STATE/reconciler/delegate.pem"
    kubectl -n "$ns" create configmap network-genesis --from-file="$GENESIS_STATE/public" --from-file="$GENESIS_PINS"
    for pass in install upgrade; do
      bash scripts/helm_service_delivery.sh "$root/app" "$ns" "$pass"
      helm upgrade --install trust "$src/chart" -n "$ns" --set-string image="$image" --wait --timeout 2m
    done
    helm get all trust -n "$ns" | scan_output
    helm uninstall trust -n "$ns"
    bash scripts/helm_service_delivery.sh "$root/app" "$ns" retained
    kubectl -n "$ns" get secret service-delegate -o name
    kubectl delete namespace "$ns" --wait=false
  fi
  ) >"$output" 2>&1 &
  result=0
  wait "$!" || result=$?
  scan_output <"$output"
  cat "$output"
  if (( result )); then exit "$result"; fi
done

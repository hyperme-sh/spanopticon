#!/usr/bin/env bash
# Exercise the workload chart against the already reconciled fixture registry.
set -euo pipefail
ca=${1:?fixture public CA}
cluster=${2:?Kind cluster}
ns=${3:?job namespace}
context=$(mktemp -d)
trap 'rm -rf -- "$context"' EXIT
cp "$ca" "$context/ca.crt"
cp profiles/enterprise/genesis/replica-fixture.mjs "$context/"
image="service-replica:${GITHUB_RUN_ID:-ephemeral}"
docker build -q -t "$image" -f - "$context" <<'DOCKER'
FROM node:24-bookworm-slim
COPY --chmod=0444 ca.crt replica-fixture.mjs /app/
ENV NODE_EXTRA_CA_CERTS=/app/ca.crt
USER 1000:1000
ENTRYPOINT ["node", "/app/replica-fixture.mjs"]
DOCKER
bash scripts/scan_service_image.sh "$image" "${4:?base layer hashes}"
kind load docker-image "$image" --name "$cluster"
for replicas in 1 3; do
  helm upgrade --install consumers profiles/enterprise/helm -n "$ns" --wait --timeout 2m \
    --set "services.alpha.enabled=true,services.alpha.image=$image,services.alpha.imagePullPolicy=Never" \
    --set "services.alpha.port=8080,services.alpha.healthPath=/ready,services.alpha.replicas=$replicas" \
    --set services.alpha.serviceKeySetting=SERVICE_KEY
  helm get all consumers -n "$ns" | node profiles/enterprise/genesis/scan-output.mjs
  kubectl -n "$ns" rollout status deployment/consumers-alpha --timeout=90s
  [[ $(kubectl -n "$ns" get deployment consumers-alpha -o jsonpath='{.status.readyReplicas}') == "$replicas" ]]
done
helm uninstall consumers -n "$ns"

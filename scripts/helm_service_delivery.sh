#!/usr/bin/env bash
# Disposable Kind cluster only. Rendered workload references contain no key values.
set -euo pipefail
app=${1:?bundle}
ns=${2:?namespace}
pass=${3:?phase}
if [[ $pass == install ]]; then
  kubectl -n "$ns" run lease-owner --image="$GENESIS_IMAGE" --restart=Never --command -- sleep 600
fi
owner_uid=$(kubectl -n "$ns" get pod lease-owner -o jsonpath='{.metadata.uid}')
node "$app/helm-delivery-fixture.mjs" "$GENESIS_STATE" "$GENESIS_PINS" "$ns" "$(command -v kubectl)" "$pass" lease-owner "$owner_uid"
[[ $pass == install ]] || exit 0
helm template consumers profiles/enterprise/helm -n "$ns" \
  --set 'services.alpha.enabled=true,services.alpha.image=example.invalid/alpha,services.alpha.port=8080,services.alpha.serviceKeySetting=API_PRIVATE_KEY' \
  --set 'services.beta.enabled=true,services.beta.image=example.invalid/beta,services.beta.port=8080,services.beta.serviceKeySetting=API_PRIVATE_KEY' \
  | kubectl -n "$ns" create --dry-run=client -f - -o json \
  | jq -es '[.[] | select(.kind == "Deployment") | .spec.template.spec.containers[]] |
    length == 2 and all(.[]; .name as $service |
      .env == (["API_PRIVATE_KEY","KEYCLOAK_CLIENT_KEY_ID","KEYCLOAK_ISSUER","KEYCLOAK_JWKS_URL"] |
        map({name:., valueFrom:{secretKeyRef:{
        name:("service-key-" + $service), key:., optional:false}}})) and
      (.envFrom // []) == [])' >/dev/null

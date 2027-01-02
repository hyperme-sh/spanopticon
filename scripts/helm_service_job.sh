#!/usr/bin/env bash
# Run only in the disposable genesis matrix with generated trust and a TLS fixture.
set -euo pipefail
umask 077
dir=${1:?disposable network}
app=${2:?bundles}
cluster=${3:?Kind cluster}
src=profiles/enterprise/genesis
image="service-job:${GITHUB_RUN_ID:-ephemeral}"
install -m 0555 "$(command -v kubectl)" "$app/kubectl"
docker build -q -f "$src/Dockerfile.helm" -t "$image" "$app"
expect_missing() {
  local field=$1 message
  shift
  if message=$(docker run --rm --network none "$@" "$image" reuse alpha 2>&1); then
    echo "Expected missing $field" >&2
    exit 1
  fi
  [[ $message == "Missing or invalid $field" ]]
}
expect_missing POD_NAMESPACE
expect_missing POD_NAME -e POD_NAMESPACE=fixture
expect_missing POD_UID -e POD_NAMESPACE=fixture -e POD_NAME=owner
expect_missing /config/admin.json -e POD_NAMESPACE=fixture -e POD_NAME=owner -e POD_UID=uid
bash scripts/scan_service_image.sh "$image" "${4:?base layer hashes}"
kind load docker-image "$image" --name "$cluster"
ns=genesis-job
kubectl create namespace "$ns"
k=(kubectl -n "$ns")
node "$app/compose-fixture.mjs" prepare "$dir"
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-384 -nodes -days 1 \
  -subj /CN=fixture -addext subjectAltName=DNS:fixture \
  -keyout "$dir/fixture.key" -out "$dir/config/ca.crt"
"${k[@]}" create secret generic service-delegate --from-file="$GENESIS_STATE/reconciler/delegate.pem"
"${k[@]}" create secret generic reconciler-admin --from-file="$dir/admin.key"
"${k[@]}" create secret generic fixture-tls --from-file="$dir/fixture.key" --from-file=fixture.crt="$dir/config/ca.crt"
"${k[@]}" create configmap network-genesis --from-file="$GENESIS_STATE/public" --from-file="$GENESIS_PINS"
"${k[@]}" create configmap service-config --from-file="$dir/config"
"${k[@]}" create configmap fixture-code --from-file="$app/compose-fixture.mjs"
"${k[@]}" create -f - <<YAML
apiVersion: v1
kind: PersistentVolumeClaim
metadata: {name: inventory}
spec:
  accessModes: [ReadWriteOnce]
  resources: {requests: {storage: 32Mi}}
---
apiVersion: v1
kind: Pod
metadata:
  name: fixture
  labels: {app: fixture}
spec:
  automountServiceAccountToken: false
  containers:
    - name: fixture
      image: $GENESIS_IMAGE
      command: [node, /code/compose-fixture.mjs, serve]
      readinessProbe: {tcpSocket: {port: 8080}, periodSeconds: 1}
      volumeMounts:
        - {name: code, mountPath: /code}
        - {name: config, mountPath: /config}
        - {name: tls, mountPath: /tls}
  volumes:
    - {name: code, configMap: {name: fixture-code}}
    - {name: config, configMap: {name: service-config}}
    - {name: tls, secret: {secretName: fixture-tls}}
YAML
"${k[@]}" expose pod fixture --port=8080
"${k[@]}" wait --for=condition=Ready pod/fixture --timeout=90s
snapshot() {
  "${k[@]}" get secret service-key-alpha service-key-beta \
    -o jsonpath='{range .items[*]}{.metadata.uid}:{.metadata.resourceVersion}{"\n"}{end}'
}
for action in create reuse; do
  helm upgrade --install keys "$src/service-chart" -n "$ns" --wait --timeout 3m \
    --set-string image="$image",action="$action" --set 'services={alpha,beta},stateClaim=inventory,usePrivateCA=true'
  helm get all keys -n "$ns" | node "$src/scan-output.mjs"
  current=$(snapshot)
  [[ -n $current && $current == "${original:-$current}" ]]
  original=$current
done
bash scripts/helm_service_replicas.sh "$dir/config/ca.crt" "$cluster" "$ns" "$4"
[[ $(snapshot) == "$original" ]]
helm uninstall keys -n "$ns"
[[ $(snapshot) == "$original" ]]
kubectl delete namespace "$ns" --wait=false

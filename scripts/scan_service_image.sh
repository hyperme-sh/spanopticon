#!/usr/bin/env bash
# Inspect each disposable image before it enters the cluster.
set -euo pipefail
umask 077
image=${1:?image}
inherited=${2:?base layer hashes}
src=profiles/enterprise/genesis
root=$(mktemp -d)
trap 'rm -rf -- "$root"' EXIT
scan_output() {
  node "$src/scan-output.mjs"
}
echo "Checking image metadata and application layers for $image"
docker image inspect "$image" | scan_output
docker history --no-trunc --format '{{.CreatedBy}}' "$image" | scan_output
docker save -o "$root/image.tar" "$image"
python3 "$src/image-layers.py" "$inherited" <"$root/image.tar" | scan_output

#!/usr/bin/env bash
# Stage only executable code. Never use the operator state directory as a build context.
set -euo pipefail
ids=$(realpath "${1:?path to the SociACL typescript/ids release tree}")
out=${2:?new output directory}
src=$(cd "$(dirname "$0")" && pwd)
mkdir "$out"
npm ci --prefix "$ids" --ignore-scripts --no-audit --no-fund
NODE_PATH="$ids/node_modules" "$ids/node_modules/.bin/esbuild" "$src"/{bootstrap,verify,fixture,service-state,register,admin,compose-run,compose-fixture}.mjs \
  "$src"/{helm-run,helm-secrets,helm-delivery-fixture,network-lease}.mjs --alias:sociacl-ids="$ids/src/hm044-network.js" --bundle --platform=node --target=node24 \
  --format=esm --out-extension:.js=.mjs --outdir="$out"
cp "$src/Dockerfile" "$out/"

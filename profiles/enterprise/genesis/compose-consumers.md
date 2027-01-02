# Start Compose services with certified keys

Use the same private project for Keycloak, the reconciler and consumers.
Set the paths described in the [genesis guide](README.md). Use absolute
paths and keep the delivery directory outside the project. Set
`KEYCLOAK_SERVICE` to the Compose service name of the private issuer.

Run reconciliation before loading the overlay every time. Compose resolves
env files before starting containers. Set `SERVICE_ACTION=create` only
on first install. Leave it unset for existing inventories.

```bash
set -euo pipefail
project=(docker compose -f "$BASE_COMPOSE" -f "$GENESIS_DIR/compose.services.yaml")
"${project[@]}" up -d "$KEYCLOAK_SERVICE"
"${project[@]}" run --rm service-reconciler
node "$GENESIS_DIR/compose-consumers.mjs" "$SERVICE_CONFIG/services.json" "$KEYCLOAK_SERVICE" >"$SERVICE_PRIVATE/consumers.json"
"${project[@]}" -f "$SERVICE_PRIVATE/consumers.json" up -d
```

The generated overlay contains paths and dependencies only. Service names must
match the declarations. Leave key settings out of explicit service environment
entries because they override env files. The dependency runs reuse against the
persisted inventory and waits for discovery before registering clients. A
failed run blocks consumer startup. Do not publish resolved Compose configuration
because it includes the contents of env files.

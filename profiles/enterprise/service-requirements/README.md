# Enterprise Compose service requirements

Operators use this directory to see what each enterprise Compose service
needs before it can start. Files here complement the compose presets under
`profiles/enterprise/`; they do not replace each service’s own configuration
guide.

## Manifest

`manifest.yaml` is schema version **1**. It lists every service declared in:

- `compose.spanopticon.yaml`
- `compose.opensource.yaml`
- `compose.hyperme.yaml`
- `compose.s3rch.yaml` (no services; static s3r.ch pairs with `compose.spanopticon.yaml`)
- `compose.s3rch-peer.yaml` (tenant Gun peer and public snapshot)
- `compose.api-keys.yaml` ([TEST API Keys proxy](api-keys.yaml))
- `compose.aiuditor.yaml` ([machine identity authority](aiuditor.yaml))
- `compose.pricing.yaml` and `compose.coturn.yaml` (optional site services)

Each service entry points at a detail file (`<service>.yaml`) in this directory.
Detail files document individual settings with:

| Field | Meaning |
| --- | --- |
| `name` | Environment variable, secret path, or env file path |
| `delivery` | `environment` (plain env var), `secret_file` (path mounted or referenced as `*_FILE`), `compose_host` (host interpolation), or `env_file` (whole Compose `env_file`) |
| `required` | `true`, `false`, or `one_of:<group>` when any member of the group satisfies startup |
| `required_when` | When all listed settings match, this field is mandatory. Apply defaults first. Each matching requirement must be supplied. |
| `purpose` | Why the process needs the value |
| `notes` | Compose/Helm-specific guidance |

`source_repo` and `source_entrypoint` / `source_docs` cite where requirements
were derived when the service repository is public or documented in Spanopticon.

## SPANOPTICON_CONFIG_DIR and Compose env files

Enterprise Compose presets load operator settings from a directory you choose:

```sh
export SPANOPTICON_CONFIG_DIR=/secure/spanopticon
```

For each enabled service that declares an `env_file`, create `<service>.env` in that directory (for example
`portal.env`, `auth.env`, `plane.env`). Compose references them as:

```yaml
env_file:
  - ${SPANOPTICON_CONFIG_DIR:-./config}/portal.env
```

Use `chmod 700` on the directory and `chmod 600` on its files.
Do not commit secrets to Git. The generic Spanopticon template enables services
with `--profile <name>`; site presets may merge an additional compose file.

Interpolation variables such as `HYPERME_WEB_IMAGE`, `PLANE_ACCOUNTING_BACKEND`,
and image overrides live in the shell environment or a compose `--env-file` that
is separate from per-service `*.env` files.

## Plane connection

Plane owns the only Hypermesh PostgreSQL database. Supply `DATABASE_URL` only
in `plane.env`. Auth, ACL and Storage can use Compose service discovery.
Set both variables below in each enabled client's environment file
(`auth.env`, `acl.env` and `storage.env`).

```dotenv
HYPERMESH_PLANE_URL=http://plane:8000
PLANE_SERVICE_URL=http://plane:8000
```

In `user.env`, set both variables to the same trusted HTTPS origin, even
on a shared Compose network. Use the host and optional port only. The
listener must forward `POST /api/v1/hypermesh/internal/user/host-tenant`
to Plane for host tenant status. Plain HTTP makes this lookup return 503.

```dotenv
HYPERMESH_PLANE_URL=https://plane.example.org
PLANE_SERVICE_URL=https://plane.example.org
```

For this lookup, supply the same dedicated `PLANE_USER_HOST_TENANT_TOKEN`
in `user.env` and `plane.env`. Keep it separate from the caller credential
that User reads from `HOST_IDENTITY_OWNER_TOKEN_FILE`. With scoped authority
enabled, Plane reports a tenant active only when the tenant is active and
its assigned network is enabled.

In `payment.env`, set both URLs to the same trusted HTTPS origin serving
`/api/v1/hypermesh/internal/payments/`. Use the origin alone without a path
prefix, query, credentials or fragment. Plain HTTP causes payer lookup to
fail with 503. Replace this example host with the deployment's TLS listener.

```dotenv
HYPERMESH_PLANE_URL=https://plane.example.org
PLANE_SERVICE_URL=https://plane.example.org
```

Share `PLANE_PAYMENT_PAYER_TOKEN` between Payment and Plane. Share
`PLANE_PAYMENT_BUDGET_TOKEN` between Plane and Payment only when Payment runs the
Plane-backed budget service (`PLANE_STARTUP_MODE=staged` or the
`payment_service.plane_budgets` image command). Plane always requires the budget
token. The default database-backed Payment service and Fyber Labs production do
not receive the budget token on Payment. Each token must differ from every other
Plane operation token. Fyber Labs declares these settings in Infra `config/`
and applies them through `scripts/sync-environment.py`.

For [staged TEST billing history](../../../docs/features/payment-history.md),
Infra generates `PLANE_PAYMENT_HISTORY_TOKEN` on the TEST VM and supplies the
same distinct credential only to Plane and Payment. No production slot changes.

If Plane runs elsewhere, set
both values to its reachable API origin. For Helm, use the corresponding
service settings and keep the database credential in `plane-secrets`.

## Compose secrets (file delivery)

When a detail file marks `delivery: secret_file`, prefer Docker Compose
[secrets](https://docs.docker.com/compose/how-tos/use-secrets/) or bind mounts
that map a private file into the container. Payment and other Hypermesh services
follow the `VAR_FILE` → `VAR` pattern at startup (see `payment.yaml` and
`hyperme-sh/payment-service` `selfhost/entrypoint.py`).

Typical patterns:

1. **Env file only** — put `KEY=value` lines in `SPANOPTICON_CONFIG_DIR/<service>.env`
   when the value is not a file path.
2. **File path in env** — set `VERIFICATION_KEY_FILE=/run/secrets/verification-key` in
   `verification.env` and mount the secret at `/run/secrets/verification-key`.
3. **Compose secret** — declare a secret in an override file and map it into the
   service `secrets:` section; reference the mount path in `*_FILE` variables.

Keep secret files outside the repository checkout. Rotate by updating the file
and recreating the container.

## Helm

The same logical settings appear in Kubernetes as Secrets and ConfigMaps named in
`profiles/enterprise/helm/values.*.yaml` (for example `portal-secrets`,
`plane-secrets`, and `plane-config`). Plane's generated accounting ConfigMap
holds only `ACCOUNTING_BACKEND`; put `AI_REVIEW_MODEL_COSTS_JSON` on `plane-secrets`
or `plane-config`. Put `PLANE_AI_TOKEN` on `plane-secrets` only (not `plane-config`),
because ConfigMaps are broadly readable. Both maps load through Plane `envFrom`.
Translate each `environment` requirement to Secret keys or ConfigMap
data. Translate `secret_file` requirements
to Secret volume mounts and `*_FILE` environment variables pointing at those paths.

## How to use this with a new install

1. Choose a preset (`compose.s3rch.yaml` for the s3r.ch tenant overlay only,
   `compose.hyperme.yaml`,
   `compose.spanopticon.yaml`, or `compose.opensource.yaml`).
2. Read `manifest.yaml` for the service list in that preset.
3. For each enabled service, open its detail YAML and provision required settings
   in `SPANOPTICON_CONFIG_DIR` (or Helm Secrets).
4. Follow linked `source_docs` for Plane setup and Keycloak clients.
5. Start Compose from `profiles/enterprise/` with the documented `--profile`
   flags and optional HAProxy override.

Optional Payment and Verification services are documented here for the generic
Spanopticon profile even when open-source bundles exclude them.

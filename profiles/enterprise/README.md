# Enterprise deployment configurations

Choose a site preset to replicate its web app, or start with the generic Spanopticon template and select the services you operate.

| Configuration | Starts by default | Suggested additions |
| --- | --- | --- |
| s3r.ch | No containers in the site preset (static hosting is separate) | See [s3r.ch static tenant](#s3rch-static-tenant). Merge `compose.spanopticon.yaml` (or Helm `values.spanopticon.yaml`) and enable Edge, Auth, User, ACL, Storage, Gateway, Plane and any other Spanopticon services your static site calls. |
| Hyperme.sh | Hyperme.sh web app | Add Portal, Edge, Auth and User for an account console. Add Gateway and Plane for a compute marketplace. Add Verification when a product flow uses it. |
| Spanopticon | Select the services you need | Enable Portal, Edge, Auth, User, ACL, Storage, Gateway, Plane or Verification individually. |

See the [service requirements](service-requirements/README.md) for the environment files, secrets and endpoints used by each preset.

The generic template starts the selected service containers. Configure their
upstream endpoints, Plane database and any external identity provider for your
environment. Follow the Verification deployment instructions when enabling it.

- [s3r.ch minimal install](https://github.com/FyberLabs/s3r.ch/blob/master/docs/install-minimal.md)
- [s3r.ch Spanopticon integration](https://github.com/hyperme-sh/spanopticon/blob/main/docs/s3rch-interfaces.md)
- [Payment service](https://github.com/hyperme-sh/payment-service)
- [Verification deployment](https://github.com/hyperme-sh/spanopticon/tree/main/verification)

## Open-source install

The Spanopticon bundle includes `compose.opensource.yaml` and
`helm/values.opensource.yaml`. Both start Portal, Edge, Auth, User, ACL, Storage,
Gateway and Plane Core using the versioned public images listed in those files.
The separately documented TEST templates continue to track each service’s `latest` tag.

Provision PostgreSQL for Plane and an OIDC issuer you operate. Give only Plane
the database credentials. Configure Auth, User, ACL, Storage and Payment with
the [Plane HTTP endpoint](service-requirements/README.md#plane-connection)
in their Compose environment files or the corresponding Helm settings.

| Image | Source and build |
| --- | --- |
| Portal | [Portal Dockerfile and operator settings](https://github.com/hyperme-sh/controlplane-portal/blob/v0.1.2/docs/public-preparation.md#operator-managed-installation) |
| Edge | [Edge source](https://github.com/hyperme-sh/controlplane-edge) |
| Auth | [Auth source](https://github.com/hyperme-sh/auth-service) |
| User | [User source](https://github.com/hyperme-sh/user-service) |
| ACL | [ACL source](https://github.com/hyperme-sh/acl-service) |
| Storage | [Control Plane Core source](https://github.com/hyperme-sh/controlplane-core) |
| Gateway | [Gateway source](https://github.com/hyperme-sh/gateway) |
| Plane Core | Prebuilt public Core image. The Plane source repository is private. |

Set Portal's `AUTH_SECRET`, `AUTH_KEYCLOAK_ISSUER` and `AUTH_KEYCLOAK_ID` for
your issuer's Portal client. Register its Portal callback URL
`https://<portal-host>/api/auth/callback/keycloak`. Set
`NEXT_PUBLIC_CPEDGE_URL` and `NEXT_PUBLIC_HYPERMESH_GATEWAY_URL` to the
browser-reachable HTTPS endpoints. Set Plane's `USER_AUTHORITY_URL` and
Portal's `NEXT_PUBLIC_USER_SERVICE_URL` to the HTTPS User authority or to the
Edge HTTPS origin that serves its authority routes. Set Portal's
`PORTAL_INTERNAL_PLANE_URL` to your HTTPS Plane Core origin. Portal uses this
origin for authenticated quota reads. Use the [HAProxy instructions](#haproxy-tls-edge)
with `compose.opensource.yaml` or `helm/values.opensource.yaml`, or connect the
internal services to your own ingress.

```sh
export SPANOPTICON_CONFIG_DIR=/secure/spanopticon
docker compose -p spanopticon -f compose.opensource.yaml up -d
helm upgrade --install spanopticon ./helm -f helm/values.opensource.yaml -n spanopticon
```

Choose one install command. Portal starts in internal-quota mode. Provision an
active tenant and an organization membership with lease purchase permission in
User. The preset enables User's scoped authority and makes Plane verify it on
quota reads and lease reservations. Plane stores operator-granted quota units
in PostgreSQL. The units track lease usage and carry
no monetary value. Provision quota through Plane's
`POST /api/v1/hypermesh/accounting/grants` operator API. The open-source files
exclude Payment, Billing, Verification, the hosted Plane runtime and the
branded Hyperme web app. They supply no Stripe Connect settings. For hosted
opt-ins, use the separately documented templates and obtain the owner registry,
service credentials and integration settings for each private service.

## Accounting

Enterprise and self-hosted bundles use the internal quota ledger by default for
paid features and leases. Plane uses quota units to track allocations and usage.
Fyber's hosted Payment service handles fiat through Stripe. It stays disabled by
default and can be selected explicitly for Fyber-hosted deployments with
`--profile payment` in Compose or `services.payment.enabled=true` in Helm.
The planned crypto SDK is excluded from every published base bundle.

Plane accepts three `ACCOUNTING_BACKEND` settings.

- `internal` uses Plane's own PostgreSQL database. Plane defaults
  `ACCOUNTING_DATABASE_URL` to `DATABASE_URL`. Supply the database settings
  in `plane.env` for Compose or the existing `plane-secrets` Secret for Helm.
- `none` selects lab mode. Authentication and authorization still apply.
- `http` uses the configured accounting service. Set `ACCOUNTING_URL` and
  supply `ACCOUNTING_TOKEN` through the service's secret configuration.

Plane runs the public core image, `ghcr.io/hyperme-sh/hypermesh-plane/core:latest`,
in both Compose (`PLANE_IMAGE`) and Helm (`services.plane.image`). It follows
Plane's `latest` tag, pulls without registry credentials and does not
include the billing package. Select plane images by tag, not digest.

Set `PLANE_ACCOUNTING_BACKEND` in the Compose interpolation environment or
`services.plane.accountingBackend` in Helm values to select a backend. Helm
writes the selected backend to a release-specific ConfigMap and reads database
credentials from the existing Secret.

## s3r.ch static tenant

s3r.ch ships as **pure static hosting** with zero API routes in the site bundle.
Browsers authenticate directly against Spanopticon **Auth** and Keycloak using
PKCE and user tokens. The static site has no API of its own; browsers call control
plane routes on the Spanopticon deployment (Auth, Edge, ACL, and related
services) over HTTPS. Adapters in the static bundle use those origins only.

The **tenant overlay** for hosted and self-hosted Spanopticon installs remains the
data-only product file in the s3r.ch repository:
[`deploy/spanopticon/overlay.json`](https://github.com/FyberLabs/s3r.ch/blob/master/deploy/spanopticon/overlay.json)
(`schema_version: 1`, `product: "s3r.ch"`, `plane_overlay: "s3rch"`,
`services: ["plane", "keycloak"]`, `login.kind: "shared-issuer"`). Spanopticon
validates that overlay at deploy time; removing the former stateful `s3rch-web`
Compose/Helm contract does not remove this tenant binding.

The **GunDB bootstrap peer** for the s3r.ch network is hosted under Spanopticon
in the s3r.ch tenant. Install the [optional peer overlay](#s3rch-peer)
separately from static hosting.

`compose.s3rch.yaml` and `helm/values.s3rch.yaml` are intentionally empty
service lists. Pair them with the generic Spanopticon template and enable the
profiles or Helm flags your deployment needs.

For shared sign-in, provision Auth and User against the same Plane HTTP API as
other Hypermesh products. In `auth.env` and `user.env`, set
`HYPERMESH_PLANE_URL` and `PLANE_SERVICE_URL` to the Plane origin reachable
from those containers. Use a trusted HTTPS origin for User, including on a
shared Compose network.
See [Plane connection](service-requirements/README.md#plane-connection).

Use the [s3r.ch configuration guide](https://github.com/FyberLabs/s3r.ch/blob/master/docs/configuration.md)
for static-site session, signing and identity settings.

## Compose

Run these commands from this directory. Set `SPANOPTICON_CONFIG_DIR` to the
directory containing your service environment files.

```sh
docker compose -p s3rch -f compose.s3rch.yaml -f compose.spanopticon.yaml \
  --profile auth --profile user --profile edge --profile acl --profile storage up -d
docker compose -p hyperme -f compose.hyperme.yaml up -d
docker compose -p spanopticon -f compose.spanopticon.yaml --profile portal up -d
```

The site presets keep their HTTP ports inside the Compose network. Enable
[HAProxy](#haproxy-tls-edge) to serve them over public HTTPS. The Hyperme.sh
default image comes from its owner's private
registry. Set `HYPERME_WEB_IMAGE` to the tagged image in a registry you can pull
from when running your own copy. Each generic service reads a matching
`<service>.env`. Enable additional services with another `--profile` flag. To add one to a
site release, pass the generic file alongside the site file. For example:

```sh
docker compose -p s3rch -f compose.s3rch.yaml -f compose.spanopticon.yaml --profile storage up -d
```

## Helm

Use the same chart with the values file for the selected preset. Create the ConfigMaps
and Secrets referenced by the enabled services in the release namespace. Set
`imagePullSecrets` for private images. Set `services.hyperme-web.image` to your
registry's tagged image if you run a copy of the Hyperme.sh web app. For s3r.ch,
merge `values.spanopticon.yaml` and enable only the Spanopticon services the
static site uses; static assets are not deployed by this chart.

```sh
helm upgrade --install s3rch ./helm -f helm/values.spanopticon.yaml -f helm/values.s3rch.yaml -n s3rch \
  --set services.edge.enabled=true --set services.auth.enabled=true --set services.user.enabled=true
helm upgrade --install hyperme ./helm -f helm/values.hyperme.yaml -n hyperme
helm upgrade --install spanopticon ./helm -f helm/values.spanopticon.yaml -n spanopticon \
  --set services.portal.enabled=true
```

Add `-f helm/values.spanopticon.yaml` before a site values file to let that release
select optional services too. The chart creates internal Services. Enable
[HAProxy](#haproxy-tls-edge) when this release provides its own TLS edge.
Set the image tag for each enabled service
independently. Compose pulls the selected tags on startup. Each Helm upgrade
replaces the pods so Kubernetes pulls those tags again.

## HAProxy TLS edge

HAProxy is opt-in. Assign one public hostname per enabled service and point
its DNS at HAProxy. It serves HTTPS for matching TLS SNI and HTTP Host and
redirects HTTP for those hostnames to HTTPS. Only HAProxy publishes public
ports, 80 and 443. Each backend receives plain HTTP and keeps its existing
paths. Edge continues to route `/api/v1/*`.

HAProxy replaces `X-Forwarded-For`, `X-Forwarded-Proto` and
`X-Forwarded-Host` and clears alternate forwarding headers. It passes
`X-Tenant-ID` through for the service to validate against the credential.
Provide a PEM with the certificate chain and matching private key for each
hostname, or a certificate covering several hostnames.

### Enable in Compose

From this directory, use Docker Compose v2 with `config --no-env-resolution`
and `configs.content` support, and Python 3.11 or later. Generate the override
from the same preset and profiles you will start.

```bash
preset=(-f compose.spanopticon.yaml --profile edge --profile gateway --profile auth)
docker compose "${preset[@]}" config --no-env-resolution --format json |
  python3 render_compose_haproxy.py --domain enterprise.example \
    --subnet 172.31.244.0/24 \
    --hostname edge=api.enterprise.example --cert-dir /secure/haproxy/pems \
  > haproxy.compose.json
docker compose "${preset[@]}" -f haproxy.compose.json --profile haproxy up -d
```

`--domain` yields `<service>.<domain>`. Repeat `--hostname SERVICE=HOSTNAME`
for any service that needs a different name. For a site preset, select
`compose.s3rch.yaml` or `compose.hyperme.yaml` and the desired optional profiles.
Regenerate the override when the service selection or hostnames change. The
PEM directory mounts read-only at `/etc/haproxy/tls`; allow the container's
HAProxy user to read it.

Choose an unused private IPv4 subnet for each Compose project. The override
reserves its second usable address for HAProxy and gives Compose the upper half
for dynamic allocation. Override either choice with `--proxy-ip` or
`--dynamic-range`. The override sets `CPEDGE_TRUSTED_PROXY_CIDRS` on Edge and
`FORWARDED_ALLOW_IPS` on Gateway to the single reserved address. Compose creates
the network with this IPAM configuration, so an existing project network must
be recreated to adopt it. Recreate HAProxy after replacing its PEM files.

### Enable in Helm

Create an Opaque Secret in the release namespace, with the combined PEM files
as keys. For example, supply `edge.pem` under the Secret name
`enterprise-haproxy-tls`. Helm mounts the Secret read-only at
`/etc/haproxy/tls`. Restart the HAProxy Deployment after replacing the Secret's
PEM files.

```yaml
# haproxy.values.yaml
haproxy:
  enabled: true
  domain: enterprise.example
  hostnames:
    edge: api.enterprise.example
  tlsSecret: enterprise-haproxy-tls
  trustedProxyCidrs:
    - 192.0.2.10/32
```

Pass the file after the preset values. Replace the example CIDR with the source
addresses the Edge and Gateway pods actually see from HAProxy. Configure the
cluster network so only HAProxy can use those addresses and replacement HAProxy
pods stay inside the configured range. The chart requires the list when Edge or
Gateway is enabled and uses it for their trusted-proxy settings. Set
`haproxy.clusterDomain` if the cluster uses a DNS suffix other than
`cluster.local`. HAProxy uses a ClusterIP Service by default. Connect an
existing TCP edge to ports 80 and 443, with TLS passed through to HAProxy on
port 443. If that edge connects through the cluster nodes, set
`haproxy.service.type: NodePort` with explicit `haproxy.service.nodePorts.http`
and `haproxy.service.nodePorts.https` wired to the existing load balancer.
The other Services stay ClusterIP. Cloud load balancers are managed by the
infrastructure owner.

## Download a TEST bundle

Each preset has its own GHCR package. Pull the `latest` tag to get the
latest published configuration, or substitute its published `0.24.0-test.N`
tag to retrieve a specific version.

```sh
oras pull ghcr.io/hyperme-sh/spanopticon-config-s3rch:latest
oras pull ghcr.io/hyperme-sh/spanopticon-config-hyperme:latest
oras pull ghcr.io/hyperme-sh/spanopticon-config-spanopticon:latest
```

Extract the downloaded preset archive and run the matching Compose or Helm
command above. The separate `bundle.json` records the exact configuration tag
and the service image tags the files use. The bundle and service tags move
independently. Each TEST service tracks its own `latest` tag.


## s3r.ch peer

Use the s3rch enterprise bundle. Keep one writer, volume and Worker
credential per tenant and environment. Retain the existing s3r.ch Worker
routes for `/gun` and `/feed-cache/snapshot.json`. Set their origin to the
tenant HAProxy host for `s3rch-peer` and keep the WebSocket upgrade and
browser Origin intact. The Worker must overwrite the private origin header
on every request. Restrict the origin to Worker traffic.

In the private `s3rch-peer.env` file under `SPANOPTICON_CONFIG_DIR`, set
exactly one of these existing Worker credentials (32–256 printable ASCII
characters without spaces). Keep them out of browser configuration.

| Deployment | Peer setting | Header on origin requests |
| --- | --- | --- |
| Production | `S3RCH_PEER_ORIGIN` | `X-S3rch-Peer-Origin` |
| TEST | `S3RCH_TEST_ORIGIN_ID` | `X-Azure-FDID` |

The private [gun-peer service](https://github.com/hyperme-sh/gun-peer)
owns the image and Worker. Set `GUN_PEER_IMAGE` to the full tagged image reference
and provide registry pull access to `ghcr.io/hyperme-sh/gun-peer`. Install
`worker.mjs` from that same service release as the Worker on the peer
routes only. Set `PEER_ORIGIN_URL` to the HTTPS tenant HAProxy origin
without a trailing slash. Bind the same private credential from the table
as a Worker secret. Enable `nodejs_compat` with a compatibility date
of 2025-09-01 or later. Add this Wrangler binding with a unique namespace
ID per tenant and environment, replacing the example ID.

```toml
[[ratelimits]]
name = "PEER_UPGRADES"
namespace_id = "1001"
simple = { limit = 12, period = 10 }
```

The Worker derives a pseudonymous visitor key from the Cloudflare managed
client address and signs a short-lived upgrade header. Forward that header
unchanged through HAProxy. Upgrades without this proof fail closed. Clients
behind one public address share a budget. The peer also caps each visitor at
eight sockets and keeps limits across reconnects. Connections with no
accepted Gun frames for two minutes expire before new admission and on a
30-second timer. WebSocket control frames do not refresh this timeout.

For Compose, include `-f compose.s3rch-peer.yaml` in both the existing
HAProxy renderer input and the final Compose command. Use `up -d`.
The default backend hostname is `s3rch-peer.<domain>`. HAProxy forwards
the original path and upgrades HTTP/1.1 to WebSocket. Preserve the named
volume `s3rch-peer-data` on replacement. Allocate a quota on the volume
and restrict network egress to DNS and the public AppView HTTPS endpoint.

For Helm, use an existing ReadWriteOnce PVC
`s3rch-peer-data` writable by group 1000 and a Secret `s3rch-peer-origin`
with the same single setting. In the tenant release include
`-f helm/values.s3rch-peer.yaml --set-string services.s3rch-peer.image="$GUN_PEER_IMAGE"`
with the qualified version tag. Enable the chart's HAProxy as described
above. The deployment uses one replica with Recreate and mounts the PVC
at `/data`. Never mount this claim into the static site or another peer.

The [public peer contract](../../docs/s3rch-interfaces.md#gundb-bootstrap-peer-network-placement)
describes cache refresh and the client URLs. Dispatch the private gun-peer verification
workflow to run `peer/smoke.sh` on a disposable CI runner with the locally built
`GUN_PEER_IMAGE=gun-peer:ci`. The check reads the snapshot and writes a statement
using the current forum ID format (192 lowercase hex characters for the P-384
principal and 32 for entropy). After container replacement a fresh Gun client
reads the same record.

## Optional pricing and TURN Compose files

The generic bundle ships two independent additions. Neither starts by default.

- Include `compose.pricing.yaml`, set `PRICING_IMAGE` and provide
  `PRICING_SERVICE_TOKEN` in the private `pricing.env` file. Connect Plane to
  `pricing-plane` alongside its existing networks and set
  `HYPERMESH_PRICING_URL=http://pricing:8080` for public pricing transparency.
- Include `compose.coturn.yaml` with a protected `turnserver_config` in
  `OWNER_COMPOSE_SECRETS`. Configure authenticated allocations, peer restrictions,
  public address and relay bounds. Publish only the listener and relay ports
  required by the site and mount any configured TLS files read-only.

## Optional AI and TURN APIs

Include `compose.ai.yaml` or `compose.turn.yaml` only with a site overlay
that supplies issuer, tenant, service addresses and Plane integration. The
overlay must attach `${SPANOPTICON_CONFIG_DIR}/ai.env` to the ai service;
`compose.ai.yaml` does not declare `env_file` by itself. Both APIs listen
internally on port 8000. Use AI_IMAGE and TURN_IMAGE for the respective builds.
Neither file changes the default service set.

The TURN API issues credentials. The separate coturn relay owns the UDP ports.
Mount the same relay credential as `turn_auth_secret` under OWNER_COMPOSE_SECRETS
for UID 65532. Never include its contents in the Compose model.

Each file declares its own Compose profile, `ai` or `turn`. Compose still
interpolates required variables for included files before profile selection.
Omit unused files entirely. The AI v0.2.0 and TURN v0.1.1 images open
PostgreSQL on startup. A site using Plane for database access needs compatible
service builds before enabling either profile.

For Plane-compatible builds, the site supplies a private service env file.
AI uses PLANE_AI_TOKEN for accounting, PLANE_AI_PURCHASE_TOKEN for recording
verified purchases and AI_MARKETPLACE_EVENTS_TOKEN for incoming Marketplace
deliveries. Plane sends usage with AI_EVENTS_PRODUCER_TOKEN. TURN machine grants
use API_KEYS_INTERNAL_TOKEN for product keys and EVENTS_URL and TURN_EVENTS_TOKEN
for allocation delivery. Do not put these values in the bundle.

Registry-based AIuditor reviews (HM-046) are declared in
[`plane.yaml`](service-requirements/plane.yaml) and [`ai.yaml`](service-requirements/ai.yaml).
Set Plane [`AI_REVIEW_MODEL_COSTS_JSON`](https://github.com/hyperme-sh/plane/blob/main/docs/features/ai-review-journal.md)
in `plane.env` (Compose) or `plane-secrets` / `plane-config` on Helm (not the
accounting-only ConfigMap). Put matching `PLANE_AI_TOKEN` on Plane `plane-secrets`
and ai-service `ai.env` only—never in `plane-config`. Optional
[`AI_REVIEW_POLICY_JSON`](https://github.com/hyperme-sh/ai-service/blob/main/docs/features/platform-review-api.md)
with a `registry` block goes in `ai.env`. With `registry`, ai-service prefers qualifying self-hosted reviewers
before comparing estimated cost; USD rates stay on Plane only.

The isolated TEST client checks in scripts/test_vm_nightly/ai_turn.py need
a funded test model and a tenant-bound product key. They check same-request
replay, history, tenant isolation and relay expiry. Scheduling follows service
activation. No TEST operation runs from a profile render.

### Optional TEST API Keys proxy

For TEST only, include `compose.api-keys.yaml` with `compose.spanopticon.yaml`, enable the
`plane` profile and supply `API_KEYS_IMAGE` with the API Keys service tag.
Edge and Gateway can use `http://api-keys:8000` on the Compose network.
The proxy forwards caller credentials to Plane, which owns key persistence.
The health check measures proxy liveness only.

### AIuditor

Include the release fragment `compose.aiuditor.yaml` and set `AIUDITOR_IMAGE`.
Attach Plane and Edge to `aiuditor-plane` and the database server to
`aiuditor-db`. Supply the [AIuditor environment](service-requirements/aiuditor.yaml)
under `SPANOPTICON_CONFIG_DIR`. Only AIuditor receives its PostgreSQL URL.
Use a dedicated `aiuditor` database with a writable public schema for native
startup migrations. The full operator API keeps machine identities, replay
protection and revocations there. The `/ready` probe checks SQL connectivity
and authorization.

Set `API_KEY_EXCHANGE_JWT_SECRET` in `aiuditor.env` to the issuer's tenant
session signing secret. The fragment checks this and `HYPERMESH_SERVICE_URL`
before startup. Set `AIUDITOR_REQUIRED_WRITER=private` in `plane.env` to
match the operator role for onboarding and certification.

Share a dedicated `AIUDITOR_INTERNAL_TOKEN` between Plane and AIuditor.
Set Plane's `AIUDITOR_SERVICE_URL` and Edge's `CPEDGE_AIUDITOR_SERVICE_URL`
to `http://aiuditor:8000`. Use `HYPERMESH_SERVICE_URL=http://plane:8000`
for the reverse HTTP connection. Verify fresh Host heartbeats after enrollment.

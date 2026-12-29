# Generate and qualify a deployment

Use `scripts/new_plane.py NAME --repository REGISTRY/REPOSITORY --image REGISTRY/REPOSITORY:TAG --assurance-config CONFIG.json --output DIRECTORY`.
Names are lowercase DNS labels up to 63 characters and must start with a letter,
so Service names work without optional cluster feature gates. Images require an explicit tag in the configured registry/repository. Runtime digests are refused.
The output directory must not exist; existing deployments are never overwritten.
Both output files use JSON, which Docker Compose and Kubernetes accept directly.

## Local Compose

Inspect `compose.yaml`, configure required service settings through a separate
Compose override and validate the result:

```sh
SPANOPTICON_SECRET_KYC_CLIENT_FILE=/secure/kyc-client \
  docker compose -f example-plane/compose.yaml config --quiet
```

The default port binds only to loopback (`127.0.0.1:8080`). Starting the workload
is an explicit operator action. Choose a different host port in an override if
needed. The image is private only if its registry enforces that; configure
registry login separately. Compose does not supply HTTP readiness probes because
minimal images may contain neither a shell nor an HTTP client. Verify both health
endpoints externally before sending traffic.
The container's `/tmp` uses a memory-backed mount owned by UID and GID 65532
with mode `0700` and execution, device files, and setuid disabled.

## Kubernetes

`kubernetes.json` contains a Namespace, Deployment, ClusterIP Service and
default-deny NetworkPolicy scoped to the generated application pods. It creates no public ingress,
credentials, storage, workload identity or cloud resources. The pod disables
automatic service-account token mounting, drops capabilities and uses the runtime
default seccomp profile.
Each generated pod has a single workload container and its own bounded,
memory-backed `emptyDir` at `/tmp`.

Before applying, add narrowly scoped network policies for authorized callers,
DNS and required dependencies, plus reviewed credential/image-pull-secret and
configuration overlays. Use a network-policy-enforcing CNI. Validate with your
cluster version's schema and admission policies. Default-deny means the generated
service cannot receive ordinary application traffic until you authorize it.

Run server-side dry-run against the intended cluster only after reviewing the
context and namespace. Verify that the application name and labels do not collide
with an existing workload; use a dedicated namespace for each plane. Application readiness, migration/rollback compatibility,
resource sizing, backup restore and dependency outage behavior require integration
qualification. The example limits and probe timings are initial values, not
capacity claims.

## Release record

Record the image digest, configuration revision, dependency contracts, migration
plan, checks performed, deployment environment and rollback owner. Separate
local validation, CI results, deployment and observed runtime acceptance. Never
record credentials or private customer data in public release documentation.

## Required assurance selection

Use `examples/assurance/kyc.json` as a configuration shape, replacing its
`.invalid` URL and provisioning the external credential through your secret
manager. It contains no usable credential. Supported modes are `kyc`,
`verification` and `both`. The `providers` object must contain exactly the selected
keys (`kyc` and/or `verification`), each with `url` and `credential_secret`.
`render_release.py` also requires `--assurance-config`; neither rendering entry
point permits a deployment with neither authority selected.

The generic renderer applies the contract to each rendered plane. Only render
images implementing that contract, and use credentials scoped to their owner
interfaces. This is not a credential distribution mechanism for arbitrary
microservices. See [runtime contract](runtime-contract.md#deployment-assurance)
for availability, evidence, and independent Stripe payment requirements.

## Independent service channels

The registry/repository is trusted deployment configuration, not derived from
the supplied image. The shared contract is vendored from `.github` commit
`a1963cff270b3336348061ae6efe638bebdea876`; source hashes and positive/negative
vectors accompany it. The CLI requires `--repository` and keeps the tag unchanged.
Compose pulls on each start; Kubernetes pulls on each pod start. Existing pods
need the deployment owner's normal channel reconciliation to advance.

`render_release.py` reads `service-channels.json` and `approved-repositories.json`
from `RELEASE_RUNTIME_DIRECTORY`, which defaults to the current working directory.
Use `--services` and `--repositories` to confirm those paths. The service map uses schema 1 and a
`services` object; the repository file maps each service name to its allowed
registry/repository. Every container component must be present. Compatible peers
may use different patch tags. Artifact identity stays in the independently
validated release.json and does not replace the running service reference.

The explicit `--artifact-qualification-only` path preserves historical isolated
bundle qualification under #20. It is not the running TEST configuration path.
Production still requires its existing explicit promotion; supplying a tag here
does not authorize it.

Full cross-service integration runs in this repository's
[`spanopticon-integration` workflow](../.github/workflows/spanopticon-integration.yml)
and the TEST-VM / startup nightly workflows. **FyberLabs/infra** dispatches those
lanes through the VPN scheduler; this repo exposes `workflow_dispatch` entry
points only. Service and library repositories keep pull requests to unit and
contract tests; Spanopticon is deployment and integration packaging, not a
service, so that narrow PR rule does not apply here. Spanopticon PR CI still
runs unit and contract checks, Helm rendering where relevant, and ephemeral
Compose or enterprise smoke when paths change.

## Enterprise deployment configurations

Use the [named Compose and Helm presets](../profiles/enterprise/README.md) to
replicate s3r.ch or Hyperme.sh, or select the services for a generic Spanopticon
deployment. Verification is optional.

Enable the [HAProxy TLS edge](../profiles/enterprise/README.md#haproxy-tls-edge)
when the preset should accept public traffic. Compose uses the generated
override and `haproxy` profile; Helm uses `haproxy.enabled` and an existing PEM
Secret. Both derive hostname backends from the enabled services. HAProxy
terminates TLS, forwards plain HTTP internally and is the only service
exposed on ports 80 and 443. Helm defaults to an internal Service and can
expose operator-selected NodePorts for an existing TCP load balancer. Configure
Edge and Gateway to trust only HAProxy's source addresses.

Enterprise bundles use Plane's internal quota ledger for paid features and leases.
Select `internal` (default), `none` (lab mode), or `http` (remote accounting)
with `PLANE_ACCOUNTING_BACKEND` in Compose or `services.plane.accountingBackend` in
Helm. In internal mode, Plane uses its own PostgreSQL database.
`ACCOUNTING_DATABASE_URL` defaults to `DATABASE_URL`. Supply database credentials
through the operator-managed environment file or Kubernetes Secret. HTTP mode
requires `ACCOUNTING_URL` and `ACCOUNTING_TOKEN`.

Fyber's hosted fiat Payment service is an explicit opt-in. The planned crypto SDK
is excluded from the base bundles.

## Enterprise Portal configuration

The enterprise generator reads `deployment/enterprise-services.json`. Its Portal entry selects
the owner repository and the registry tag to deploy. Adjust `channel` to use
another authorized tag on that repository. The included inventory follows
`ghcr.io/hyperme-sh/controlplane-portal/runtime:latest`.

```sh
python3 scripts/render_fleet.py --chart-version 0.1.0 --output portal-bundle
```

The output includes `compose.json`, `chart.tgz`, and `runtime-inputs.json`.
The chart version describes the generated configuration. Compose and Helm use
the image currently published at the configured tag when deploying. A Helm
upgrade rolls the Portal pod so it pulls the tag again.

Provide the settings listed in `runtime-inputs.json` from the owning
environment. Compose reads these as environment variables and mounts the
Portal session secret from the file referenced by `PORTAL_AUTH_SECRET_FILE`.
Helm reads the settings from ConfigMap `portal-settings`, the session secret
from key `token` of Secret `portal-auth`, and image pull credentials from
Secret `fleet-ghcr` in the release namespace. Use the existing secret store and
deployment identity. The bundle contains references only. Connect Portal to
the environment's ingress, identity provider, and service endpoints.

After those inputs are ready, the enterprise deployment workflow can use either
engine:

```sh
docker compose --file ./portal-bundle/compose.json up --detach --pull always
helm upgrade --install portal ./portal-bundle/chart.tgz --namespace portal --wait
```

Each service owner builds, qualifies, and publishes its image. Library releases
trigger rebuilds through the declared library-to-service dependencies. The
enterprise generator reads the configured tags and leaves the component release
workflows independent.

Bundle-backed Helm upgrades replace the deployment pods and pull the configured
tag again. OCI config bundle digests verify the downloaded configuration files.

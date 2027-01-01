# Spanopticon

Documentation and deployment templates for independently owned service planes.
A plane combines services behind explicit identity, tenant, event and operations
contracts. Service implementations and their release cycles remain in their own
repositories.

See [coordinated releases](docs/releases.md) for shared major/minor versions,
independent patches and the compatibility gate.

The [network genesis contract](docs/network-genesis.md) defines network root rotation and recovery.

Start with [architecture](docs/architecture.md), then
[generate a deployment](docs/deployment.md). The generator produces Docker Compose
and Kubernetes manifests for an image you supply by an explicit tag.
It creates files only; it does not deploy resources, provision credentials or
publish service images.

```sh
python3 scripts/new_plane.py example-plane \
  --repository registry.example.org/team/plane --image registry.example.org/team/plane:latest \
  --assurance-config examples/assurance/kyc.json \
  --output ./example-plane
```

Replace the example image tag with a qualified application artifact.
The image must implement the [runtime contract](docs/runtime-contract.md).

For OCI bundle digest verification, see [deployment bundles](docs/deployment-bundles.md).
[Fetch and deploy a test bundle](docs/test-deployment.md) covers GHCR resolution of
`latest`, local assembly and validated Compose/Helm plan/apply commands.
Install `requirements-deployment.txt` before running deployment tools or the full
test suite; the generator, fetcher and content verifier remain standard-library-only.

Run local checks with `python3 -m unittest discover -s tests -v`.
Python 3.11 or newer is required; the generator has no third-party dependencies.

These templates are starting configurations. Read the deployment checklist before
using them with real traffic. Public documentation does not grant access to
private service implementations.

## License

The documentation, templates and generator in this repository are licensed under
the [Apache License, Version 2.0](LICENSE).

## Feedback intake release channel

Every merge to main publishes the next patch in the major.minor from `VERSION`.
Infra supplies the repository variable `ACR_NAME` for Azure login and the
`spanopticon-intake` mirror destination. GHCR and ACR receive the same `vX.Y.Z` image and `latest` alias. Infra uses the
`latest` alias to select the matching `vX.Y.Z` image. The service readiness endpoint
is `/health/ready`.

## Open-source install

Use the [Spanopticon Compose or Helm preset](profiles/enterprise/README.md#open-source-install)
to install Portal with the public owner services and Plane Core's internal quota ledger.

Lock cryptography 51.0.1 for both sample services because the operator includes settlement requirements.
All three locks use FastAPI 0.169.1. Refresh the operator, settlement and intake locks together when their shared FastAPI, Uvicorn or Psycopg pins change.

## Scheduled TEST jobs

See the [scheduler and nightly runbook](docs/runbooks/test-scheduler.md) and the
[Keycloak and browser runbook](docs/runbooks/test-keycloak.md) for read-only checks of CI results.

Infra dispatches hourly integration and both nightly workflows. The dedicated
`spanopticon-test-vm` runner group on DEBRUNNER-1 accepts only those workflows
on main. Public PR checks stay on hosted runners. Each scheduled workload rechecks the
scheduler actor and original 15-minute UTC window. To repeat all three startup
jobs, [run the full TEST suite on demand](docs/startup-consumer-nightly.md#run-the-full-startup-suite-on-demand).

Infra syncs a probe-only SSH identity, both host pins and both addresses to
the main-only TEST environment. The router relays only to the TEST guest.
The guest accepts fixed probes for Compose status, coturn inventory, Plane version,
readiness, [billing history](docs/features/payment-history.md) and four Plane suites. Before checking Compose health, the TEST VM nightly
logs the [Infra coturn inventory](https://github.com/FyberLabs/infra/pull/5359).
`running_coturn_images` lists matching running Docker images, including relays
outside Compose. `coturn_host_service_package` records the active host service's
Debian package version or an explicit status. An empty list only means no
matching container was running. A missing or malformed probe response fails
the inventory check.
The runner fetches the matching Plane Git release and checks that the deployed
probe reports the same version. Keycloak tooling comes from the source revision
verified against the published GHCR version in `keycloak/tooling_source.json`.
Startup
identity and consumer fixtures are separate from the VM probe transport.

The TEST publisher keeps existing version tags. It fills a missing ACR version
and updates both `latest` aliases from the checked build archived by this run.

### Lab controller compatibility

The manual Isolated lab controller compatibility workflow exercises Plane
main through its in-process HTTP router with ephemeral Ed25519, P-384 and
ML-DSA keys. It checks observation, first-start eligibility, replay after
a heartbeat and release. It substitutes synthetic owner, storage and
capacity fixtures. It cannot establish live readiness or host activation.

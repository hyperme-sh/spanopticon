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


## Scheduled TEST jobs

The VPN scheduler dispatches hourly integration, TEST VM nightly and startup
nightly on main. Each job runs on a fresh GitHub-hosted Ubuntu 24.04 runner.
The workload checks the original scheduler identity and UTC slot again before
running TEST commands. A run delayed past its 15-minute window must wait for
the next scheduled occurrence.

A hosted runner has no persistent SSH host trust or private network access.
TEST transport, trusted host keys and fixture settings must be provisioned
separately. Keep strict SSH host checking enabled. Plane suites require
`scripts/test_vm_integration.py` at the revision in `plane/tooling_source.json`.

# Service releases and configuration

Each Hypermesh **service** publishes on its own release line. Plane, Gateway,
and feedback intake are independent examples: the intake runtime publishes its
next patch to GHCR and ACR after each merge to `main`, Infra resolves `latest`
to the matching `vX.Y.Z` tag for TEST, and production uses an explicitly
selected version with health checks in the owning workflow.

**Spanopticon** is not a Hypermesh service; a future coordinated Spanopticon
release pattern (bundling or tracking many service images as one product line)
is **undecided**. What this repository publishes today:

- **Feedback intake image** — each merge to `main` runs
  [`.github/workflows/publish-intake.yml`](../.github/workflows/publish-intake.yml),
  which allocates the next `v{VERSION}.{patch}` git tag from the repo-root
  `VERSION` file and publishes `ghcr.io/hyperme-sh/spanopticon/intake` (and an
  ACR mirror) at that tag plus `latest`.
- **Enterprise Compose/Helm configuration packages** — pushes to `main` under
  `profiles/enterprise/` (or an owner-authorized `workflow_dispatch`) run
  [`.github/workflows/enterprise-config-bundles.yml`](../.github/workflows/enterprise-config-bundles.yml)
  and publish OCI configuration bundles; they reference service image tags rather
  than replacing service owners' semver publication.
- **Deployment templates and integration scenarios** in git — consumed from
  checkout or the bundles above; TEST is a live Compose stack that refreshes
  semver-tagged **service** images on a short cycle today. Queuing those refreshes
  around integration runs is intended
  ([D25](https://github.com/hyperme-sh/docs/blob/main/design/v0-plus-design-paper.md#d25-test-integration-environment))
  but not yet implemented.

Hypermesh service owners remain responsible for tagging and promoting their own
images.

Use component semver tags in deployment configuration. Image digests are
resolved at pull time. The inventory examples below are synthetic fixtures for
the optional template renderer.

## Render a validated bundle

```sh
RELEASE_RENDER_OUTPUT=/path/to/new-output-directory python3 scripts/render_release.py \
  --previous /path/to/accepted/release.json \
  --candidate /path/to/candidate/release.json \
  --assurance-config /path/to/assurance.json
```

The renderer validates the version and artifact inventory before writing files.
It selects container images by their tags and records their verified artifact
digests in the output manifest. Package artifacts appear only in the manifest. The output
must not exist. The default path is `rendered-release` in the current working
directory. `--output` confirms the configured path. A final `release.json` is
written only after all files are written.
No registry login, cluster operation, image pull or deployment occurs. Add reviewed
service-specific identity, configuration, storage and network overlays before
applying; generated services do not automatically gain access to one another.

A bundle has a schema version of `1`, a `line` (`MAJOR.MINOR`) and a nonempty
`components` object. Each component specifies a `version` and an `artifact`
with `kind`, `uri` and `sha256`. A container URI carries its version tag.
Historical OCI digest references remain readable and map to the recorded
version tag. The owner workflow verifies the digest of each package or image.
See the synthetic [example bundles](../examples/releases/README.md).


## Component repository ownership

The initial coordinated line is **0.24.x**. Component owners retain their
package versions and control their own publication. A component never calls,
pins or imports its consumer's workflows or code. Spanopticon deployment
configuration and integration scenarios reference the component's published
version-tagged image; they do not gate the component's publication. Spanopticon
maintains coordinated bundle manifests here. The owner image pipeline publishes
a version tag using its own repository format.

Package-only components publish and verify their own distribution using their
owner workflows. A coordinated bundle records package provenance alongside
container entries. The component-image workflow verifies the recorded images.

### Offline preparation input checks

`RELEASE_PREPARATION_FILE=PATH/preparation.json python3 scripts/prepare_release.py
--candidate PATH/release.json --source-root CHECKOUT` verifies local inputs
without contacting a registry or requiring a previous stable release. It does
not call initial-publication admission or change release history. Existing
`check_release.py` and component admission retain their baseline requirements.
The preparation file defaults to `preparation.json` in the working directory.
Use `--provenance` to confirm the configured path.

The provenance JSON has `schema_version: 1`, a full `source_revision`, `locks`
(a nonempty mapping of checkout-relative lock paths to SHA-256 digests), and
`artifacts` (candidate-relative file paths keyed by every component name).
The source checkout must match the revision and have no tracked changes. Every
lock must be tracked and match its recorded digest. Local artifact bytes must
match the candidate manifest. The candidate supplies its component inventory.

This checks supplied inputs only. It does not establish that artifacts were
freshly built from that checkout, that every dependency has been enumerated,
or that consumers passed. The owner build and qualification harness must
establish those properties separately. Installer compatibility is checked when a
verified stable wheel baseline is supplied, as described below.
The machine-readable result explicitly reports `publication_authorized: false`.
A legitimate prior stable release still requires normal compatibility admission;
a successful preparation check cannot replace that step or authorize promotion.

Preparation now accepts `--baseline-root` and `--repository`. When a baseline is
provided (or an accepted directory exists in the source checkout), it verifies
that record through the existing stable-release verifier before comparing
version and artifact metadata. Test snapshots, unknown registry responses and
incomplete accepted records fail closed. A baseline wheel must also be retained as
`installer_artifact` in its accepted component, with bytes matching the published
artifact digest. Missing historical installer metadata is not reinterpreted as
compatibility. Installer comparison conservatively requires unchanged Python
requirements, dependencies, extras and entry points; independent patch versions
remain supported.

Wheel preparation also checks direct URL dependencies against `direct_urls` and
`installed_direct_urls`, keyed first by component and then normalized dependency
name. Each lock entry supplies the exact HTTPS URL with a SHA-256 fragment, the
same `sha256`, and a bundle-relative `path` to the downloaded bytes. Each installed
entry is the PEP 610 document from that installed distribution. Credential URLs,
missing hashes, substituted URLs, changed bytes and incomplete installed records
are rejected. VCS dependencies remain with the existing owner fixture verifier;
this path refuses them rather than making a weaker substitution. Existing owner
exporters and environment verifiers retain issues #10 and #15.

The shared `release/preparation-vectors.json` and `preparation_contract.py` cover
both the Spanopticon and vendored publisher path. Registry responses and package
wheels in those vectors are synthetic. `scripts/qualify_release_preparation.py`
archives this checkout, checks its dependency lock, and runs the consumer contract
suite from the extracted archive when invoked in CI or a scheduled batch. That
proves the template bundle consumer path, not every package owner or a live
deployment.
The current source inventory is `release-inventory-2026-11-12.json`; listed
exporter paths are an audit, not qualification or a fixed expected fleet count.
The exact production release target remains an external owner decision.

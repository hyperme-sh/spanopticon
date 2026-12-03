# Coordinated releases

Every participating repository uses the same **major/minor** version. Patch
numbers advance independently: a `1.4` bundle can contain `1.4.2` and `1.4.9`.
A coordinated minor release advances every participating component to `1.5.x`.
A breaking API change requires a new major version, including before `1.0`.
Pre-release versions are not supported by this initial stable-release gate.

GitHub `test-<commit>` prereleases are development artifact snapshots. A wheel's
embedded package version does not publish or reserve that stable version.

Spanopticon keeps its GHCR version-tag inventory in this repository. The proposed
versions are in `releases/candidate/release.json` and accepted versions are in
`releases/accepted/release.json`. Each record names the release line, component
versions, published image tags, manifest digests and contract snapshots. The
bundle commit records the exact candidate and accepted inputs. The example
bundles are synthetic.

```sh
python3 scripts/check_release.py \
  --previous /path/to/accepted/release.json \
  --candidate /path/to/candidate/release.json
```

Both files are required. The gate never silently substitutes the PR base or HEAD
for the last accepted release, and has no skip/waiver switch. Initial bootstrap
must be produced from tested artifacts, validated contracts and recorded provenance,
then recorded as an immutable accepted bundle before subsequent releases can use
this check. Bootstrap does not require a human approval step.

## Compatibility rules

- Patch releases must preserve the complete parsed API snapshot. Object-key order
  and whitespace may differ. OpenAPI `info.version` must match the component
  version and is excluded only from the compatibility comparison. Even additive API changes wait for a minor release.
- Existing versions cannot change their artifact or API. Versions cannot roll back.
- Component versions must match the bundle's major/minor. Membership changes wait
  for a coordinated minor; removal requires a major release.
- Minor releases preserve existing interfaces. The initial OpenAPI check admits
  wholly new non-overlapping paths and schemas while preserving all existing objects and other
  settings. Existing reference targets must remain identical. External/unresolved references,
  dynamic references and scope-changing schema identifiers are rejected when
  considering an additive minor change. Other unproven changes are rejected.
  Other snapshot formats must stay unchanged until an appropriate compatibility
  analyzer is integrated. This conservative gate can reject compatible changes.
- A major release permits breaking contract changes but still requires coherent
  component versions, complete snapshots and immutable artifact identities.

Export canonical snapshots without volatile build metadata. Include HTTP request
and response schemas, authentication requirements, events, protobuf descriptors,
configuration and public library signatures that consumers depend on. Do not
omit an interface just to pass the gate. An OpenAPI-only snapshot says nothing
about an omitted event or Python import contract.

The gate validates declared snapshots and artifact metadata offline; it does not
prove that an artifact exists, that it exports the snapshot, or that runtime
behavior is compatible. Each component's CI must build the exact artifact, export
its actual contracts, run its unit/provider/consumer tests and verify artifact
provenance. Breaking behavior with an unchanged schema must still fail those tests.

## Release pipeline

1. Build and qualify each component in its owning repository. Publish its GHCR
   image under the exact version tag, such as `v1.4.2`. Keep existing signing
   and attestations in the owner pipeline. Component CI may cut the next patch
   tag on each merge. Minor, major and channel changes require explicit approval.
2. Record the proposed versions, image tags, verified digests and contracts in
   Spanopticon's candidate inventory. Keep the last accepted versions in the
   accepted inventory until admission has completed.
3. Manually run **Coordinated release policy** on Spanopticon's main branch for
   a metadata and contract comparison, or run **Admit component images in
   Spanopticon** to include the registry and runtime checks. Both read the
   accepted and candidate files at the workflow's main commit. The image
   admission workflow pulls each GHCR version tag and checks its manifest
   digest. Spanopticon records the accepted versions after admission.
4. Run the Spanopticon consumer checks on the admitted release inputs before
   bundle publication or promotion. Running TEST services continue to track
   their moving channels.

Image admission uses the repository's Actions token for GHCR reads. A
restricted package must grant that token read access. Admission fails when a
tag is unavailable or resolves to different bytes. It reads the published
images and inventories without changing tags, releases or deployments.

## Gateway image admission

The Gateway inventory starts with accepted `v0.2.0` and candidate `v0.2.1`.
It records the edge routing declaration and the resolved digest of each
published tag. Both **Admit component images in Spanopticon** and **Admit the
published Gateway image in Spanopticon** verify the Gateway runtime API. The
Gateway-only workflow takes the version tag recorded in the candidate inventory.

Spanopticon pulls the candidate by version tag and verifies the recorded
manifest digest before reading OpenAPI from the local image with networking
disabled. For a successor, it also verifies the accepted image by tag and
checks that the OpenAPI contract is preserved apart from its reported version.
When Gateway first appears in the inventory, admission validates the candidate
runtime contract. Gateway publishes its tag through its own CI.

## Render a validated bundle

```sh
RELEASE_RENDER_OUTPUT=/path/to/new-output-directory python3 scripts/render_release.py \
  --previous /path/to/accepted/release.json \
  --candidate /path/to/candidate/release.json \
  --assurance-config /path/to/assurance.json
```

The renderer rejects incompatible bundles before writing files, selects container
images by their explicit tags and copies the digest-checked contracts. Package
artifacts remain in the lock manifest but do not create deployments. The output
must not exist. The default path is `rendered-release` in the current working
directory. `--output` confirms the configured path. A final `release.json` is
written only after all files are written.
No registry login, cluster operation, image pull or deployment occurs. Add reviewed
service-specific identity, configuration, storage and network overlays before
applying; generated services do not automatically gain access to one another.

A bundle has `schema_version: 1`, a `line` (`MAJOR.MINOR`) and a nonempty
`components` object. Each component names `version`, relative `contract`, raw-file
`contract_sha256` and `artifact` (`kind`, `uri`, `sha256`). Container URIs carry an explicit tag. Historical release records can record an
OCI digest URI, which the renderer reads as provenance and maps to the component’s
version tag. `kind: package` supports non-container library artifacts;
its digest/provenance must be verified by the artifact-producing workflow.
See the synthetic [example bundles](../examples/releases/README.md).


## Component repository ownership

The initial coordinated line is **0.24.x**. Component owners retain their
package versions and control their own publication. A component never calls,
pins or imports its consumer's workflows or code. Spanopticon consumes the
component's published version-tagged image in its own admission and qualification.
Spanopticon maintains its release manifests and contract snapshots here. The
owner image pipeline publishes a version tag using its own repository format.

Package-only components publish and verify their own distribution using their
owner workflows. A coordinated bundle records package provenance and contracts
alongside its container entries. The component-image workflow verifies container
entries and compares the full bundle's contracts.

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
lock must be tracked and match its recorded digest. Candidate contracts and
local artifact bytes must match the candidate manifest. Component membership
comes from the actual candidate, with no historical fleet count.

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
that record through the existing stable-release verifier before comparing API
contracts. Test snapshots, unknown registry responses and incomplete accepted
records fail closed. A baseline wheel must also be retained as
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
is reserved for the central scheduled batch: it freshly archives this checkout,
checks its real dependency lock, and runs the consumer contract suite from the
extracted archive. Infra #922 owns registration and fixture cleanup. This proves
the template bundle consumer path, not every package owner or a live deployment.
The current source inventory is `release-inventory-2026-11-12.json`; listed
exporter paths are an audit, not qualification or a fixed expected fleet count.
The exact production release target remains an external owner decision.

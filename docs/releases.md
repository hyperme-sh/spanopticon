# Coordinated releases

Every participating repository uses the same **major/minor** version. Patch
numbers advance independently: a `1.4` bundle can contain `1.4.2` and `1.4.9`.
A coordinated minor release advances every participating component to `1.5.x`.
A breaking API change requires a new major version, including before `1.0`.
Pre-release versions are not supported by this initial stable-release gate.

GitHub `test-<commit>` prereleases are development artifact snapshots. A wheel's
embedded package version does not publish or reserve that stable version.
Keep their artifact/consumer evidence under `releases/qualification`, outside
`releases/accepted` and `releases/candidate`. Qualification does not establish
stable API compatibility or a stable release baseline.

An accepted component record requires an actual immutable, non-draft,
non-prerelease GitHub release tagged `vMAJOR.MINOR.PATCH`. Spanopticon verifies that channel, the peeled tag's source commit and the published
asset digests against GitHub, both when accepting records and when consuming a
selected baseline. Candidate-supplied booleans are not evidence. Missing records
or unavailable verification fail stable admission closed. First stable release
bootstrap remains a separate explicit release operation; development snapshots
must not be installed as a substitute baseline.

Package acceptance binds the component's artifact digest to a stable release
attachment. A container's OCI manifest digest differs from a tarball's file hash:
container acceptance instead requires `container_provenance_asset` in the accepted
provenance. That stable attachment must be covered by the live release's asset
digest and contain `schema_version: 1`, the exact `repository`, source `revision`,
component `version` and complete `artifact` object (kind, image URI and manifest
SHA-256). The guard verifies its bytes before reading those fields. Owners build, qualify and publish their images. Spanopticon resolves the published
version tag in GHCR and runs its consumer checks. Downloads use the fixed GitHub API origin and pass no API credential
to its signed release-asset CDN redirect.

A release bundle records the line, complete component membership, each component's
version, immutable artifact identity and digest-bound API snapshot. Keep private
component inventories and their snapshots in private release repositories. The
public examples contain invented components and artifact digests only.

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

1. Build, qualify and publish the component in its owning repository. Publish
   its GHCR image under the exact version tag, such as `v1.4.2`, and record the
   image manifest digest and exported contract. Keep existing signing and
   attestations in the owner pipeline.
2. Assemble the candidate bundle in Spanopticon with the published version tags,
   recorded digests and qualified contracts. Select the last accepted bundle
   independently of candidate data.
3. Spanopticon's **Admit component images in Spanopticon** workflow compares
   `releases/candidate/release.json` from the supplied reviewed candidate commit with
   `releases/accepted/release.json` from the supplied accepted commit. Keep these
   files and their contract snapshots in their respective bundle commits and
   pass the full commit IDs. The candidate must descend from the baseline. It pulls
   each image by its GHCR version tag and verifies the recorded manifest digest.
4. Run the Spanopticon consumer checks on the admitted release inputs before
   bundle publication or promotion. Running TEST services continue to track
   their moving channels.

The admission workflow reads GHCR with the repository's Actions token. Private
packages need the existing package-level read grant for Spanopticon. Admission
reports failures when a tag is missing or resolves to different bytes. It does
not change tags, publish releases or deploy resources.

## Gateway image admission

Gateway publishes its own stable GHCR version tags. Run **Admit the published
Gateway image in Spanopticon** with the published version tag. Spanopticon
checks out that Gateway tag as data and executes its own policy. The candidate
contract and digest must match a successful owner main build identified by
`source_revision`, `run_id` and `run_attempt` in
`releases/candidate/oci-source.json`. The tagged source may differ from the
qualified build only in the permitted release metadata.

For a successor, give the full accepted Gateway bundle commit. Spanopticon
checks that baseline's published provenance, verifies the candidate's exact
manifest, and compares OpenAPI from both version-tagged images with networking
disabled. First admission checks for earlier stable releases and tags before
accepting the published version tag. An immutable, non-draft release on that exact
tag can already exist.

## Render a validated bundle

```sh
python3 scripts/render_release.py \
  --previous /path/to/accepted/release.json \
  --candidate /path/to/candidate/release.json \
  --output /path/to/new-output-directory
```

The renderer rejects incompatible bundles before writing files, selects container
images by their explicit tags and copies the digest-checked contracts. Package
artifacts remain in the lock manifest but do not create deployments. The output
must not exist. A final `release.json` is written only after all files are written.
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


## Reuse the CI gate

Call `.github/workflows/release-policy.yml` from the private repository that owns
the assembled bundle. Pin the reusable workflow to its reviewed full commit SHA.
Supply `baseline-ref` as the full immutable commit of the **last accepted release**
in that repository, plus optional `baseline-manifest` and `candidate-manifest`
paths. The default paths are `releases/accepted/release.json` and
`releases/candidate/release.json`. The baseline and candidate need not have the
same path. Select the accepted commit from recorded successful release evidence,
independently of candidate input; a caller-controlled SHA alone is not acceptance.

The workflow reads only the caller repository and pinned public policy code. It
accepts no secrets, runs on hosted Ubuntu and never executes scripts from the
candidate bundle. Require its `compatibility` job together with artifact and
consumer tests as automated publication dependencies. Do not publish a release
merely because these metadata checks pass. No human approval is required by this
pipeline.

The public CI also calls this reusable workflow against the synthetic example
bundles and checks that its pinned policy code matches the reviewed source. When
changing policy code, update its immutable checkout pin in the same review; do
not leave reusable callers executing an older checker.

## Component repository ownership

The initial coordinated line is **0.24.x**. Component owners retain their
package versions and control their own publication. A component never calls,
pins or imports its consumer's workflows or code. Spanopticon consumes the
component's published version-tagged image in its own admission and qualification.

Package-only components publish and verify their own distribution using their
owner workflows. A coordinated bundle records package provenance and contracts
alongside its container entries. The component-image workflow verifies container
entries and compares the full bundle's contracts.

### Offline preparation input checks

`python3 scripts/prepare_release.py --candidate PATH/release.json
--provenance PATH/preparation.json --source-root CHECKOUT` verifies local inputs
without contacting a registry or requiring a previous stable release. It does
not call initial-publication admission or change release history. Existing
`check_release.py` and component admission retain their baseline requirements.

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

# Fleet qualification inputs

There is no admitted fleet inventory yet. The workflow reports this and skips
qualification/publication. Do not fill this gap with fixture images or fabricated
provenance. Test publication is already authorized; missing runtime inputs are
not a human approval requirement.

A reviewed PR supplies `test.json`, `compose.json` and `chart.tgz` here.
`test.json` has exactly `schema` (integer 1), `components` (the bundle's
image-tag, embedded-version and source-revision map), and `assurance` (the
existing provider configuration). Each qualification component records its
reviewed manifest digest as `image_digest`. Compose and chart assets must
implement the selected adapter contract, match every image, preserve fail-closed
behavior and contain no credentials.
Use the existing asset preparation commands when the images implement that profile;
arbitrary service images are not automatically compatible.

Offline validation uses the checkout's `fleet` directory and creates
`fleet-validation` under the runner's temporary directory or the current working
directory. Set `FLEET_VALIDATION_INPUTS` and `FLEET_VALIDATION_OUTPUT` to use other
paths for offline validation. The `--inputs` and `--output` flags confirm the
configured paths. Runtime qualification uses the checked-out fleet inventory and
the runner's fixed artifact directory.

The qualifier assigns the bundle label from the main run ID, preserving all asset
bytes and embedded versions. PRs validate structure and rendered manifests only.
Main runs require `FLEET_TEST_CREDENTIALS`, a secret JSON object mapping each
selected assurance secret name to its test-only credential. Values are written
only to a temporary directory and the task-owned Kubernetes namespace, never the
uploaded bundle. The job Docker daemon pulls the declared tags and checks their
manifest digests before loading the images into kind and creating the secrets.
Private image-pull credential integration remains separate work.

Before adding this inventory, record owner source/build provenance and dependency
qualification evidence for every image. This workflow checks immutable byte and
runtime receipt bindings; it does not independently attest image builds. Real
provider behavior, service-to-service smoke, persistent data, migration and
rollback acceptance must remain explicitly tracked. Compose health and Helm
readiness/upgrade alone do not establish those outcomes.

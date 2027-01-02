# Enterprise network genesis

Use Node 24 and a matching SociACL source release that contains the service
mapping, wallet and recovery contracts. Run `bash build.sh /path/to/typescript/ids /new/app`.
Build the image from that output and set `GENESIS_IMAGE` to its release.
The image contains the verifier and the Compose reconciler. The verifier
runs by default. The service overlay selects the reconciler. Bootstrap
tools, fixtures and private key material stay outside the image.

The operator supplies a settings file with `issuer`, `realm` and `networks`.
Each entry has a case-sensitive `name`, `source` (default `generated`) and
`recoveryMethod`. Per-network issuer and realm override the shared values.
Use an independent state directory and pin file per network and environment.
Set `GENESIS_NETWORK` to the selected name. Use a fresh directory on offline
media for `GENESIS_BACKUP`. For `offline-es384`, select a separate offline
directory in `GENESIS_RECOVERY_BACKUP`. The freeze-only policy is
`freeze-until-out-of-band-proof`.

* Generated roots write a PKCS#8 backup once. Only the recovery public JWK
  goes into genesis when offline recovery is enabled.
* For `operator`, supply `pem` and optionally `chain` paths, leaf first.
  The signing key stays with the operator.
* For `wallet`, supply an EIP-55 `address` and set `GENESIS_WALLET_SIGNER`
  to an executable that accepts the exact message bytes on stdin and prints
  its 0x-prefixed personal_sign signature. No real wallet is needed in CI.

For explicit creation run
`node /new/app/bootstrap.mjs create "$SETTINGS" "$GENESIS_STATE" "$GENESIS_PINS"`.
Keep the pin file outside the state directory. After creation disconnect
the offline directories. Back up state securely including the private
reconciler directory. For redeploy or after restoring state use
`node /new/app/bootstrap.mjs reuse "$SETTINGS" "$GENESIS_STATE" "$GENESIS_PINS"`.
This reads existing records and checks the deployment pins without signing
or generating keys. Recover missing files from backup before continuing.
After interrupted creation preserve the partial files for operator recovery.

For Compose export `GENESIS_UID=$(id -u)` and `GENESIS_GID=$(id -g)` as the state owner.
For Compose run `docker compose -f compose.yaml run --rm reconciler` with
the image, state and pin variables exported. For Helm provision the
namespace-local Secret and ConfigMap independently of the release, using
a pin file named `pins.json`. Only the reconciler mounts the Secret.

```sh
kubectl -n "$NS" create secret generic "$DELEGATE_SECRET" --from-file="$GENESIS_STATE/reconciler/delegate.pem"
kubectl -n "$NS" create configmap "$PUBLIC_CONFIG" --from-file="$GENESIS_STATE/public" --from-file="pins.json=$GENESIS_PINS"
helm upgrade --install "$RELEASE" chart -n "$NS" --set-string image="$GENESIS_IMAGE" \
  --set-string delegateSecret="$DELEGATE_SECRET" --set-string publicConfigMap="$PUBLIC_CONFIG"
```

The job checks the persisted identity on install and upgrade. Helm uninstall
leaves the externally provisioned records and Secret in place. This slice
covers creation and reuse. It does not rotate roots or register service keys.

### Service certificate state

The bundled `service-state.mjs` exports `serviceState(action, settings, paths, revocations)`.
Pass the public settings rendered by Infra, the public record directory
(`directory`), pin file (`pins`), delegate PEM path (`key`) and private state
filename (`state`). Supply `revokedKids` and `revokedDelegateIds` arrays from
the network's current revocation state. The caller owns the network lock.

Use `create` only for a fresh inventory. It writes one exclusive mode-0600
file containing certificates and base64 PKCS#8 keys in private reconciler
storage. Never mount this file into a service. Use `reuse` on redeploy.
The module verifies every service against its configured identity and
returns public certificates only. Missing or inconsistent state stops reuse.
This step does not contact Keycloak or deliver keys.

### Register verified public keys

The bundled `register.mjs` exports `registerServices(request, settings, paths, revocations)`.
Run it under the same network lock with a request function bound to the
private Keycloak origin. This function takes a method, relative path and
optional JSON body and must reject failed requests. Registration checks
discovery, revalidates the private inventory, then creates missing clients or
updates only authentication settings and merged attributes. It refuses a
different existing public key set, URL-backed keys, uploaded JWT credentials, disabled clients and browser clients.
Updates preserve the existing Authorization Services setting.
Existing clients require client-jwt with matching inline keys. Other authentication methods require a separate migration.
The disposable fixture uses an in-memory Admin API adapter. Real admin
authentication and deployment wiring are separate steps.

### Retired keys during registration

When reuse fails, the reconciler checks persisted certificates against the
pinned network at issuance solely to identify expired keys and keys listed
in the supplied key or delegate revocation state. It removes matching public
key material from managed inline Keycloak clients before reporting failure.
Other keys remain registered. Removing the last key disables that client.
A cleanup failure names affected clients and requires retry under the same
network lock. This path does not create revocations, schedule pruning, or
issue replacements. The caller must persist signed revocations first.

### Private admin transport

Call `registerPrivate(settings, paths, revocations, admin)` from `admin.mjs`
inside the deployment network under the network lock. Provide an independent
admin configuration with the private Keycloak `origin` (no trailing slash),
master-realm reconciler `clientId`, `kid`, and mounted `keyFile` in the service
key wire format. Keep this credential separate from the delegate and services.
HTTPS is required for discovery, the token exchange and all Admin API calls.
For a private CA, mount its public certificate and configure
`NODE_EXTRA_CA_CERTS` before Node starts. The certificate must cover the
configured hostname. HTTP origins are rejected before any request.

Discovery must report the pinned issuer before registration. The transport
uses a fresh short-lived ES384 assertion for each run, rejects redirects,
and keeps the resulting token in memory. CI checks the signed requests with
a disposable transport fixture. No live registration is enabled here.

### Compose service delivery

Use `compose.services.yaml` in the private Keycloak Compose project. In
addition to the genesis variables, provide these operator-owned paths.

* `SERVICE_CONFIG` contains `services.json` (rendered settings), `admin.json`
  (private origin, client ID and key ID), and `revocations.json` (current
  revoked key and delegate ID arrays).
* `RECONCILER_ADMIN_KEY` is the dedicated master-realm credential file.
* `SERVICE_PRIVATE` is one persistent mode-0700 directory per network,
  shared by every reconciler run. A file lock serializes registration
  and delivery. Use a local filesystem supporting flock.
* `SERVICE_DELIVERY` is a distinct mode-0700 directory for generated env
  files. Include only the matching `<name>.env` after that service's regular
  configuration. Pair each service key with its verified certificate's
  `KEYCLOAK_CLIENT_KEY_ID`, `KEYCLOAK_ISSUER` and `KEYCLOAK_JWKS_URL`.
  Restart replicas on rotation. Keep both directories outside build contexts and diagnostics.

Start Keycloak first. Run the one-shot service-reconciler with
`SERVICE_ACTION=create` only on first install. Subsequent runs default to
reuse, including recovery after an Admin API failure with persisted keys.
Load the consuming Compose configuration only after successful reconciliation,
since Compose reads env files before container startup. This overlay does
not automatically change existing service definitions. The isolated CI
fixture overlay exercises delivery over HTTPS with a disposable certificate.
Only the fixture server mounts its private TLS key.

See [Compose consumer startup](compose-consumers.md) to generate service dependencies and env file references.

### Optional service grants

For clients with declared `grants`, each scope maps one access-token
audience and is linked by ID only to its caller. The review pilot's single
scope and audience use the same flow. Newly scoped clients receive the basic
default scope and the service account classification. Existing clients keep
their own protocol mappers. A matching scope without the service management marker, a conflicting audience, or missing classification
stops delivery. Reconciliation removes obsolete managed links while keeping
unrelated links and shared scope definitions. An explicit empty grants list
withdraws managed assignments. Omitting grants keeps key-only registration.

### Compose renewal preparation (HM-044)

After discovery and an admin lookup, reuse runs under the network lock stage a
replacement in `SERVICE_PRIVATE/services.json.<active kid>.pending` with
mode 0600. Renewal starts 10 to 11 days before expiry, with a stable
offset of up to 24 hours from the random key ID. Repeated runs
verify the pending key, issuer, certificate and revocations before reuse.
Keep pending files with the active state and out of diagnostics and images.

Renew the service-certification delegate when the 60-day warning appears.
A delegate cannot extend a certificate past its own expiry. Compose registers both public
keys and reads them back before delivering the replacement. Recreate the
consumers and check every replica and target. On subsequent reuse, the
deployment controller can supply a JSON object as the second argument
after the entrypoint, mapping service names to the public key ID observed
on every target. Omit any service without unanimous confirmation. An
absent or stale ID preserves the overlap. Only a matching ID permits
retirement and atomic promotion of the pending record. An env file alone
does not confirm a running target. Helm uses its own delivery path.

### Helm service key delivery

After registration, the network lease holder calls the bundled
`deliverSecrets(settings, paths, revocations, namespace, kubectl, action)`
with the verified service settings, a dedicated network namespace and the
trusted absolute kubectl path. The first install uses `create`. Subsequent
runs use `reuse` and fail if a Secret is missing or no longer matches.
Delivery checks the inventory before writing, sends key material through
stdin, and never replaces conflicting Secrets. The reconciler needs get
and create access for Secrets in the network namespace.

Set `services.<name>.serviceKeySetting` in the enterprise chart to the declared
`keySetting`. Each workload references only its own `service-key-<name>`.
Alongside the key, the Secret supplies `KEYCLOAK_CLIENT_KEY_ID`,
`KEYCLOAK_ISSUER` and `KEYCLOAK_JWKS_URL` from the verified certificate,
matching Compose. Those names cannot be used as a private key setting.
Replicas share that reference. Key values stay outside Helm values and release
history. The Secrets survive uninstall. Existing profiles remain unchanged
until explicitly configured. Lease acquisition and Job startup are separate.

### Serialize Helm reconciliation

Run registration and delivery together inside
`withNetworkLease({kubectl, namespace, networkId, pod}, operation)`. Read
`networkId` from the deployment pins. All writers for that network use the
same namespace. The reconciler needs get, create and update access to
coordination.k8s.io Leases. Contention fails before the callback starts.
Retry the entire Job after contention clears.

Supply the owning Pod name and UID from the downward API so Kubernetes
can collect a held Lease on Pod deletion. Release uses the acquired
resource version on success or failure. A slow writer cannot lose its
lock merely because a timer elapsed. The disposable host fixture uses
a dedicated owner Pod in its isolated namespace. An interrupted Job may
retain its Lease until the failed Pod is deleted.

### Helm service registration

After Keycloak and storage are ready, install the separate `service-chart` release
in the workload namespace. Wait for Helm success before deploying consumers.
Build the Job image with `Dockerfile.helm` using the clean build.sh output
plus the verified target-platform kubectl binary named `kubectl`. Set `image`,
`services` (names only) and `stateClaim` (dedicated persistent volume writable
by UID/GID 1000). Keep the same inventory and namespace across releases.

Mount the verified network ConfigMap including pins.json, the delegate Secret
and a separate reconciler-admin Secret containing admin.key. The service-config
ConfigMap supplies services.json, revocations.json and admin.json in the Compose
format. For private TLS trust include ca.crt and set usePrivateCA. Restrict write
access to these inputs to the trusted operator. Never put keys in chart values.

Use action=create only for initial provisioning or recovery of a partial install
with the original inventory. Kubernetes cannot restrict Secret creation by name,
so use a dedicated namespace. Upgrade with action=reuse to remove create access
and check each existing Secret against its certified record. The hook acquires
the network Lease before contacting Keycloak and releases it after delivery.
Uninstall leaves the inventory, credentials and delivered Secrets intact.

For stateless Helm consumers set `services.<name>.replicas` to scale the
Deployment (default 1). Every replica uses the same named service Secret.
The disposable Kind lane sets `imagePullPolicy: Never` for a locally loaded
probe image. Normal workloads continue to pull on every start.

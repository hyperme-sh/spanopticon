# s3r.ch external interfaces

Spanopticon supplies s3r.ch's interfaces outside its own network. Its edge routes
each interface to the independently owned service; a service repository's
existence does not establish implementation of a particular contract.

The s3r.ch **site** is static-only (no API routes in the web bundle). Browsers use
PKCE against Spanopticon Auth and Keycloak. The **tenant overlay**
(`plane_overlay: "s3rch"`) lives in
[`FyberLabs/s3r.ch` `deploy/spanopticon/overlay.json`](https://github.com/FyberLabs/s3r.ch/blob/master/deploy/spanopticon/overlay.json).
The GunDB **bootstrap peer** for the network runs under Spanopticon in that tenant,
separate from static hosting. Enterprise Compose/Helm no longer ships a stateful
`s3rch-web` container; see `profiles/enterprise/README.md#s3rch-static-tenant`.

## Private contact lanes

The ownership chain for SociACL #71 is:

| Component | Responsibility |
| --- | --- |
| SociACL | Lane derivation and signed/sealed recipient grants; client authority checks |
| s3r.ch | Ciphertext transport adapter, client sealing/opening and sender verification |
| controlplane-edge | Public GET/POST route, anonymous source rate limits, body cap, credential stripping |
| acl-service | Opaque ciphertext append/read, atomic lane/global quotas, expiry and retry semantics |
| controlplane-db | Additive platform table/index migration |

The external URL is
`https://<spanopticon-origin>/api/v1/acl/sociacl/contact-lanes/<64-lowercase-hex-laneId>/messages`.
It uses the existing `CPEDGE_ACL_SERVICE_URL` upstream. Add the s3r.ch origin to
`CPEDGE_CORS_ORIGINS`; keep the ACL upstream private. Neither the browser nor the
lane table needs a tenant/account association. The edge strips credentials from
lane forwarding and excludes lane paths from tenant access events. Uvicorn
redacts lane access paths; infrastructure access logging must also redact them.

The database delivery must include `platform_0086_contact_lanes` before lane use.
Grant table access only to the ACL runtime role and migration owner. A missing
schema fails closed. TEST services continue to follow each service’s `latest` tag;
there is no matching-build requirement between edge, ACL and s3r.ch.

POST carries only raw `application/octet-stream` ciphertext (32–65536 bytes).
GET returns a bounded list of SHA-256 IDs and standard-base64 ciphertext. The
service caps a lane at 128 messages / 1 MiB, 30 new messages per rolling minute,
and seven-day retention. Global caps are 4096 messages / 64 MiB. Retries preserve
the original expiry. No enumeration or account lookup is exposed.

Storage cannot authenticate an arbitrary ciphertext sender. s3r.ch must verify
the recipient-issued lane grant before use, seal signed messages, and decrypt
and verify incoming signatures/current authorization before rendering. A request,
write, lookup or digest match grants nothing. First-contact request envelopes
remain a separate contract from accepted-contact lanes.

References: [SociACL #71](https://github.com/FyberLabs/SociACL/issues/71),
[database #40](https://github.com/hyperme-sh/controlplane-db/pull/40),
[ACL #70](https://github.com/hyperme-sh/acl-service/pull/70),
[edge #55](https://github.com/hyperme-sh/controlplane-edge/pull/55), and
[s3r.ch #339](https://github.com/FyberLabs/s3r.ch/pull/339).


## Public first-contact requests

The separate SociACL #70 interface uses
`https://<spanopticon-origin>/api/v1/acl/sociacl/first-contact/<64-lowercase-hex-channelId>/messages`.
It follows the same edge-to-ACL ownership chain, upstream and CORS configuration.
It requires the additive `platform_0087_first_contact` database migration and
uses its own table, global quota and edge concurrency budget. Each TEST service updates independently; a missing schema or upstream refuses requests.

POST carries 94–8192 bytes of opaque encrypted request data. GET uses the same
bounded SHA-256 ID and standard-base64 response shape as private lanes. Each
channel allows 128 messages / 1 MiB and ten new messages per rolling minute;
the separate global budget is 4096 messages / 32 MiB, with seven-day retention.
Exact retries keep the original expiry. The edge limits this interface to eight
in-flight requests, strips credentials, applies anonymous source throttling and
redacts channel paths from logs and tenant events. Infrastructure access logging
must also redact channel identifiers.

The s3r.ch adapter uses this Spanopticon URL, omits cookies and credentials,
rejects redirects and verifies ciphertext digests. Public request data does not
identify an account to storage. Clients still need authenticated fresh descriptor
discovery, current sender/history verification, replay admission and explicit
recipient acceptance. A successful append never grants a private lane. Product UI,
descriptor publication and grant-outbox delivery are separate remaining work.

References: [SociACL #70](https://github.com/FyberLabs/SociACL/issues/70),
[database #44](https://github.com/hyperme-sh/controlplane-db/pull/44),
[ACL #72](https://github.com/hyperme-sh/acl-service/pull/72),
[edge #57](https://github.com/hyperme-sh/controlplane-edge/pull/57), and
[s3r.ch #367](https://github.com/FyberLabs/s3r.ch/pull/367).

## Tenant overlay and deployment catalog

The `s3r.ch` product ships a **data-only** overlay validated by
[`deployment/product_overlay.py`](../deployment/product_overlay.py). The canonical
copy lives in
[`FyberLabs/s3r.ch:deploy/spanopticon/overlay.json`](https://github.com/FyberLabs/s3r.ch/blob/master/deploy/spanopticon/overlay.json)
(`schema_version: 1`, `tenant_version: "0.1.0"`, `product: "s3r.ch"`,
`plane_overlay: "s3rch"`, `display_name: "s3r.ch"`,
`services: ["plane", "keycloak"]`, `login.kind: "shared-issuer"` with
`microsoft`, `google`, and `github` providers and matching `siwe` plus broker
options). Operators merge that overlay with environment binding; it does not
carry tenant UUIDs, origins, or Keycloak client secrets.

Sanitized shape (fields only; hosts and IDs are examples):

```json
{
  "schema_version": 1,
  "tenant_version": "0.1.0",
  "product": "s3r.ch",
  "plane_overlay": "s3rch",
  "display_name": "s3r.ch",
  "services": ["plane", "keycloak"],
  "login": {
    "kind": "shared-issuer",
    "providers": ["microsoft", "google", "github"],
    "options": ["siwe", "microsoft", "google", "github"]
  }
}
```

The deployment **tenant catalog** (`examples/tenants/catalog.json`, rendered by
[`deployment/tenants.py`](../deployment/tenants.py)) binds a tenant UUID,
`plane_overlay: "s3rch"`, peers, and optional **portal** `login` blocks into
`realm.json` / `portal.json`. Portal login clients are already **public PKCE**
clients (`publicClient: true`, `pkce.code.challenge.method: "S256"`) with
portal-specific redirect URIs.

The operator resolves the shared-issuer overlay to the s3r.ch tenant's
`product_oidc` binding in the [Infra catalog](https://github.com/FyberLabs/infra/pull/5286).
The renderer follows `issuer_network: "hyperme.sh"` to the tenant with the
`controlplane` realm and appends `s3rch-web` to that tenant's `realm.json`.
The portal keeps its own login settings. The product gets no second realm.

The binding requires `public_client: true`, `pkce: "S256"`, the three brokers,
and the exact `callback_urls` for the catalog environment. Use `https://test.s3r.ch`
in TEST and both `https://s3r.ch` and `https://www.s3r.ch` in production.
Each origin requires `/`, `/contacts`, `/feed`, `/feed/squad`, `/forum`,
`/identity/devices`, and `/media`. Register each non-root page with and without
a trailing slash for 13 exact URLs in TEST and 26 in production. Production
declares the Plane compatibility line directly without a patch version.
Web origins contain only the matching
scheme and host. The renderer rejects `/api/identity/oauth/callback`,
double slashes, wildcards, and additional hosts.

For a full shared realm import, set `TENANT_SHARED_REALM_FILE` to the trusted
Keycloak tooling declaration `keycloak/import/controlplane-realm.json` when
running `python3 -m deployment.tenants`. The renderer takes the native public
clients and mapper declarations from that file. Broker registrations, portal
settings and browser redirects come from the operator catalog. Without that
file the renderer emits the catalog's client declarations only. Run
[`verify_realm.py`](../scripts/keycloak/verify_realm.py) in the realm bootstrap
CI lane to check imported clients, brokers, and mappers.

## Static client identity and browser-direct Spanopticon APIs

[s3r.ch #920](https://github.com/FyberLabs/s3r.ch/issues/920) makes `s3r.ch` a
**pure static client** with zero API routes. The browser calls the hosted control
plane on the Spanopticon deployment (not an `s3r.ch` API). The browser holds Gun SEA keys and session state locally; it does **not**
use a `s3r.ch`-hosted session manager, session cookie, tenant API key, or
site signing key to call Hypermesh services.

**Authentication (target contract):** the static app performs OAuth 2.0
authorization code with PKCE (`S256`) directly against Spanopticon
`auth-service` / Keycloak (shared `controlplane` realm, `s3rch-web` public
client). Access tokens are sent as `Authorization: Bearer` to Spanopticon edge
routes. Legacy `/api/identity/*` server routes on `s3r.ch` are removed; see
[s3r.ch #914](https://github.com/FyberLabs/s3r.ch/issues/914).

**Implemented in this repository today:** edge service requirements document
JWT verification via `KEYCLOAK_ISSUER` and `KEYCLOAK_JWKS_URL`
([`profiles/enterprise/service-requirements/edge.yaml`](../profiles/enterprise/service-requirements/edge.yaml)),
optional `CPEDGE_AUTH_SERVICE_URL`, and CORS origin allowlisting via
`CPEDGE_CORS_ORIGINS` on selected ACL public lanes (private contact and
first-contact sections above). Product overlay validation accepts
`shared-issuer` login declarations.

**Remaining edge / service work:** full browser-direct CORS and scope policy for
every Squad surface below (ACL graph sources, storage records, Plane forum APIs,
`payment`, `oracles`, `turn`) is owned by `controlplane-edge` and upstream
services; this repo documents URLs and expectations but does not ship gateway
route tables for all prefixes.

**Squad authority (unchanged product rules):** a Squad is a user-created forum
owned by the user's SEA public key. Wallet and IdP sign-ins resolve to the same
SEA principal through the ACL credential source. Agent workers use SEA keys and
owner-signed delegations checked through ACL; revoking a delegation invalidates
agent access. There are no per-forum or per-squad **tenant API keys** in the
browser. See
[Decision 17](https://github.com/hyperme-sh/hypermesh-docs/blob/main/decisions/2026-11-27-v0-design-locks.md#17-squad-is-user-owned)
and the [Squad design](https://github.com/hyperme-sh/hypermesh-docs/blob/main/design/squad-agent-workers.md).

**Direct service prefixes** (when the matching `CPEDGE_*_SERVICE_URL` upstream is
enabled on edge): `/auth` and auth-service APIs, `/api/v1/acl/...`,
`/api/v1/storage/...`, Plane hypermesh bot routes under `/api/v1/hypermesh/...`,
and payment / oracles / TURN routes exposed by the deployment's edge aggregation.
Requests omit cookies for cross-origin API calls, use bearer tokens from PKCE
login, and should reject redirects. Forum ownership, grants, and agent
delegations remain ACL checks independent of gateway scopes.

## Static browser collections

These are target contracts for [#242](https://github.com/hyperme-sh/spanopticon/issues/242).
The [static client](https://github.com/FyberLabs/s3r.ch/issues/932) composes calls
against the configured Spanopticon HTTPS origin. No site API, tenant key, cookie,
or fallback to a same-origin path participates. Keep an unavailable collection
disabled until its owner ships it.

[Edge](https://github.com/hyperme-sh/controlplane-edge/issues/144) verifies the
Keycloak access token (issuer, signature, validity, `typ=Bearer`, `azp` and
audience `s3rch-web`, subject, `principal`, `currentKey`), binds
`S3RCH_SPANOPTICON_TENANT_ID` and refuses caller tenant selection. Services
verify the signed user and operation scope again. Send `Authorization: Bearer`,
omit cookies and reject redirects. Permit OPTIONS preflight from
`https://test.s3r.ch` in TEST or `https://s3r.ch` and `https://www.s3r.ch` in
production for the operation's GET, HEAD, POST or PUT. Allow Authorization and
Content-Type, plus X-Media-Owner for payload uploads and If-Match and
If-None-Match for conditional record writes. Expose ETag on
record and payload responses. Keep private results uncached.

Return 401 for unauthenticated or expired tokens, 403 for scope, tenant or
authority refusal, 400/413/415/422 for invalid input, 409/412 on conflict,
429 for rate limits, and 503 when required authority is unavailable. On conflict
read fresh state before signing again. Never turn an error into an empty graph,
a missing vault or an implicit grant. Every SQL-backed operation uses a typed
[Plane contract](https://github.com/hyperme-sh/plane/issues/28) inside the
owning service. Private Plane journals stay inaccessible to browsers.

### Squad forum composition

The browser composes the [ACL graph operations](#acl-signed-graph-sources-squad)
owned by [acl-service](https://github.com/hyperme-sh/acl-service/issues/335).
The `/forums/*` names describe UI operations. There is no dedicated public
Squad handler. Replace `NEXT_PUBLIC_FORUMS_URL` project and roster suffixes with
the following calls at the configured ACL collection.

| Operation | Request | Result and authority |
| --- | --- | --- |
| client-config | Read the static deployment's public URLs and signed-in session locally | Public service locations and the signed principal only |
| roster, visor-roster, project, companion, contributors, room, meeting, authority | POST `/api/v1/acl/sociacl/statements/{scope}/snapshot` with `{evaluatedAt}` and `acl:statements:read` | Verify the returned `{fence,snapshot}`, resolve the requested forum and project only authorized rows into the view |
| create (planned) | POST `/api/v1/acl/sociacl/statements/{scope}/create` with `{evaluatedAt,forum,rows}` and `acl:statements:write` | Under an exclusive grant, submit the signed sequence-one owner rotation and matching ownership record for `{ok:true}` |
| rotation (planned) | POST `/api/v1/acl/sociacl/statements/{scope}/rotate` with `{evaluatedAt,fence,rows}` and `acl:statements:write` | Submit the next signed owner rotation and required re-signed authority rows together for `{ok:true}` |
| project update, statement, contributor, room and meeting changes | POST `/api/v1/acl/sociacl/statements/{scope}/append` with `{evaluatedAt,fence,rows}` and `acl:statements:write` | Admitted signed application rows return `{ok:true}` |
| enrollment, agent changes and companion delegations | POST `/api/v1/acl/sociacl/delegations/{scope}/snapshot` or `/append` with the same envelopes and `acl:delegations:read` or `acl:delegations:write` | Verify the delegation audience, current owner, expiry and revocation at use time |

Ordinary append only accepts statement rows in an existing scope. It cannot
create a forum or admit an `owner-rotate` row. Keep creation and rotation disabled
until [ACL #340](https://github.com/hyperme-sh/acl-service/issues/340) and
[Plane #64](https://github.com/hyperme-sh/plane/issues/64) land and Edge routes
the new operations. No client read derives permission from list
membership alone. Bot actions retain the [existing Plane checks](#plane-forum-bot-routes-squad).
See [Plane #57](https://github.com/hyperme-sh/plane/issues/57) for the private
ACL handoff. A browser cannot substitute a record write for an authorized change.

### Media objects

Gun sync and local encrypted caches come first. The public collections split
authority from recovery storage. Never send a browser bearer to a tenant's
Blob, S3 or optional IPFS endpoint.

- Route signed media commands to [ACL](https://github.com/hyperme-sh/acl-service/issues/335)
  at `/api/v1/acl/sociacl/media`. POST `/catalog`, `/read-wrap`, `/groups/*`
  and `/owner/*` with their operation-specific subject, signed command and
  resource selectors. Reads require `acl:media:read` and return authorized
  catalog entries or encrypted wraps. Writes also require `acl:media:write` and
  return the admitted command result. Verify owner, current membership,
  consent and withdrawal before releasing any bytes. [Plane #58](https://github.com/hyperme-sh/plane/issues/58)
  owns media and group metadata.
- Set `NEXT_PUBLIC_MEDIA_URL` to `/api/v1/storage` on the edge origin for
  [Storage](https://github.com/hyperme-sh/controlplane-core/issues/175) calls.
  Dispatch ACL commands separately before building the URL. POST
  `/allocations/issue` with `{object,owner,ownershipDigest,request}` for the
  allocation grant (`storage:allocations:issue`). PUT encrypted octets at
  `/media/payloads/{object}/{kind}/{digest}` with `storage:media:payload:write`
  and `X-Media-Owner` matching the signed principal for 201/204 and ETag.
  GET the same path or `/media/payloads/{object}/ciphertext` with
  `storage:media:payload:read` to retrieve octets.
  POST `/media/observe` with `{object,references}` for the observed references
  (`storage:media:observe`) or `/media/retire` with
  `{object,owner,command,request}` for retirement status (`storage:media:retire`).
- For private encrypted objects GET or HEAD `/objects/{sha256}` with
  `storage:objects:read` or PUT with `storage:objects:write`.
- For private indexes GET or PUT `/records/cache/{name}` or
  `/records/recovery/{name}` with `storage:records:read` or
  `storage:records:write`. For `/records/media/{name}` use
  `storage:media:read` or `storage:media:write`. Read opaque bytes and
  ETag. Create with `If-None-Match: *` or replace with `If-Match` and the
  prior revision. Storage scopes the namespace to the authenticated owner.
  See [Plane #59](https://github.com/hyperme-sh/plane/issues/59) for recovery metadata.

### Signed vault

Set `NEXT_PUBLIC_VAULT_URL` to [ACL's signed operation](https://github.com/hyperme-sh/acl-service/issues/337)
at `POST /api/v1/acl/sociacl/vault`. Send JSON `{op,sig,bytes}` per
[the client contract](https://github.com/FyberLabs/s3r.ch/blob/master/lib/vault-api-contract.ts).
ACL checks the active owner's signature, authorized origin, owner, vault and
object IDs, content digest, expected revision and validity window (at most
60 seconds). Bytes are base64 ciphertext for writes and null for reads.

| Action | Scope | HTTP 200 JSON |
| --- | --- | --- |
| read | `acl:vault:read` | `{bytes,revision}` or null if absent |
| getObject | `acl:vault:read` | `{bytes}` or null if absent |
| write | `acl:vault:write` | `{revision}` after conditional update |
| putObject | `acl:vault:write` | `{ok:true}` after verified upload |

Only ACL calls the protected Storage `/api/v1/storage/records/vault/{key}`
with its service credential. A browser record scope never authorizes access
to this namespace. Keys and plaintext stay with the owner.

Use fresh vaults only. ACL stages immutable ciphertext, then asks
[Plane](https://github.com/hyperme-sh/plane/blob/main/docs/features/acl-journals.md#fresh-vault-publication)
to publish the pointer under the current authority and expected revision.
A failed commit leaves any staged bytes unreachable through the signed API.
An absent pointer returns null even if Storage has a record at an older address.

The [fresh vault scenario](../scripts/test_vm_nightly/fresh-vault.mjs)
requires a disposable enrolled owner with both scopes and a new vault ID.
The browser fixture supplies `owner`, `origin`, `vaultId`, a `sign(bytes)`
callback returning the compact signature, and an authenticated
`post(path, body)` returning a Fetch Response. It checks immutable object
retries and two competing replacements followed by a read of the winner.
PR CI runs the scenario with a synthetic transport. Shared TEST activation
requires a provisioned browser fixture.

### Grant-key reads

Replace the `NEXT_PUBLIC_GRANTS_URL` fetch with local derivation from the
verified statement snapshot above (`acl:statements:read`). Given
`{principal,issuedAt}`, resolve the signing epoch from complete authenticated
history, check revocations and current read authority, and return
`{status:"ready",key}` locally. Return `{status:"denied"}` for unauthorized
or ambiguous keys and `{status:"unavailable"}` for incomplete or stale state.
A historical key alone cannot authorize new content. Plane's
`/api/v1/grants` manages privileges and never supplies SEA signing keys.

### TURN allocation

[TURN](https://github.com/hyperme-sh/turn/issues/14) accepts
`POST /api/v1/turn/allocate` with `turn:allocate` and `{"ttlSec":300}`.
The response `{iceServers,expiresAt}` is scoped to the signed-in subject
and expires within five minutes or at access token expiry, whichever is earlier.

## Public-feed CORS and SSRF boundaries

The [Edge decision](https://github.com/hyperme-sh/controlplane-edge/pull/149)
keeps all four retired feed proxies off Spanopticon's public gateway.
The static client can read published entries from the Gun peer at
`/feed-cache/snapshot.json`. Build-time HTTPS endpoints are optional and
must be cross-origin. They receive no browser authentication credentials.

| Retired route | Optional public endpoint | When absent |
| --- | --- | --- |
| `/api/ingest` | `NEXT_PUBLIC_INGEST_URL` | Use direct public reads or a chosen pull relay where available. Disable unsupported submissions. |
| `/api/feed/media` | `NEXT_PUBLIC_FEED_MEDIA_URL` | Link to originals. |
| `/api/feed/conversation` | `NEXT_PUBLIC_CONVERSATION_URL` | Keep the published item without an expanded thread. |
| `/api/live` | `NEXT_PUBLIC_LIVE_URL` | Mark live status unavailable. Let prior listings expire. |

The **Public contact verification** workflow accepts the manual
`public_lookups` option. This runs only the browser lookup job. It supplies
an empty document at each s3r.ch origin in an isolated Chrome context and
sends credential-free, bounded requests directly to the configured public
providers. It contacts no deployed s3r.ch application and uses no real wallet.
Normal PR checks do not call these providers.

The [December 25 browser check](https://github.com/hyperme-sh/spanopticon/actions/runs/51859703415)
returned readable ENS, Polygon UNS, Lens and MCP registry results for each
origin. DNS resolution failed for Farcaster and RSS3. A missing indicator or
unavailable catalog stays optional. No result grants authority. A successful
job means the check ran, including providers that reported unavailable.

## Wallet-to-OAuth linking

Browser sign-in uses Keycloak with PKCE. [Auth](https://github.com/hyperme-sh/auth-service/pull/176)
keeps pairing direct between devices. Do not configure `auth-service` as a
pairing relay, wallet-to-OAuth link store, startup linked-login broker or
keyring recovery service. A login cannot replace ACL device-transfer checks.
First enrollment and subsequent verified credential projection remain
separate. Only the authorized service subject may call
`POST /api/v1/acl/sociacl/credential-source/read`.

## GunDB bootstrap peer (network placement)

[gun-peer](https://github.com/hyperme-sh/gun-peer) owns the service image
and Worker. Spanopticon owns deployment and verification.
The optional Spanopticon [s3rch-peer overlay](../profiles/enterprise/README.md#s3rch-peer)
serves one s3r.ch tenant from the Worker behind the site's existing public
origin. Use `https://s3r.ch` or `https://www.s3r.ch` for production and
`https://test.s3r.ch` for TEST. Leave `NEXT_PUBLIC_SEED_PEER_URL` unset
for same-origin Gun discovery.

| Path | Role |
| --- | --- |
| `/gun` | Gun WebSocket bootstrap peer for sync. Use WSS and include the browser Origin. |
| `/feed-cache/snapshot.json` | GET or HEAD the public feed snapshot. |
| `/health/ready` | Internal HTTP readiness probe. |

The peer maintains Radisk files under `/data/radata`. Keep encrypted
forum media available in Gun caches for offline use. Recovery copies use
the tenant's Storage provider through the media interfaces above. The
peer holds no tenant API key and executes no SQL.
The Worker authenticates the tenant ingress. It does not identify individual
users. The peer limits incoming writes to the s3rch collections and SEA
user graphs. Application readers must still verify signed records. Every
ten seconds the peer accepts up to 4 MiB and 1,024 frames per socket and
8 MiB and 2,048 frames per Worker-authenticated address, and 32 MiB
and 8,192 frames across all sockets. The peer retains up to 4,096 visitor
budgets and reclaims disconnected entries after ten seconds.
Each frame may carry up to 2,048 fields across all batched writes. Every
field requires one finite, nonnegative Gun state timestamp in milliseconds
no more than two seconds ahead of the peer clock.
The single writer caps Radisk at 512 MiB and 8,192 files, counting staged writes and reconstructing
usage on restart. Reserve additional space for the feed snapshot. When
full the peer rejects writes while permitting reads.

The peer pulls the public Bluesky AppView what's-hot feed at startup and
every two hours. Only this fixed public source contributes to the snapshot.
At most 20 posts are mapped into the site's FeedItem format and seeded
into Gun under `s3rch/items`. The snapshot has `items`, `seededAt`,
`sourcesOk`, `sourcesTried` and `error`. An empty or failed pull leaves
the previous successful window intact. The peer restores
`/data/snapshot.json` on replacement. Until the first successful pull,
the snapshot contains no rows and `seededAt` is null. Incoming mesh writes
are untrusted and never populate this public snapshot. The peer reserves
`s3rch/meta` and all seeded `at://` items for local publication. The forum bot
and Visor reporter can publish statements under `s3rch/items` using the
canonical `stmt_p_<128 lowercase hex>_<32 lowercase hex>` identifier and
matching Gun links. Readers still verify signatures and forum authority.

[FyberLabs/s3r.ch#932](https://github.com/FyberLabs/s3r.ch/issues/932)
retires the site seed workflow. There is no HTTP seed command, inbound
seed secret or GitHub timer. Hosted public feed persistence beyond the
tenant volume stays separate under [s3r.ch#340](https://github.com/FyberLabs/s3r.ch/issues/340).

## ACL signed graph sources (Squad)

Squad reads forum ownership, grants, agent delegations and linked-login history
through three private ACL transports on the Spanopticon origin. Each is
provisioned per `(tenant UUID, authenticated service subject, scope)` binding on
the ACL owner; absent bindings return 503 and mismatched subjects return 403.

| Surface | Caller | Credential scope |
| --- | --- | --- |
| Statements | s3r.ch static client (browser; formerly server `createAclGraphSource`, scope typically `forum`) | `acl:statements:read` (snapshot), `acl:statements:write` (append, `forum-update`) |
| Delegations | s3r.ch static client (agent sessions, Squad enrollment) | `acl:delegations:read` (snapshot), `acl:delegations:write` (append) |
| Credential source | s3r.ch static client (linked SEA issuance, optional) | `acl:identity:credential-source` |

### `POST /api/v1/acl/sociacl/statements/{scope}/snapshot`

**Caller:** s3r.ch static client before forum authority refresh and bot statement
admission.

**Authentication (target):** browser `Authorization: Bearer` from PKCE login with
scopes bound per `(tenant UUID, subject, scope)` on the ACL owner. **Historical:**
server adapters used exchanged API-key bearers (`X-Api-Key` / `X-Tenant-ID`);
those routes are removed from `s3r.ch` with the static cut.

**Request:** JSON `{"evaluatedAt": <non-negative integer second>}`. Uncompressed
`application/json` only; edge buffers up to 70 000 bytes with a 1.5 s body
deadline and per-tenant concurrency (two in flight, eight global across statement
and delegation traffic).

**Response (200):** JSON with `fence` (64 lowercase hex) and `snapshot`
(`completeThrough`, `history`, `rows` for statements). `Cache-Control: private, no-store`.
Consumer binds the fence as `{evaluatedAt}.{fence}` for append and `forum-update`.

**Errors:** 403 missing binding, wrong scope, or refused admission; 409 history
conflict (fence stale); 413/415/400 malformed body; 429 rate or capacity;
503 unavailable source or timeout. Client maps 409 to a conflict that requires a
fresh snapshot at the current second.

### `POST /api/v1/acl/sociacl/statements/{scope}/append`

**Caller:** s3r.ch static client when admitting signed forum rows (for example bot
statements, Squad enrollment) after a current snapshot read.

**Request:** JSON `{"evaluatedAt", "fence", "rows"}` where `fence` is the hex
portion from the bound read, and `rows` is a bounded signed row array (at most 65
rows, 64 KiB encoded).

**Response (200):** `{"ok": true}`.

**Errors:** Same family as snapshot; 409 indicates the source changed and the
adapter returns `false` without automatic retry.

### `POST /api/v1/acl/sociacl/statements/{scope}/forum-update`

**Caller:** s3r.ch static client when a signed bot delivery must commit through
Plane inside the ACL transaction (`commitForumUpdate`).

**Request:** JSON `{"evaluatedAt", "fence", "rows", "update"}` with a structured
`update` object (`tenant`, `forumId`, `botId`, delivery fields, `statementId`,
`status`, signatures). Rows may be empty when only the guarded update is admitted.

**Response (200):** `{"ok": true}` on commit.

**Errors:** 403 means authority was refused. 409 means the update conflicted
with current state. The adapter treats transport failures as `refused` or
`conflict` without blindly retrying. See [delivery authority](#acl-coordinated-delivery-authority)
for the required Plane checks.

### Delegation snapshot and append

- `POST /api/v1/acl/sociacl/delegations/{scope}/snapshot`
- `POST /api/v1/acl/sociacl/delegations/{scope}/append`

**Caller:** s3r.ch static client for agent delegation journals and Squad agent
enrollment.

**Contract:** Same transport shape as statements. Delegation snapshots include
`audience` on the graph document in addition to `completeThrough`, `history` and
`rows`. Statement scopes do not authorize delegation operations and vice versa.

### `POST /api/v1/acl/sociacl/credential-source/read`

**Caller:** s3r.ch static client when linked identity is enabled (browser-held
config; no server env file).

**Request:** JSON `{"credential", "evaluatedAt"}` where `credential` is either
`{kind: "wallet", address}` or `{kind: "oidc", iss, tenant, sub}`.

**Response (200):** Versioned envelope with `tenant`, `source` (authority-domain
UUID), `authorityDigest`, configured `trust`, and `snapshot` containing the echoed
credential, matching `links`, `revocations` and complete `history` for enrolled
identities in that domain. `Cache-Control: private, no-store`.

**Errors:** 403 refused or missing binding; 409 credential state changed; 413 body
over 4096 bytes; 415 non-JSON; 429 busy; 503 unavailable. Consumers re-verify
trust locally and must not cache the response as standing permission to issue a
session later.

References: [acl-service statement source](https://github.com/hyperme-sh/acl-service/blob/main/docs/statement-source.md),
[acl-service credential source](https://github.com/hyperme-sh/acl-service/blob/main/docs/credential-source.md),
[s3r.ch static client cut #920](https://github.com/FyberLabs/s3r.ch/issues/920).

## Spanopticon tenant storage (Squad)

Squad uses the storage owner's PostgreSQL-backed record and replay APIs on the
same Spanopticon origin as ACL. Routes forward through `CPEDGE_STORAGE_SERVICE_URL`.

### `GET|PUT|DELETE /api/v1/storage/records/{namespace}/{name}`

**Caller:** s3r.ch static client for Squad project state, visor companion sets,
room webhooks, vault heads, and other configured record namespaces (`cache`,
`recovery`, `fixtures`, `media`, `vault`).

**Authentication (target):** browser bearer token with tenant-scoped storage
claims. Generic record writes require `storage:records:write`; reads require
`storage:records:read`. **Historical:** server adapters used exchanged API-key
bearers; those BFF routes are removed from `s3r.ch`.
Namespace-specific rules apply (`storage:media:*`, `storage:vault:*`, cache access
aliases). `X-Tenant-ID` must match the credential tenant. Bodies use
`application/octet-stream` for PUT (up to 8 MiB on named records). Conditional
`If-Match` / `If-None-Match` pass through; 412 signals `RecordConflict` to the
adapter.

**Response:** GET returns bytes with `ETag` quoted SHA-256 revision, or 404.
PUT returns 201 (create) or 204 (update) with new `ETag`. DELETE requires a
matching `If-Match` and returns 204.

**Errors:** 403 wrong scope or tenant; 404 missing record; 412 revision mismatch;
413 oversize; 503 upstream unavailable (adapter surfaces a single unavailable error).

### `POST /api/v1/storage/replays/{namespace}/{nonce}`

**Caller:** s3r.ch static client for one-time identity session challenges when
auth-service still uses storage-backed replays. The namespace is a 64-character
lowercase hex digest derived from the site origin.

**Authentication:** `storage:replays:consume` only; POST with empty body, canonical
`Content-Length: 0`, and `X-Replay-Expires-At` as Unix seconds. Other methods and
scopes are rejected at the edge before forwarding.

**Response:** 204 when the replay nonce is consumed inside the expiry window.

**Errors:** 403 non-service or wrong scope; 400 ambiguous headers or non-empty body;
405 non-POST; upstream enforces expiry and atomic rejection.

References: [edge storage routing](https://github.com/hyperme-sh/controlplane-edge/blob/main/README.md),
[s3r.ch BFF removal #915](https://github.com/FyberLabs/s3r.ch/issues/915).

## Plane forum bot routes (Squad)

Plane owns bot assignment state. The static client sends owner SEA-signed
delegations from the browser (or agent worker) to Plane through Spanopticon edge.
[Plane #347](https://github.com/hyperme-sh/plane/issues/347) tracks
implementation of this authorization contract.

### Owner-mediated forum API

| Operation | Plane path |
| --- | --- |
| Task intake | `POST /api/v1/hypermesh/bots/{botId}/forum/tasks` |
| Run control | `POST /api/v1/hypermesh/bots/{botId}/forum/control` |
| Current run control | `POST /api/v1/hypermesh/bots/{botId}/forum/control-current` |

To link their account, the signed-in Hypermesh user signs a Plane-issued
challenge with their SEA key. Plane stores the link in PostgreSQL. The owner
also signs the binding between the bot and the agent's SEA key. For every
request, Plane checks the current delegation and the signed bot binding through
ACL. Plane verifies that the bot, lease, tenant and payer belong to the linked
Hypermesh account.

Plane refuses expired, revoked, wrong-forum or wrong-bot delegations, and
refuses requests with a missing, revoked or mismatched account link. Bot
eligibility comes from the signed ACL binding. s3r.ch maintains no Plane roster.

### ACL-coordinated delivery authority

When a signed delivery uses `forum-update`, ACL validates the statement and
its write fence. Plane checks the delivery against the current assignment and
the owner's SEA-signed delegation through ACL, including the bot binding and
linked account. ACL commits only with a confirmed Plane decision for that
delivery. If Plane refuses the update, finds an assignment conflict or cannot
confirm the decision, the ACL write rolls back.

### First browser enrollment

PKCE authenticates the account. A user without SEA claims can enroll through
Spanopticon Auth. POST `/auth/sea/challenge` with the access token and an
empty object returns a challenge, account digest and nullable principal.
The browser generates and retains its keys locally. It signs the UTF-8
string `s3rch-sea-v1\n<account>\n<challenge>\n<principal>` with its SEA
signing key. POST `/auth/sea/complete` accepts only challenge, principal
and signature (base64url raw ECDSA). Auth verifies the authenticated subject
and possession before consuming the challenge through
[Plane #65](https://github.com/hyperme-sh/plane/pull/65). A different key
cannot replace an existing identity. The TEST browser runs
`scripts/test_vm_nightly/sea-first-login.mjs` for two independent fresh
accounts. The signed-in UI and exact return path are also required.

For a focused owner registration check, Infra supplies one disposable TEST
actor on stdin to `scripts/test_vm_nightly/squad-owner.mjs` with Playwright
installed. The scenario starts on `/feed/squad`, requires the exact PKCE
callback and first enrollment, then checks that the fresh owner sees the empty
Squad board with the matching signer unlocked. It verifies the same served
revision before and after and logs only the revision, stages and HTTP statuses.
Infra retires the actor on success or failure. This check creates no Squad.

The separate `--create-and-read` case requires the client to create a Squad
from that fresh session and expose **Refresh roster**. The browser must make
a new snapshot request for the same scope. The check compares the returned
owner rotation and ownership row with the signed creation records, checks
snapshot time and fence, and requires the named Squad and its Owner entry in
the Squad roster region. No identity, statement, signature or fence goes into
the report. A 403 adds a fixed refusal stage when recognized. A repeated token
exchange is marked without reading token contents. Use a disposable TEST grant and retire its scope through the owner
fixture lifecycle. Enable only after the ACL and Edge creation contracts land.

Production browser verification uses four separate, temporary Keycloak users.
The owner supplies them over stdin to `scripts/test_vm_nightly/production-sea.mjs`.
A fresh context checks each exact forum callback on the apex and www hosts,
the S256 exchange, a previously empty account binding, matching signing proof
and the final signed-in screen. The owner retires the accounts even on failure.
The TEST driver retains its TEST endpoint.

The VPN integration workflow admits the production owner only on one reviewed
scheduler occurrence matching scripts/test_vm_nightly/production-occurrence.txt.
The default disabled sentinel cannot match. Never dispatch it manually. The
production environment requires a dedicated ephemeral Keycloak owner runner
with the private mount and isolated browser described in FyberLabs/infra
docs/s3rch-production-enrollment.md. Keep the gate disabled until owner review.

### TEST VM parity spec

The [contract sequence](https://github.com/hyperme-sh/docs/blob/main/architecture/delivery-shapes.md)
uses scripts/test_vm_nightly/static-parity.mjs with two enrolled fixture principals,
a private webhook sender, capture-only social transports and synthetic access.
The Infra TEST PKCE job calls the headless driver for the fixed fixture-parity room.
The parent provisions only the disposable enrolled member, requests a signed duplicate
inside Events and clears the membership on exit. Browser tokens stay in the app. The driver logs fixed steps and known TEST operation names with HTTP status codes, excluding response bodies and query strings.
No provider accounts, payment instruments or live posts belong in this suite.

The signed-in TEST owner selects **Check sample attestation**. Edge binds the
tenant for `POST /api/v1/oracles/v0/attest` with `oracles:attest`. The driver
requires the mock public observation for `s3rch-test-sample`, compares its
digest to the SHA-256 of that UTF-8 literal and waits for visible confirmation.
The [Oracles contract](https://github.com/hyperme-sh/oracles/blob/main/docs/features/browser-attestation.md)
keeps the observation stateless.

The same static parity job opens a separate browser context for
[issuer SIWE](https://github.com/hyperme-sh/controlplane-keycloak/issues/102).
The user chooses **Sign in with your account** and then **Sign in with Ethereum**
at the TEST issuer. The driver creates a disposable Ethereum account in memory.
Its wallet accepts one personal signature for the issuer's two-minute sign-in
message. No network provider, funded account or persistent wallet is needed.

The browser completes normal SEA enrollment. The static client checks the
refreshed token's principal and current key against the newly enrolled key.
The driver requires a second successful sample observation in this wallet
session. The initial enrollment token alone lacks the mapped API scope.

The TEST-only Squad owner driver accepts `--delegate` to extend creation and
roster readback with Agent access. In the same browser session the fresh
owner approves a disposable public key, reads the signed grant back from
the same journal and revokes it. Only fixed stage names and statuses are
reported. Plane task execution and desktop qualification remain separate.

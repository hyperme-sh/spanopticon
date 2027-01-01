# TEST startup consumer coverage

Spanopticon owns the `startup-consumers` job in
[`.github/workflows/startup-nightly.yml`](../.github/workflows/startup-nightly.yml).
The VPN scheduler starts the full suite on main at 06:11 UTC. A separate
manual dispatch runs the same three TEST jobs against the existing synthetic
fixtures. Both paths use the restricted TEST runner group.

## Run the full startup suite on demand

In GitHub Actions, select **Startup nightly** on **main**, check **full_test**,
leave **gateway_only** off and **scheduler_occurrence** empty, then run the workflow.
The equivalent command is:

```bash
gh workflow run startup-nightly.yml -R hyperme-sh/spanopticon --ref main -f full_test=true
```

The run appears as `external:full-test`. Check startup identity, startup
consumers and the Portal Keycloak browser job. GitHub **Re-run jobs** works
on this manual run. Failures stay visible on the run and do not file a
scheduled failure issue. A manual dispatch does not cancel a running nightly.

The consumers need both live Gateway leases. Outside the automatic grant
hour, if the leases are missing, use the existing Infra preparation described
under **On-demand TEST Gateway qualification** below. Wait for both leases
to become active before running the full suite. The suite never creates
leases or substitutes a model when a catalog is missing.

## Scheduled runs

A scheduled occurrence belongs to the VPN scheduler actor, the original
run attempt and its 15-minute window. To repeat the checks later, start a
fresh full TEST run without copying the occurrence ID.

All three scheduler workflows require the repository Actions variable
`EXTERNAL_CI_ACTOR_ID` to match the numeric GitHub user ID of
`infra-action-scheduler[bot]`. An empty value blocks scheduler authorization.
Both startup jobs set `TMPDIR` to a job-private tmpfs directory in the fixture staging and
execution steps. GitHub cannot resolve that context in job-level `env`.

Both owner jobs prepare the Keycloak command before Azure login. The
[Keycloak release](../keycloak/tooling_source.json) imports the startup
contract from controlplane-identity v0.16.1. Stage the package initializer and
startup module beside the job-local command and check its CLI imports with
site packages disabled. When updating Keycloak, check the dependency against
its pyproject.toml. An import failure stops the fetch step before owner writes.

Before `python3 -m startup.consumer_nightly`, the workflow runs
`python3 -m scripts.startup_nightly.stage_fixtures`, which reads Infra's TEST declaration
from the environment variable STARTUP_TEST_FIXTURES. Azure OIDC grants
read access to named startup secrets only. The version 2 observer exchanges
its scoped client secret for a short-lived token. Each job stages only its
own files in a private runner directory and removes them on exit.
The private fixture extends the existing owner fixture with four
HTTPS service roots (`marketplace`, `keys`, `plane`, `gateway`), one declared
organization, a distinct negative tenant, existing listing/key/lease IDs, the key
prefix, its active catalog ID and a foreign catalog ID. The declared mapping must
include both an enabled and a disabled platform-admin scope, so cross-grant
leakage cannot pass merely because every expected grant is enabled. A separate existing API
key and a verified second broker login with the same email are required. Each job obtains fresh broker tokens with PKCE and OTP. Owner prep must
create the active consumer records before the scheduled jobs run.
There is no resource creation, lease purchase, provider
provisioning, policy repair or shared-data reset in this harness.

| Case | Assertion |
|---|---|
| concurrent-restart | Two separate startup command processes share the real checkpoint lock, recheck owners and return the same person and complete checkpoint. |
| same-email-refusal | The second signed login passes Auth `/me`, has the same email and a distinct immutable identity, but receives the exact startup-identity refusal; the configured binding stays unchanged. |
| independent-grant-boundaries | ACL enforces each configured platform boolean and each explicit organization role; unrelated objects are denied. Keycloak's actual realm-management client role matches only its independent boolean. Auth grants no application permissions. |
| api-key-organization-isolation | The declared active renter key belongs to the selected tenant/organization, is absent from the other declared organization sessions and is refused under a foreign tenant header. |
| marketplace-person-scope | The existing listing has the declared ID, tenant and reconciled seller person; a foreign tenant header is refused. |
| plane-person-scope | Checkout resolves the reconciled renter; the existing lease matches person, organization and catalog, and foreign tenant selection is refused. |
| gateway-key-scope | Key-scope enforcement is enabled; the existing key sees its declared active catalog but not the foreign catalog, and cannot override its tenant. A separate active control key must see the foreign model, exclude the renter model and receive HTTP 403 on the renter tenant. The renter key must also receive HTTP 403 on the active control tenant. |

After a valid model list, Gateway tenant denial runs even when the list is
empty. The nightly reports a missing selected catalog, a visible foreign
catalog and a failed tenant denial separately. Any of these fails the case.
An empty list cannot qualify catalog isolation.

Missing private inputs or owner readiness block dependent cases. Once the shared
context is available, cases run independently, so one failure does not hide other
outcomes. JUnit preserves passed, failed and blocked results separately. Diagnostic
output never contains credentials, service bodies or private identity fields.

These checks establish consumer identity and scope behavior. They do not certify physical hardware, publish a release or activate TEST.
Strix Halo mapping remains deferred.

## Portal TEST browser

The identity job reports the last fixed owner or phase on failure. Consumer
staging checks target metadata before requesting broker or observer tokens.

The independent `portal-keycloak-browser` job in `startup-nightly.yml` uses
the same VPN scheduler authorization and restricted TEST runner as the startup
lane. It needs Chromium system libraries on the runner. It installs Playwright
and a headless browser in a temporary environment for this job.

The independent Portal job uses the declared TEST operator subject and reads
only the operator password and OTP seed from Key Vault via Azure OIDC.
It keeps the startup-nightly-oidc-v1 checks in memory. No separate GitHub
login fixture is needed.

A fresh context visits Portal /login, checks the Keycloak S256 handoff and
selects the hidden TEST provider with `kc_idp_hint=startup-nightly` while
preserving Portal’s query. It follows the upstream redirect, submits the
operator form and completes broker OTP. Both authorization returns must carry
a code. The TEST Portal redirects the requested `/dashboard` to
[`/dashboard/hypermesh`](https://github.com/hyperme-sh/controlplane-portal/blob/main/src/lib/hypermesh-navigation.ts).
Wait for that page and verify the session matches the declared subject. Sign-out must
clear the Portal session and a silent Keycloak request must return login_required.
The log identifies the first failing stage without URLs, page contents or traces.
A readiness or handoff failure does not establish a callback failure.

## Disposable TEST records

After scheduler authorization and owner mapping validation, staging reads
the renter credential and its public target fields in one Key Vault response.
Infra publishes each field under a `startup_` tag on that credential version.
Explicit fixture targets must agree with any published metadata. Missing or
inconsistent identifiers fail staging. The existing owner and Gateway checks
still verify real records, scoped catalog visibility and foreign isolation.

## Gateway control

The scheduler stages the independent TEST control credential from
`test-fixture-startup-gateway-control-key` in its private memory-backed
directory. Identity-only runs never read this key. A missing control blocks
Gateway qualification while preserving the other consumer checks. The
existing inactive tenant remains a separate negative case. A successful
catalog visibility check alone does not establish inference.


After both scoped model lists and all isolation checks pass, the scheduled
Gateway case sends one non-streaming chat request per tenant using that
tenant's key and catalog. It uses the existing TEST delegation without
creating a lease or making a purchase. Each response must have nonempty
assistant text and positive prompt and completion counts consistent with
the total. Failures identify the renter or control stage without logging
prompts, replies or credentials. Once isolation passes, both scheduled and
on-demand checks attempt each completion independently. A failed renter
request still allows the control check to run. Either failure fails the suite.
The log includes each outcome and the HTTP status for non-200 responses.

### On-demand TEST Gateway qualification

After Plane #224 deploys, dispatch Infra's **Observe TEST startup host capacity**
on main with `prepare_gateway=true` before minute 50 UTC. In the same hour,
dispatch **Startup nightly** on Spanopticon main with `gateway_only=true`
and leave `scheduler_occurrence` empty. This runs only the Gateway job in a
separate concurrency group. The VPN scheduler supplies its occurrence as
usual and all scheduled jobs still require scheduler authorization.

The workflow reads only the existing renter and control keys. It allows six
minutes for AGX64-1 and J4012-1 to appear and stops on a crossed catalog or
unexpected response. Both listings and tenant denials must pass before either
inference request. If a catalog stays pending, inspect Infra inventory for
occupancy, holds or missing certification. Leave paid work in place and try
again when both devices are free. Plane handles hourly expiry independently.

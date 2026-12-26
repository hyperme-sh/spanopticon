# Scheduled startup consumer coverage

Spanopticon owns the `startup-consumers` job in
[`.github/workflows/startup-nightly.yml`](../.github/workflows/startup-nightly.yml).
It runs on `main` only after an authorized VPN scheduler `workflow_dispatch` from
**FyberLabs/infra** (this repository forbids `on.schedule`; see
`scripts/check_workflow_triggers.py`). Do not dispatch that workflow manually from
an agent session. Local tests in `tests/test_startup_consumer_contract.py` are
protocol unit vectors with in-memory responses; they do not contact services.

All three scheduler workflows require the repository Actions variable
`EXTERNAL_CI_ACTOR_ID` to match the numeric GitHub user ID of
`infra-action-scheduler[bot]`. An empty value blocks dispatch authorization.
Both startup jobs set `TMPDIR` to `runner.temp` in the fixture staging and
execution steps. GitHub cannot resolve that context in job-level `env`.

Before `python3 -m startup.consumer_nightly`, the workflow runs
`python3 -m scripts.startup_nightly.stage_fixtures`, which materializes private
bundles from the `test` GitHub Environment into
`$TMPDIR/startup-owner-fixture` (`fixture.json`, `consumers.json`, and referenced
credential files). The private fixture extends the existing owner fixture with four
HTTPS service roots (`marketplace`, `keys`, `plane`, `gateway`), one declared
organization, a distinct negative tenant, existing listing/key/lease IDs, the key
prefix, its active catalog ID and a foreign catalog ID. The declared mapping must
include both an enabled and a disabled platform-admin scope, so cross-grant
leakage cannot pass merely because every expected grant is enabled. A separate existing API
key and a verified second broker login with the same email are required. Fixture
bundles are supplied via environment secrets at run time; staging removes only
run-owned files under the temp directory. There is no resource creation, lease purchase, provider
provisioning, policy repair or shared-data reset in this harness.

| Case | Assertion |
|---|---|
| concurrent-restart | Two separate startup command processes share the real checkpoint lock, recheck owners and return the same person and complete checkpoint. |
| same-email-refusal | The second signed login passes Auth `/me`, has the same email and a distinct immutable identity, but receives the exact startup-identity refusal; the configured binding stays unchanged. |
| independent-grant-boundaries | ACL enforces each configured platform boolean and each explicit organization role; unrelated objects are denied. Keycloak's actual realm-management client role matches only its independent boolean. Auth grants no application permissions. |
| api-key-organization-isolation | The declared active renter key belongs to the selected tenant/organization, is absent from the other declared organization sessions and is refused under a foreign tenant header. |
| marketplace-person-scope | The existing listing has the declared ID, tenant and reconciled seller person; a foreign tenant header is refused. |
| plane-person-scope | Checkout resolves the reconciled renter; the existing lease matches person, organization and catalog, and foreign tenant selection is refused. |
| gateway-key-scope | Key-scope enforcement is enabled; the existing key sees its declared active catalog but not the foreign catalog, and cannot override its tenant. |

Missing private inputs or owner readiness block dependent cases. Once the shared
context is available, cases run independently, so one failure does not hide other
outcomes. JUnit preserves passed, failed and blocked results separately. Diagnostic
output never contains credentials, service bodies or private identity fields.

These checks establish consumer identity and scope behavior. They do not perform
model inference, qualify a physical host, publish a release or activate TEST.
Strix Halo mapping remains deferred.

## Portal TEST browser

The independent `portal-keycloak-browser` job in `startup-nightly.yml` uses
the same VPN scheduler authorization and restricted TEST runner as the startup
lane. It needs Chromium system libraries on the runner. It installs Playwright
and a headless browser in a temporary environment for this job.

The TEST environment supplies the existing `NIGHTLY_STARTUP_PORTAL_FIXTURE_JSON`
only to the browser step. It expects version 1, the TEST Portal and API origins,
`expected.broker_subject` and `login.driver` set to `startup-nightly-oidc-v1`.
The synthetic operator credentials in `login.credentials` include username,
password and the hexadecimal OTP seed. Missing or invalid inputs fail at
`fixture`. No administrator session or alternate identity is used.

A fresh context visits Portal /login, checks the Keycloak S256 handoff and
startup-nightly provider link, follows the upstream redirect, submits the
operator form and completes broker OTP. Both authorization returns must carry
a code. The dashboard session must match the declared subject. Sign-out must
clear the Portal session and a silent Keycloak request must return login_required.
The log identifies the first failing stage without URLs, page contents or traces.
A readiness or provider-link failure does not establish a callback failure.

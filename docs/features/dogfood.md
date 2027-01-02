# Hosted journey checks

The lease journey takes a run-scoped adapter. Prepare reserves local tracking
before signup. Cleanup reconciles only this run's resources, including an
interrupted PaymentIntent, and must throw on failure. Adapters supply normalized
usage units and an independently calculated expected amount in currency minor
units. They keep prompts, responses, browser sessions and payment details out
of reports. Each journey runs even if another failed.

PR CI uses fixtures. Live Portal, catalog, Stripe Connect, Gateway and accounting
adapters and the disposable Squad desktop are pending. The scheduled TEST VM
workflow has not been switched to this runner. No production dispatch.

The Squad adapter owns a disposable desktop and one browser page. It tracks
the created delegation before submitting it so cleanup can reconcile a lost
response. Only this run's delegation may be revoked. The journey checks the
admitted forum, bot and delegation and waits for the activity suffix from
the status control. The adapter must drive the actual matching Zenity dialog
and fail on refusal. Fixture coverage does not exercise the desktop.

## Model checkout

The renter accepts Plane marketplace states `selling` and `n/a` (default).
Both require the selected enrolled lab host to be online and certified for
the requested model. Paused, draining and off hosts remain unavailable.

The hosted lease adapter reports `model-checkout` before submitting an offer.
It requires the USD model review action and selects only the certified match
for the requested host. Hardware-only and quota pages fail this step before
any lease request or payment. Cleanup still runs for the fresh renter.
After Plane returns the selected host and model, the adapter tracks the offer
for cleanup before checking the terms. Only a one-hour loaded model offer
with pending USD billing and no self-use can proceed to card review.

## Draft TEST runner contract

The planned VPN-authorized nightly jobs need independent sessions. Each needs a
temporary home. Squad also gets Xvfb and a private D-Bus session with English
Zenity, python3-pyatspi and the Visor TEST extension with its native host at
/opt/spanopticon/test-journeys/owner.py. No operator display is
used. The runner maps the selected non-secret JSON variable to `JOURNEY_CONFIG`
before starting the corresponding suite. Each required field is a nonempty string.

* Lease maps `TEST_LEASE_JOURNEY` to `JOURNEY_CONFIG`. Supply `portal`, `plane`,
  `payment`, `target.hostId`, `target.model`, `address.line1`, `address.city`,
  `address.state` and `address.postal_code`. The quote total includes the
  platform fee and sales tax in addition to the lease amount.
* Squad maps `TEST_SQUAD_JOURNEY` to `JOURNEY_CONFIG`. Supply `api` for the
  task endpoint origin. The session provider supplies the fresh actors.

Validation runs before loading the provider and reports field names without values.

The proposed runner modules /opt/spanopticon/test-journeys/{lease,squad}.mjs
are **not provisioned**. Missing modules fail prepare or desktop before any
write. Issue #317 tracks provisioning and scheduled execution.
Their open(config) functions must return isolated sessions and unwind any
partial setup on error. Do not pass credentials via workflow variables.

* Lease needs fresh renter creation, session readback and retirement, scoped Plane and
  Gateway clients, enrollment readback, run-owned checkout reconciliation,
  and independent usage and charge records. See leaseRun in hosted-lease.mjs.
  After completion the renter reads GET /api/v1/hypermesh/leases/{id}/payment.
  The ended USD model lease must still show paid for the original tenant,
  renter, host, catalog and billing record before usage and charge comparison.
  The lab model must support USD card checkout. A hardware-only reservation,
  quota reservation or startup grant cannot satisfy this check.
* Squad needs a fresh actor and extension-enabled persistent browser context in the private
  profile, a fresh Visor identity, an active assignment, an
  authenticated assignment grant and interrupted approval reconciliation.
  See desktop in hosted-squad.mjs. prepareAgent must register cleanup before
  approval. Reconcile by the fresh forum and agent on ambiguous responses.
  The static site needs to expose enrollment for that same forum.

## Owner account link

The focused `--delegate` check and hosted desktop use the same Agent access
button. Before approval, the browser must submit the issued Plane challenge
with the roster owner's SEA key and a signature, receive a versioned link ID
and show the success notice. Only the stage and HTTP status belong in logs.
The focused check uses a temporary agent key. Visor enrollment, task admission
and status still require the hosted session provider.

For an account-link HTTP 403, the focused job reports a fixed reason when
Plane recognizes the refusal. Check the issuer claims for `plane-browser`,
the disposable owner's active membership and ban state for
`plane-test-membership`, and the tenant selection for `plane-membership`.
Unrecognized details stay private and appear as `unclassified`.
The driver distinguishes JSON `detail` and `error` responses, empty bodies,
unavailable bodies and non-JSON replies. It reports only whether the Plane
revision header is present. Its absence cannot identify the refusing service.

## Lease response

The paid lease checks the same chat completion and assistant role as the
startup Gateway probe. It also requires the leased model and a nonblank
response ID for the usage lookup. An echoed user message cannot count as
inference. Only completions with consistent token totals reach accounting.

## Static Squad controls

The desktop and focused browser share the ACL approval and revocation steps.
The desktop obtains the delegation ID from the signed append and checks the
same grant on revocation. It pauses and resumes the disposable assignment
from the task form, checking that both Plane responses identify the original task,
session and assignment. The approved Visor status read must then show the
same activity, running intent and queued, delivered or completed status.
The provider must still supply the owner-bound execution device, agent and
assignment. A temporary ACL key alone cannot qualify a Visor task.

## Hosted renter session

The lease runner opens a private Playwright context for the renter. Its
createFreshRenter method returns accountSubject and tenantId from the new
fixture. For an identity provider signup it also returns signupComplete
set to true after saving registration in that same TEST Portal page.
The runner then verifies the signed-in account and switches tenants without
a second password login. Local login fixtures instead supply username and
password. Register cleanup before creating
the account. cleanupRenter retires that fixture and closes the context even
when sign-in or checkout fails. Keep the host owner in a separate context.

After Portal login, renter-session.mjs compares the Portal account subject
with the fixture and calls Auth switch-tenant on the TEST API. Plane reads
and lease completion use the resulting tenant session. Renewal checks the
subject again. Session responses stay out of the journey report.

The scheduled lane still needs the runner owner to provide fresh payer
creation, retirement, lab admission, Gateway and accounting access. The
shared primary payer cannot stand in for a fresh renter.

## Sandbox USD Connect

The hosted card journey expects collectSandboxTransfer(lease) on the
runner owner before creating a renter. After lease completion the Payment
owner uses payment_service.transfer_owner_collect to read the original
sandbox journal, charge and transfer for that tenant and billing record.
The owner handles settlement delay and keeps the full collection private.
Return only source, schema_version, native_charge, connect_transfer and
connect_dispatch.source_recheck fields needed by sandbox-connect.mjs.
Never send provider keys to the browser or print the collection.

The sandbox-usd-connect step checks the original USD charge, host share,
recipient and lease scope. Missing, live, refunded or reversed results
fail this full-delivery case. This readback never sends another transfer.
Readiness alone cannot satisfy the check. Token budget and time quota
confirmation remain independent of this card journey.

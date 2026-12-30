# TEST customer billing history

The hourly integration and TEST VM nightly jobs run `payment-history` through
the [Infra TEST probe](https://github.com/FyberLabs/infra/pull/5434). Deploy
the guest update first. The TEST Compose renderer supplies a dedicated
credential to [Payment](https://github.com/hyperme-sh/payment-service/pull/310)
and [Plane](https://github.com/hyperme-sh/plane/pull/108) from the binding
in Infra config/test-fixtures.json.

The probe checks anonymous denial at Payment (401) and Plane (403). It runs
the installed Payment client against Plane over HTTPS for the existing primary
payer and requires 404 for a missing record. No customer session is minted.
No payment, customer or billing row is created.

- `empty-list` means the authenticated list returned no records. Positive
  detail and cross-customer denial remain unverified.
- `detail-and-isolation` means the first record was read back by ID and
  the other payer received 404 for that same ID.

The scheduler receives only the coverage result. Unavailable services,
missing credentials and malformed results fail the suite. See the
[shared payments guide](https://github.com/hyperme-sh/docs/blob/main/public-bundle/payments.md).

## Internal usage

After the history check, both schedules run the fixed `payment-usage` command.
The [TEST catalog](https://github.com/FyberLabs/infra/pull/5439) declares one
zero-value commitment for the existing payer. The installed Payment client
records one internal unit twice with the same identifier. [Plane](https://github.com/hyperme-sh/plane/pull/116)
must return the same record, refuse a changed quantity and hide the parent
and resulting record from the other payer. History must show the usage to
its owner. Only this check writes a record. It reuses it on later runs
and never calls a provider. The scheduler expects `replay-and-isolation`
coverage and receives no customer fields or service credentials.

## Lease payment evidence

Both schedules require the fixed payment-lease probe to return lease-access-verified.
It checks anonymous denial and a scoped owner miss through Payment and Plane
using the existing TEST commitment UUID as a non-lease. This checks access
and routing only. Positive allocation and conflict coverage runs in Plane CI.

## Invoice entitlement

Both schedules require payment-invoice to report invoice-ineligible-verified.
Payment must reject an anonymous caller and return eligible false with a null
user ID for the existing TEST commitment under the User credential. This
checks a negative decision without creating invoices or granting access.

## Payment obligations

Both schedules require payment-obligations to return obligations-read-verified.
The probe checks anonymous denial and an authenticated list for the existing
TEST tenant. Empty lists are valid. Positive money projections and isolation
are checked in Plane PostgreSQL CI. No transfer or new fixture is required.

## Private bank journal

Both schedules require payment-bank-journal to report bank-journal-miss-verified.
Payment must reject an anonymous caller and return a scoped miss for the existing
TEST commitment. Plane CI checks the positive projection. The probe does not
create a payout, expose journal data to the scheduler or contact a provider.

## Private refund journal

Both schedules require payment-refund-journal to report refund-journal-miss-verified.
The probe verifies anonymous denial and an authenticated scoped miss using
the declared TEST commitment. It does not initiate refunds or expose journal data.

## Private transfer journal

Both TEST schedules require payment-transfer-journal to report
transfer-journal-miss-verified. Payment checks owner denial and the scoped
miss for the existing non-lease commitment without initiating a transfer.

## Private deposit capture journal

Both TEST schedules require payment-capture-journal to return
capture-journal-miss-verified for anonymous denial and an authenticated
non-lease miss. The check uses the existing commitment and makes no charge.

## Shared TEST Compose access
The hourly and nightly suites each open an independent restricted SSH session before the first
check. The TEST guest acknowledges shared Compose access after any current
rollout finishes. Keep this session open across all checks, including HTTP.
A lost session invalidates the result. Deploy the Infra guest command
`integration-lock` before enabling this runner.

## Host payouts

Both TEST schedules require payment-payouts to return payouts-read-verified.
Payment checks that an anonymous request is denied and reads one page from
Plane for the existing primary TEST organization. This does not simulate a
signed-in host manager or create payouts. No payout data leaves the guest.

## USD lease status

Set USER_AUTHORITY_URL on Payment to the HTTPS User origin for current
billing authority. Both schedules require the payment-usd-status probe
to report usd-status-miss-verified after anonymous denial and a scoped
lookup of the existing non-lease commitment. This does not exercise a
signed-in checkout, create an attempt or contact a provider.

### Obligation payout methods

Payment asks Plane to identify the payout method for each obligation.
For USD, the wallet and token amount must both be null. For USDC, the
wallet must be present and the token amount must equal 10,000 atoms per
net cent. The guest returns only `obligations-read-verified` on success.
An empty list confirms that the tenant can read the list and that anonymous
requests are denied. PostgreSQL CI covers populated USD and USDC rows and
refunds.

### Separate USD and USDC reads

The payment-obligation-rails check requests each payout method separately.
Each request must reject anonymous access and return a tenant list to the
owner. The result distinguishes two empty lists, USD rows only, USDC rows
only and rows for both methods. It never prints payment details or creates
obligations. The combined payment-obligations check still runs independently.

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

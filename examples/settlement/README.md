# Bring your own settlement processor

Run this adapter as a separate process owned by your network. The public
`contract.py` reference implements `SettlementPort.settle` and the existing
`controlplane.settlement.intent.v1` wire contract using only Python's standard
library. It does not require a private package, registry credential, or provider
account. Existing billing consumers communicate with it over HTTP.
Submit a signed intent containing wallet, atomic integer amount, asset, network,
and idempotency key. The result has status `accepted`, `refused`, or `pending`
and an opaque `processor_reference`. A pending result is not delivery or payment
confirmation. Never infer status from the reference string.

`Adapter` checks signer authority before invoking the processor. Supply a verifier
that checks the canonical intent signature and the signer's authority over the
wallet. `Processor` is the interface for your own rail. Persist its idempotency
binding before effects; retries after a crash must recover the same operation.
The example verifies Ed25519 signatures with public keys bound to the exact
`(signer, wallet)` pair. The signed bytes and the opaque signature field in
`controlplane.settlement.intent.v1` are unchanged. The process-local
`TestProcessor` is used by unit tests.

The HTTP adapter requires `SETTLEMENT_TEST_DATABASE_URL`, a PostgreSQL connection
string for its own database. Run `python -m examples.settlement.durable` with
that environment variable to create the schema before serving. Compose starts
PostgreSQL and runs this migration before starting the adapter. The ledger
accepts asset `TEST` on network `local` and commits the simulated operation
and signer/idempotency binding in one transaction. A retry after restart gets
the original result. A change to the signed payload returns HTTP 409, and
verification runs before every lookup.

The local ledger is the entire simulated effect. It does **not** demonstrate
exactly-once payment on an external rail. A real processor must reconcile ambiguous
network responses using that rail's durable operation identity before retrying.
An `accepted` TEST receipt confirms only a local ledger entry, never a transfer.

CI verifies authority rejection, concurrent writes, and replay after a restart
against disposable PostgreSQL. This is a standalone example for the planned
crypto SDK and is excluded from base bundles.

## Run the public sample

Install the host signing dependency using the sample's hashed lock, then run
the sample command from the repository root:

```sh
python3 -m pip install --require-hashes -r examples/settlement/requirements.lock
SETTLEMENT_SAMPLE_OUTPUT=/tmp/settlement-sample.json python3 -m examples.settlement.check_sample
```

The output defaults to `settlement-sample.json` in the working directory. Use
`--output` to confirm the configured path. The report is created with owner-only
permissions and the destination must be fresh.

The sample starts Compose on an ephemeral loopback port with a temporary TEST
signer and PostgreSQL password. It removes the containers afterward and keeps
the named PostgreSQL volume. Preserve the database credentials for a deployment
whose state must survive Compose teardown.

For your own Compose project, set `SETTLEMENT_TEST_POSTGRES_PASSWORD` to a
URL-safe password and point `SETTLEMENT_TEST_PUBLIC_KEYS_FILE` at a JSON list
of `{ "signer": "...", "wallet": "...", "public_key_hex": "..." }` entries.
Each key is a 32-byte raw Ed25519 public key encoded as hexadecimal. Keep the
private signing key with the signer. Make the public key file readable by
container UID 10001. Run `docker compose -f examples/settlement/compose.yaml
up --build --wait` to listen at `http://127.0.0.1:18081` by default.

Consume authenticated `hypermesh.lease.outcome.v1` envelopes using the registered
schema and tenant scope. Apply your own settlement policy; the outcome is a fact,
not an instruction granting authority over a wallet. Keep the processor in your
own service and communicate across service boundaries using HTTP or events.

## Branding

You may describe compatibility with the Spanopticon protocol, including its
Hypermesh-named wire contracts. Hypermesh and Fyber are Fyber trademarks and are
not available as your fork's product name, host name, or marketplace name.
Compatible networks may state that they speak the protocol.

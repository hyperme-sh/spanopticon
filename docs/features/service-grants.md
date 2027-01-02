# Service route scenarios

The ephemeral Compose CI fixture feeds JSON on stdin to
`python3 -m scripts.service_grants` inside its private network.
Use disposable Plane and ACL data only. Provide a seeded Squad's
`tenant`, `scope`, `forum`, `delegationId` and `tokens` keyed by the five
scope strings in `scenarios`. Each scope has independent valid, wrongIssuer,
wrongAudience, wrongScope, wrongClient, expired and user bearer fixtures.
Use the opposite Status permission for its wrongScope case.
The runner writes one synthetic probe batch and checks both history methods,
Gateway index, listing browse and ACL snapshot, including old credentials
and tenant mismatches. Never persist the input or use production credentials.

The live Compose invocation depends on the pilot realm and
reconciler. The unit matrix alone does not qualify integration.
See [HM-044](https://github.com/hyperme-sh/docs/blob/main/planning/roadmap.md).

For isolated contract tests, call `serviceGrantFixture` from
`scripts/service-grant-fixture.mjs` with the seeded Squad fields.
It generates a fresh RSA key in memory. Give the disposable verifier only
`issuer` and `jwks`, and pipe `fixture` to the runner. The unit job checks
signatures and runs the matrix against a simulated transport. Shared
environments must continue to use their own issuer.

## Integration CI

Dispatch **Ephemeral Compose integration** with `service_grants` enabled.
The runner fetches explicit service release tags and logs each resolved commit.
Update the tags in `scripts/service_integration/run.sh` together when validating
a new release set. The Plane receiver, journal seed and Squad caller share one
installation. This isolated run cannot attest which images are running in TEST.

The job starts the released Plane and ACL routers on loopback HTTPS with
disposable PostgreSQL, a signed Squad journal projection, and a local
issuer that verifies ES384 client assertions. It runs all 44 cases,
checks persisted probe history, and invokes the Gateway, Marketplace and
Plane callers from their locked environments. The private Status Worker
can run the same harness from Infra with its bundled caller as the
argument to `scripts/service_integration/run.sh`. The public job has no
access to private repositories. This covers service authorization and
payloads. Keycloak provisioning, full database migrations and journal
replication remain separate tests.

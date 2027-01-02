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

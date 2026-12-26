# Storage group registry

The full TEST VM nightly checks [HM-041](https://github.com/hyperme-sh/docs/blob/main/planning/roadmap.md)
through the installed Storage group adapter. Inside Storage, the probe observes
a fresh group set in the configured Plane tenant. Only Plane's missing-allocation
response qualifies. Authentication errors, missing bindings, transport failures
and an unexpected record fail the check. No provider or database writes occur.
This tests the read path only. Keep the spec in draft until the adapter and
its scoped recovery binding are deployed.

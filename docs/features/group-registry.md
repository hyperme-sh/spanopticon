# Storage group registry

The explicit TEST VM suite `--suite storage-group-registry` checks [HM-041](https://github.com/hyperme-sh/docs/blob/main/planning/roadmap.md)
through the installed Storage group adapter. Inside Storage, the probe observes
a fresh group set in the configured Plane tenant. Only Plane's missing-allocation
response qualifies. Authentication errors, missing bindings, transport failures
and an unexpected record fail the check. No provider or database writes occur.

Keep this suite out of the scheduled list until TEST has the version 3 Plane
binding and Infra installs the fixed guest operation `storage-group-registry`.
The guest must run `group_registry.py` inside Storage and return exactly
`storage-group-miss-confirmed` with a trailing newline on success. The
runner never sends code or a shell command over SSH.

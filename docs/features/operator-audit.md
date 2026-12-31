# Operator audit pagination

[HM-041](https://github.com/hyperme-sh/docs/blob/main/planning/roadmap.md)
covers [Plane audit pages](https://github.com/hyperme-sh/plane/pull/139).
Supply an authorized User client and two known record IDs from a quiet
isolated tenant to `scripts.test_vm_nightly.operator_audit.check`.
The check reads two pages without printing audit detail or changing state.

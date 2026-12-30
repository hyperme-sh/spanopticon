# Verification of delegated task reads

For [HM-023](https://github.com/hyperme-sh/docs/blob/main/planning/roadmap.md),
Spanopticon verifies the [Plane owner read](https://github.com/hyperme-sh/plane/blob/main/docs/features/squad-task-status.md).
The synthetic JSON is copied from [Plane's contract fixture](https://github.com/hyperme-sh/plane/blob/13afb19a13dbe122547e49f8944e80c94f1a96a3/products/hypermesh/tests/fixtures/squad-task-status.json).

PR CI checks the comparison helper with synthetic clients. This does not qualify
either SDK. For cross-service verification supply independently installed clients,
the admitted task ID, and a scoped state probe. Compare two reads each against the
expected owner result, then repeat with wrong tenant, wrong forum and revoked
delegation expecting the same opaque denial. Check assignment, revision, tasks,
leases, charges and events after each read. Record SDK and negotiated protocol
separately. Verify reconnect does not replay a call.

Scheduled TEST results are non-gating. Cloudflare Code Mode remains untested
until direct MCP works. Its separate comparison will use synthetic data only.

## Isolated cross-service CI

Dispatch Ephemeral Compose integration with squad_read enabled. The job builds
the merged Conductor command, installs MCP 1.30.0 and 2.4.0 separately and
calls the Plane status route over local TLS. It checks two reads per client,
reconnect without dispatch, a mismatched tenant row, wrong forum and revoked
admission. The Plane fixture supplies identity, storage and admission doubles.
The local AIuditor fixture permits only the selected model. The run checks the
entire synthetic bot state and counts reads and reviews. It does not inspect
shared TEST leases, billing or events or install a desktop session.

Each client must reject an action before review. A third owner request stalls
before Plane until Conductor returns unavailable. The harness checks call
counts across reconnect and accepts only operation and outcome in the audit
stream. This direct path requires no Cloudflare account. Code Mode is untested.

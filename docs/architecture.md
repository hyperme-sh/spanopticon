# Plane architecture

Cross-repo boundaries, the Control / Data / Services model, and delivery
sequence are documented once in
[hyperme-sh/docs architecture](https://github.com/hyperme-sh/docs/blob/main/architecture/delivery-shapes.md).
This page covers Spanopticon-local deployment concerns only.

## Service boundaries

Each service owns its public API and publishes contracts for cross-repo callers.
Shared persistence, SQL routing, and migration ownership are described in the
design paper (not repeated here). Other services call public APIs or consume
versioned events; they do not query another service's private tables or import
its application implementation. Shared libraries hold contracts rather than
hidden application state.

Before adding a service to a plane, record:

- Its owner, public API version and health/readiness endpoints.
- How callers authenticate and how tenant scope is verified.
- Its storage owner, migration ordering and backup/restore procedure.
- Its event schemas, retry behavior and idempotency boundary.
- Required configuration, credentials, resource limits and outbound access.
- Its rollback constraints and compatibility with other deployed versions.

## Persistence ownership

Authoritative design (hyperme-sh/docs
[v0-plus design paper](https://github.com/hyperme-sh/docs/blob/main/design/v0-plus-design-paper.md)):

- [D19 — data plane and control plane](https://github.com/hyperme-sh/docs/blob/main/design/v0-plus-design-paper.md#d19-data-plane-and-control-plane)
- [D9 — Postgres connections and pooling](https://github.com/hyperme-sh/docs/blob/main/design/v0-plus-design-paper.md#d9-postgres-connections-pooling) (direct SQL connectors and PgBouncer)
- [D20 — third-party and exceptional services](https://github.com/hyperme-sh/docs/blob/main/design/v0-plus-design-paper.md#d20-third-party-and-exceptional-services)
- [D22 — verification persistence](https://github.com/hyperme-sh/docs/blob/main/design/v0-plus-design-paper.md#d22-verification-persistence)

Enterprise Compose and Helm **connection and secret requirements** per process
are listed in
[`profiles/enterprise/service-requirements/`](../profiles/enterprise/service-requirements/).

## Plane configuration

A plane configuration chooses immutable service artifacts, endpoint routing,
identity issuers and audiences, tenant policy, event transport and storage.
Keep these choices separate from service source and from operator credentials.

Use explicit adapters for product-specific behavior. A reusable plane template
must not embed customer records, private environment inventories or product
business rules. A successful package test is separate from integration,
deployment and operational acceptance.

## s3r.ch external interfaces

Spanopticon supplies s3r.ch's out-of-network service interfaces through the edge
and the owning services. See [s3r.ch interfaces](s3rch-interfaces.md)
for contact lanes, Squad ACL graph sources, tenant storage, and Plane forum bot
routing.

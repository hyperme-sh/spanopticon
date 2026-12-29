# Plane architecture

Cross-repo boundaries, the Control / Data / Services model, and delivery
sequence are documented once in
[hyperme-sh/docs architecture](https://github.com/hyperme-sh/docs/blob/main/architecture/delivery-shapes.md).
This page covers Spanopticon-local deployment concerns only.

## Service boundaries

A service owns its API, persistence schema and migrations. Other services call its
public API or consume versioned events; they do not query its private tables or
import its application implementation. Shared libraries contain contracts rather
than hidden application state.

Before adding a service to a plane, record:

- Its owner, public API version and health/readiness endpoints.
- How callers authenticate and how tenant scope is verified.
- Its storage owner, migration ordering and backup/restore procedure.
- Its event schemas, retry behavior and idempotency boundary.
- Required configuration, credentials, resource limits and outbound access.
- Its rollback constraints and compatibility with other deployed versions.

## Persistence ownership

**Data plane ([hyperme-sh/plane](https://github.com/hyperme-sh/plane)).** Plane
owns the primary Hypermesh PostgreSQL database and tenant-scoped schema for
hosts, devices, leases, tickets, catalog entries, and related outbox events.
See [delivery shapes — three layers](https://github.com/hyperme-sh/docs/blob/main/architecture/delivery-shapes.md#three-layers)
for how Control and Services use Plane instead of sharing private tables.

**Control plane services** each own their process-local or service-scoped storage
where the product requires it. In enterprise Compose, most control services reach
shared state through Plane HTTP APIs; Plane's `DATABASE_URL` lives only in
`plane.env`. Per-service connection settings, secrets, and optional dedicated
stores are listed in
[`profiles/enterprise/service-requirements/`](../profiles/enterprise/service-requirements/).

**Intentional exceptions** (see hyperme-sh/docs for rationale): Keycloak is
third-party and not wrapped; AIuditor is kept away from Plane's database
profile; some services are still moving toward `pgbalancer` as the preferred SQL
path—unfinished conversion is expected.

**Verification** contact challenges should eventually record through the data
plane's PostgreSQL. The packaged runtime in this repository still persists in
SQLite; see [verification/README.md](../verification/README.md) for current
behavior and operator modes.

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
and the appropriate backend owners. See [s3r.ch interfaces](s3rch-interfaces.md)
for contact lanes, Squad ACL graph sources, tenant storage, and Plane forum bot
routing.
# Disposable core-plane deployment qualification

The Compose project and Helm chart default to
`ghcr.io/hyperme-sh/hypermesh-plane/core:test` for the migration and Plane
containers. This billing-free image follows Plane's moving TEST channel and
pulls without registry credentials. Both assets create a fresh disposable
PostgreSQL database, explicitly provision platform/events/hypermesh owner chains,
and then run the image's normal guarded schema-startup entrypoint. Billing is
not installed. The test profile explicitly allows an empty database and uses an
ephemeral enrollment marker. It is not a production database or restore setup.

Compose requires random, test-only `TEST_POSTGRES_PASSWORD` and `TEST_TICKET_KEY`
values. Use URL-safe hexadecimal values for the password because it is included
in the database URL. No database port is published; the plane binds a random
loopback-only host port. The database lives on tmpfs and is discarded when its
container is removed. Do not store real hosts, tenant data or payments here.

The Helm chart requires `existingSecret`, with `postgres-password`, `ticket-key`
and `database-url` keys. The database URL must address `<release>-postgres:5432`,
database and username `plane_test`. The migration init container rejects URLs
that name another host, database, user or driver before connecting. Use a
disposable namespace/cluster. PostgreSQL
uses an emptyDir; deleting/replacing its pod discards test data. The bootstrap
account is an administrator for this disposable database. These assets do not
qualify runtime least-privilege database access, RLS or persistent storage.

```sh
docker compose -f fleet/plane/compose.yaml up -d --wait
helm upgrade --install plane-test fleet/plane/chart --set existingSecret=plane-test --wait
```

For artifact qualification, CI verifies the retained archive and selects the
exact owner image recorded in `../owner-images/hypermesh-plane.json`.
`python3 scripts/qualify_plane_runtime.py --directory <verified-artifact> --engine
compose` checks catalog readiness, exact source identity, refusal of a tenant
header as authority, absent billing routes and plane restart. The `helm` engine
creates/removes a task-owned kind cluster and checks installation and an
idempotent chart upgrade. Generated test secrets and resources are cleaned up;
receipts contain no credential values. Chart version `0.0.0` is a source placeholder.

This is core database/startup qualification. External owner services, genuine
assurance, authorized tenant journeys, durable data, upgrades between distinct
versions, rollback, backup/restore and production configuration remain separate.
No fleet bundle inventory is admitted by these checks alone.

## Production promotion prerequisites

Each service in the production Plane needs a version tag, a TEST-passed record
for the source revision, and an owner workflow that can advance its production
channel. A promotion copies the selected version to the promoted tag and
`:latest` in GHCR and ACR, then checks manifest equality. Before starting a
workload from a promoted reference, independent signed-manifest admission must
verify the image. Infra owns the production channel record and the weekly
dispatch. The service owner workflow moves the tags.

Before enabling bundle promotion, document which services comprise the bundle,
the source of each TEST record, promotion ordering and recovery if one service
fails. Include Plane, ACL, Auth and User alongside the version publishers for
[Gateway](https://github.com/hyperme-sh/gateway/issues/111),
[Portal](https://github.com/hyperme-sh/controlplane-portal/issues/270),
[Edge](https://github.com/hyperme-sh/controlplane-edge/issues/95),
[Events](https://github.com/hyperme-sh/controlplane-events/issues/72) and
[Payment](https://github.com/hyperme-sh/payment-service/issues/221). Track
[ACR parity](https://github.com/FyberLabs/infra/issues/3968) and
[weekly dispatch](https://github.com/FyberLabs/infra/issues/3965) in Infra.
[Visor's release](https://github.com/hyperme-sh/visor/issues/401) includes CLI
and Conductor.

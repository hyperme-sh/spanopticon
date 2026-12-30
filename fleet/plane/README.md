# Disposable core-plane deployment qualification

The Compose project and Helm chart default to
`ghcr.io/hyperme-sh/hypermesh-plane/core:latest` for the migration and Plane
containers. This billing-free image follows Plane's `latest` tag and
pulls without registry credentials. Both assets create a fresh disposable
PostgreSQL database, explicitly provision platform/events/hypermesh owner chains,
and then run the image's normal guarded schema-startup entrypoint. Billing is
not installed. The test profile explicitly allows an empty database and uses an
ephemeral enrollment marker. It is not a production database or restore setup.

Compose requires a random, test-only `TEST_POSTGRES_PASSWORD` value. Use a
URL-safe hexadecimal value because the password is included in the database URL.
No database port is published; the plane binds a random loopback-only host port.
The database lives on tmpfs and is discarded when its container is removed. Do not
store real hosts, tenant data or payments here.

The Helm chart requires `existingSecret`, with `postgres-password` and
`database-url` keys. The database URL must address `<release>-postgres:5432`,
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

This is core database/startup qualification. External owner services, genuine
assurance, authorized tenant journeys, durable data, upgrades between distinct
versions, rollback, backup/restore and production configuration remain separate.
No fleet bundle inventory is admitted by these checks alone.

Service version tags, production channels, and promotion workflows live in each
service owner's repository. Passing this disposable qualification does not by
itself advance any service's production tag.

"""Create the minimum profile schema and provision its configured tenant."""
import os
from uuid import UUID

from .service import connect


def migrate():
    tenant = str(UUID(os.environ["MINIMUM_TENANT"]))
    with connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(hashtext('spanopticon.minimum.schema'))")
        db.execute("CREATE TABLE IF NOT EXISTS tenants (id TEXT PRIMARY KEY)")
        db.execute("INSERT INTO tenants (id) VALUES (%s) ON CONFLICT (id) DO NOTHING", (tenant,))


if __name__ == "__main__":
    migrate()

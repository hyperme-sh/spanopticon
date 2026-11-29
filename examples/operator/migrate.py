"""Create the Cedar operator's PostgreSQL schema before serving requests."""
from .common import transaction


def migrate():
    with transaction() as db:
        db.execute("SELECT pg_advisory_xact_lock(hashtext('spanopticon.operator.schema'))")
        db.execute("""CREATE TABLE IF NOT EXISTS devices (
            id TEXT PRIMARY KEY, tenant TEXT NOT NULL, organization TEXT NOT NULL,
            serial TEXT NOT NULL, enroll_hash TEXT UNIQUE, secret_hash TEXT UNIQUE,
            enrollment_receipt_hash TEXT UNIQUE, wg_public_key TEXT UNIQUE,
            host_name TEXT, heartbeat DOUBLE PRECISION, UNIQUE(tenant, serial))""")
        db.execute("""CREATE TABLE IF NOT EXISTS leases (
            id TEXT PRIMARY KEY, tenant TEXT NOT NULL, subject TEXT NOT NULL,
            device TEXT NOT NULL REFERENCES devices(id), request_id TEXT NOT NULL,
            request TEXT NOT NULL, state TEXT NOT NULL, created DOUBLE PRECISION NOT NULL,
            result TEXT, event TEXT, settlement TEXT, UNIQUE(tenant, subject, request_id))""")
        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS one_active_lease ON leases(device) WHERE state='starting'")


if __name__ == "__main__":
    migrate()

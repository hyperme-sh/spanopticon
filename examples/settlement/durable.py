"""Durable local TEST ledger. No external rail or real funds are involved."""
from __future__ import annotations

import asyncio
import hashlib
import os

import psycopg

from .contract import SignedSettlementIntent, SettlementResult


class DurableTestProcessor:
    """Commit the simulated operation and replay binding in one transaction.

    This is safe only because the entire TEST effect is this ledger row.
    A real rail needs its own idempotency and reconciliation protocol.
    """

    def __init__(self, database_url: str):
        self.database_url = database_url

    def connect(self):
        return psycopg.connect(self.database_url, connect_timeout=5)

    def check_schema(self):
        with self.connect() as db:
            db.execute("SELECT signer, idempotency_key, payload, reference FROM operations LIMIT 0")

    async def submit(self, signed: SignedSettlementIntent) -> SettlementResult:
        return await asyncio.to_thread(self._submit, signed)

    def _submit(self, signed: SignedSettlementIntent) -> SettlementResult:
        intent = signed.intent
        if intent.asset != "TEST" or intent.network != "local":
            raise ValueError("TEST ledger accepts only TEST on local")
        payload = intent.signing_bytes()
        key = (signed.signer, intent.idempotency_key)
        reference = "test:" + hashlib.sha256(signed.signer.encode() + b"\0" + payload).hexdigest()
        with self.connect() as db:
            inserted = db.execute(
                """INSERT INTO operations (signer, idempotency_key, payload, reference)
                   VALUES (%s, %s, %s, %s) ON CONFLICT (signer, idempotency_key) DO NOTHING
                   RETURNING reference""",
                (*key, payload, reference),
            ).fetchone()
            if inserted is None:
                previous_payload, reference = db.execute(
                    "SELECT payload, reference FROM operations WHERE signer=%s AND idempotency_key=%s",
                    key,
                ).fetchone()
                if previous_payload != payload:
                    raise ValueError("conflicting settlement replay")
        return SettlementResult("accepted", reference)


def migrate(database_url):
    with DurableTestProcessor(database_url).connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(hashtext('spanopticon.settlement.schema'))")
        db.execute("""CREATE TABLE IF NOT EXISTS operations (
            signer TEXT NOT NULL,
            idempotency_key TEXT NOT NULL,
            payload BYTEA NOT NULL,
            reference TEXT NOT NULL,
            PRIMARY KEY (signer, idempotency_key)
        )""")


if __name__ == "__main__":
    migrate(os.environ["SETTLEMENT_TEST_DATABASE_URL"])

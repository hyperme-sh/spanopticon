import asyncio
from dataclasses import replace
import multiprocessing
import os
import unittest
from uuid import uuid4

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo

from examples.settlement.adapter import Adapter, test_verifier
from examples.settlement.durable import DurableTestProcessor, migrate
from examples.settlement.contract import SettlementIntent, SignedSettlementIntent


KEY = Ed25519PrivateKey.generate()


def signed(intent=None):
    intent = intent or SettlementIntent("wallet", 100, "TEST", "local", "one")
    return SignedSettlementIntent(intent, "signer", KEY.sign(intent.signing_bytes()))


def submit_in_process(database_url, queue):
    try:
        result = asyncio.run(DurableTestProcessor(database_url).submit(signed()))
        queue.put((result.status, result.processor_reference))
    except Exception as exc:
        queue.put(("error", str(exc)))


class DurableTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        dsn = os.environ["EXAMPLES_CONTRACT_DATABASE_URL"]
        schema_name = "settlement_" + uuid4().hex
        schema = sql.Identifier(schema_name)
        with psycopg.connect(dsn) as db:
            db.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
        self.addCleanup(self.drop_schema, dsn, schema)
        self.database_url = make_conninfo(dsn, options=f"-c search_path={schema_name}")
        migrate(self.database_url)
        self.processor = DurableTestProcessor(self.database_url)
        self.adapter = Adapter(self.processor, test_verifier({("signer", "wallet"): KEY.public_key()}))

    def drop_schema(self, dsn, schema):
        with psycopg.connect(dsn) as db:
            db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))

    def count(self):
        with self.processor.connect() as db:
            return db.execute("SELECT count(*) FROM operations").fetchone()[0]

    async def test_response_loss_and_restart_recover_committed_operation(self):
        first = await self.adapter.settle(signed())
        # Discard all in-memory state, as after commit followed by lost response.
        restarted = DurableTestProcessor(self.database_url)
        self.assertEqual(await restarted.submit(signed()), first)
        with self.assertRaisesRegex(ValueError, "conflicting"):
            await restarted.submit(signed(replace(signed().intent, amount=101)))
        self.assertEqual(self.count(), 1)

    async def test_independent_processes_share_one_operation(self):
        context = multiprocessing.get_context("spawn")
        queue = context.Queue()
        processes = [context.Process(target=submit_in_process, args=(self.database_url, queue)) for _ in range(4)]
        try:
            for process in processes:
                process.start()
            results = [await asyncio.to_thread(queue.get, timeout=20) for _ in processes]
            for process in processes:
                await asyncio.to_thread(process.join, 20)
                self.assertEqual(process.exitcode, 0)
            self.assertEqual(len(set(results)), 1)
            self.assertEqual(results[0][0], "accepted")
            self.assertEqual(self.count(), 1)
        finally:
            for process in processes:
                if process.is_alive():
                    process.terminate()
                    process.join()
            queue.close()

    async def test_invalid_authority_and_real_assets_have_no_effect(self):
        with self.assertRaises(PermissionError):
            await self.adapter.settle(replace(signed(), signature=b"wrong"))
        for intent in (replace(signed().intent, asset="USDC"), replace(signed().intent, network="mainnet")):
            with self.assertRaisesRegex(ValueError, "TEST ledger"):
                await self.adapter.settle(signed(intent))
        self.assertEqual(self.count(), 0)

    async def test_failed_transaction_does_not_poison_next_operation(self):
        await self.adapter.settle(signed())
        with self.assertRaises(ValueError):
            await self.adapter.settle(signed(replace(signed().intent, amount=101)))
        await self.adapter.settle(signed(replace(signed().intent, idempotency_key="two")))
        self.assertEqual(self.count(), 2)

"""Contracts for service restart, migrations, and the PostgreSQL write paths."""
import base64
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi import HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials
import jwt
import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo

from examples.operator import service as operator
from examples.operator.common import digest, transaction
from examples.operator.migrate import migrate as migrate_operator
from examples.settlement.contract import SettlementIntent
from examples.settlement.durable import migrate as migrate_settlement
from examples.settlement.server import IntentRequest, create_app as settlement_app
from profiles.minimum import service as minimum
from profiles.minimum.migrate import migrate as migrate_minimum


def endpoint(app, path):
    return next(route.endpoint for route in app.routes if route.path == path)


class PostgresServiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        dsn = os.environ["EXAMPLES_CONTRACT_DATABASE_URL"]
        schema_name = "example_" + uuid4().hex
        schema = sql.Identifier(schema_name)
        with psycopg.connect(dsn) as db:
            db.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
        self.addCleanup(self.drop_schema, dsn, schema)
        self.database_url = make_conninfo(dsn, options=f"-c search_path={schema_name}")
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.key = Ed25519PrivateKey.generate()

    def drop_schema(self, dsn, schema):
        with psycopg.connect(dsn) as db:
            db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))

    async def test_settlement_restarts_against_the_same_ledger(self):
        key_file = self.directory / "public-keys.json"
        key_file.write_text(json.dumps([{"signer": "signer", "wallet": "wallet",
                                       "public_key_hex": self.key.public_key().public_bytes_raw().hex()}]))
        intent = SettlementIntent("wallet", 1, "TEST", "local", "replay")
        request = IntentRequest(wallet=intent.wallet, amount=intent.amount, asset=intent.asset,
                                network=intent.network, idempotency_key=intent.idempotency_key,
                                signer="signer", signature_hex=self.key.sign(intent.signing_bytes()).hex())

        async def submit():
            app = settlement_app()
            async with app.router.lifespan_context(app):
                return await endpoint(app, "/settlements")(request)

        with patch.dict(os.environ, SETTLEMENT_TEST_DATABASE_URL=self.database_url,
                        SETTLEMENT_TEST_PUBLIC_KEYS_FILE=str(key_file)):
            with self.assertRaises(psycopg.errors.UndefinedTable):
                await submit()
            migrate_settlement(self.database_url)
            first = await submit()
            self.assertEqual(first["status"], "accepted")
            self.assertEqual(await submit(), first)
        with psycopg.connect(self.database_url) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM operations").fetchone()[0], 1)

    def test_operator_enrollment_replays_after_restart_and_parallel_requests(self):
        tenant = str(uuid4())
        token = "test-enrollment"
        cfg = self.directory / "operator.json"
        cfg.write_text(json.dumps({"tenant_id": tenant}))
        request = Request({"type": "http", "headers": [(b"x-tenant-id", tenant.encode())]})
        body = operator.Enroll(enroll_token=token, device_secret="hm_dev_" + "a" * 43,
                               host_name="cedar", wg_public_key=base64.b64encode(b"x" * 32).decode())
        path = "/api/v1/hypermesh/agent/enroll"
        with patch.dict(os.environ, OPERATOR_DATABASE_URL=self.database_url, OPERATOR_CONFIG_FILE=str(cfg)):
            migrate_operator()
            with transaction() as db:
                db.execute("INSERT INTO devices(id,tenant,organization,serial,enroll_hash) VALUES (%s,%s,%s,%s,%s)",
                           ("device", tenant, "organization", "serial", digest(token)))
            enroll = endpoint(operator.create_app(), path)
            with ThreadPoolExecutor(max_workers=6) as pool:
                first, *replays = list(pool.map(lambda _: enroll(body, request), range(6)))
            self.assertEqual(replays, [first] * 5)
            migrate_operator()
            restarted = endpoint(operator.create_app(), path)
            self.assertEqual(restarted(body, request), first)
            with self.assertRaises(HTTPException) as raised:
                restarted(body.model_copy(update={"device_secret": "hm_dev_" + "b" * 43}), request)
            self.assertEqual(raised.exception.status_code, 401)

    async def test_minimum_api_restart_reads_the_provisioned_tenant(self):
        tenant = uuid4()
        issuer, audience = "https://issuer.test", "minimum-test"
        key_file = self.directory / "issuer.pub"
        key_file.write_bytes(self.key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo))
        now = int(time.time())
        token = jwt.encode({"sub": "owner", "tenant_id": str(tenant), "iat": now, "exp": now + 60,
                            "iss": issuer, "aud": audience}, self.key, algorithm="EdDSA")
        credential = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
        with patch.dict(os.environ, MINIMUM_DATABASE_URL=self.database_url, MINIMUM_TENANT=str(tenant),
                        IDENTITY_PUBLIC_KEY_FILE=str(key_file), IDENTITY_ALGORITHM="EdDSA",
                        IDENTITY_ISSUER=issuer, IDENTITY_AUDIENCE=audience):
            migrate_minimum()
            migrate_minimum()
            del os.environ["MINIMUM_TENANT"]
            for _ in range(2):
                async with minimum.app.router.lifespan_context(minimum.app):
                    self.assertEqual(minimum.tenant(tenant, credential), {"tenant_id": str(tenant)})

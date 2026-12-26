"""Run only against a dedicated, idle TEST stream policy from the relay CI fixture."""
import asyncio
import secrets
import time
from uuid import uuid4


async def check(tenant, generation):
    from api.streaming.contracts import Refused, Scope, Subject
    from api.streaming.plane import PlaneStreams

    async with PlaneStreams(tenant) as ledger:
        await ledger.acquire(generation)
        if await ledger.outstanding(generation):
            raise RuntimeError("Expected an empty stream fixture")
        scope = Scope(Subject(tenant, "spanopticon"), uuid4().hex, "publish", "192.0.2.1")
        reservation, digest = str(uuid4()), secrets.token_hex(32)
        now = int(time.time())
        row = await ledger.reserve(scope, generation, reservation, digest, now, now + 30)
        try:
            pending = await ledger.lookup(row["path"], digest, generation)
            if pending != row:
                raise RuntimeError("Plane changed the pending session")
            outcomes = await asyncio.gather(*(
                ledger.consume(row, str(uuid4()), int(time.time())) for _ in range(2)
            ), return_exceptions=True)
            if outcomes.count(None) != 1 or sum(isinstance(v, Refused) for v in outcomes) != 1:
                raise RuntimeError("Expected exactly one successful admission")
            await ledger.close(reservation, pending_only=True)
            active = await ledger.outstanding(generation)
            if [(r["reservation_id"], r["phase"]) for r in active] != [(reservation, 1)]:
                raise RuntimeError("Pending cleanup changed active admission")
        finally:
            await ledger.close(reservation)
        if await ledger.outstanding(generation):
            raise RuntimeError("Session survived close")

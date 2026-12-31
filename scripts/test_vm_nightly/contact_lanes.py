"""Exercise the ACL public transport against an isolated Plane-backed TEST fixture."""
import asyncio
from base64 import b64encode
from hashlib import sha256
from secrets import token_bytes, token_hex


async def check(client):
    lane = token_hex(32)
    base = "/api/v1/acl/sociacl/"
    paths = [base + channel + "/" + lane + "/messages" for channel in ("first-contact", "contact-lanes")]
    headers = {"Content-Type": "application/octet-stream"}
    shared = token_bytes(128)
    slots = asyncio.Semaphore(4)

    async def read(path):
        response = await client.get(path)
        response.raise_for_status()
        return response.json()["messages"]

    async def append(path, data):
        async with slots:
            response = await client.post(path, content=data, headers=headers)
        if response.status_code == 429:
            if response.json() != {"detail": "Lane storage limit reached"}:
                raise RuntimeError("Unexpected edge throttling during lane qualification")
            return None
        response.raise_for_status()
        digest = sha256(data).hexdigest()
        if response.json() != {"id": digest}:
            raise RuntimeError("Unexpected ACL lane response")
        return digest, b64encode(data).decode("ascii")

    for path, rate in zip(paths, (10, 30)):
        if await read(path):
            raise RuntimeError("Expected an empty isolated channel")
        first = await append(path, shared)
        if first is None:
            raise RuntimeError("No capacity in TEST fixture")
        attempts = await asyncio.gather(*(append(path, token_bytes(128)) for _ in range(rate + 3)))
        accepted = [first] + [row for row in attempts if row is not None]
        if len(accepted) != rate or await append(path, shared) != first:
            raise RuntimeError("Quota or duplicate retry changed")
        rows = await read(path)
        if len(rows) != rate or {row["id"]: row["ciphertext"] for row in rows} != dict(accepted):
            raise RuntimeError("Lane did not return committed bytes")
    if len(await read(paths[0])) != 10:
        raise RuntimeError("Contact channels share state")

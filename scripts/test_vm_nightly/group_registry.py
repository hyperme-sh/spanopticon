"""Read-only Storage to Plane group registry probe, run inside the TEST guest."""
import asyncio
import os
from uuid import uuid4


async def check(registry, missing, set_id):
    try:
        await registry.call("observe", set_id, location="0" * 64)
    except missing:
        return
    raise RuntimeError("Unexpected allocation for a fresh group set")


async def main():
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    from api.infrastructure.security.group_allocation_settings import load_issuers
    from api.storage.group_plane import GroupRegistry, MissingGroup

    settings = load_issuers()[os.environ["S3RCH_SPANOPTICON_TENANT_ID"]]
    point = ec.generate_private_key(ec.SECP384R1()).public_key()
    raw = point.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)[1:]
    await check(GroupRegistry(settings), MissingGroup, f"set_p_{raw.hex()}_{uuid4().hex}")


if __name__ == "__main__":
    asyncio.run(main())

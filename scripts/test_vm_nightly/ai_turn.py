"""Checks for isolated, authenticated TEST clients. Never report payloads."""
from datetime import datetime
from time import time
from uuid import UUID, uuid4


async def check_ai(client, *, tenant, other_tenant, model):
    if tenant == other_tenant:
        raise ValueError("Distinct fixture tenants required")
    headers = {"X-Tenant-ID": tenant}
    request = {"model": model, "prompt": "Say hello.", "request_id": str(uuid4()), "max_tokens": 12}
    options = {"headers": headers, "follow_redirects": False}
    foreign = await client.get("/api/v1/ai/usage/history", headers={"X-Tenant-ID": other_tenant},
                               follow_redirects=False)
    if foreign.status_code != 403:
        raise AssertionError("Foreign AI history must be denied")
    responses = []
    for _ in range(2):
        reply = await client.post("/api/v1/ai/inference", json=request, **options)
        if reply.status_code != 200:
            raise AssertionError("Expected funded inference")
        responses.append(reply.json())
    first, replay = responses
    if first != replay or first["model"] != model:
        raise AssertionError("AI replay differs")
    identifier = str(UUID(first["inference_id"]))
    history = await client.get("/api/v1/ai/usage/history", **options)
    if history.status_code != 200:
        raise AssertionError("AI usage unavailable")
    rows = [item for item in history.json()["items"] if item["id"] == identifier]
    if len(rows) != 1 or any(rows[0][key] != first[key] for key in ("input_tokens", "output_tokens", "model")):
        raise AssertionError("Expected one matching usage record")


async def check_turn(client, *, tenant, other_tenant, token_expires_at=None):
    if tenant == other_tenant:
        raise ValueError("Distinct fixture tenants required")
    for scope in (other_tenant, tenant):
        started = time()
        reply = await client.post("/api/v1/turn/allocate", json={"ttlSec": 300},
                                  headers={"X-Tenant-ID": scope}, follow_redirects=False)
        if scope != tenant:
            if reply.status_code not in (401, 403):
                raise AssertionError("Foreign allocation must be denied")
            continue
        if reply.status_code != 200:
            raise AssertionError("Expected relay allocation")
        body = reply.json()
        server = body["iceServers"][0]
        expiry = datetime.fromisoformat(body["expiresAt"])
        received = time()
        if (expiry.tzinfo is None or expiry.timestamp() <= received
                or expiry.timestamp() > started + 300 + 5
                or (token_expires_at is not None and expiry.timestamp() > token_expires_at)):
            raise AssertionError("Relay credentials expired or exceed the allocation lifetime")
        if (not server["credential"] or not any(url.startswith("turn:") for url in server["urls"])
                or server["username"].partition(":")[0] != str(int(expiry.timestamp()))):
            raise AssertionError("Invalid relay allocation")

"""Disposable HTTPS issuer, owner routers and real client-credential callers."""
import asyncio
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace
from urllib.parse import parse_qs
from uuid import UUID, uuid4

ROOT = Path(os.environ["GRANT_TMP"])
ISSUER = "https://127.0.0.1:9443/realms/controlplane"
PLANE = "https://127.0.0.1:9444"
ACL = "https://127.0.0.1:9445"
TENANT = "afee9b29-1706-5590-bbbf-e58df8945ac0"
WORKER_ISSUER = "https://auth.hyperme.sh/realms/controlplane"
CLIENTS = {"svc-plane": ["acl.squad.lookup"], "svc-gateway": ["plane.gateway.index"],
           "svc-marketplace": ["plane.marketplace.listings"],
           "svc-status-worker": ["spanopticon.status.read", "spanopticon.status.write"]}


def seed():
    from cryptography.hazmat.primitives.asymmetric import ec, utils
    from cryptography.hazmat.primitives import hashes, serialization
    from hypermesh_service import squad_acl, squad_sociacl as sea

    def encode(value):
        return base64.urlsafe_b64encode(value).decode().rstrip("=")

    public_keys = {}
    for client in CLIENTS:
        key = ec.generate_private_key(ec.SECP384R1())
        raw = key.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption())
        (ROOT / client).write_text(base64.b64encode(raw).decode())
        public_keys[client] = key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    (ROOT / "client-public.json").write_text(json.dumps(public_keys))
    key = ec.generate_private_key(ec.SECP384R1())
    numbers = key.public_key().public_numbers()
    forum = f"forum_p_{numbers.x:096x}{numbers.y:096x}_{uuid4().hex}"
    scope, owner = squad_acl._journal(forum)
    now = int(time.time())
    record = dict(v=1, principal=owner, agent="agent", audience="https://test.s3r.ch",
                  scopes=["forum:read"], nonce=sea.enrollment_nonce_prefix(forum) + uuid4().hex,
                  issuedAt=now-1, expiresAt=now+300)
    signature = key.sign(sea.agent_delegation_bytes(record), ec.ECDSA(hashes.SHA384()))
    record["sig"] = encode(b"".join(n.to_bytes(48, "big") for n in utils.decode_dss_signature(signature)))
    (ROOT / "record").write_text(json.dumps(record))
    selector = dict(tenant=TENANT, scope=scope, forum=forum, delegationId=sea.delegation_id(record))
    generator = """
import {serviceGrantFixture} from './scripts/service-grant-fixture.mjs';
console.log(JSON.stringify(serviceGrantFixture(JSON.parse(process.argv[1]), process.argv[2])));
"""
    with (ROOT / "data").open("wb") as out:
        subprocess.run(["node", "--input-type=module", "-e", generator, json.dumps(selector), ISSUER],
                       stdout=out, check=True)


def issuer(app, data):
    import jwt
    from cryptography.hazmat.primitives.serialization import load_pem_public_key
    from fastapi import HTTPException, Request
    keys = json.loads((ROOT / "client-public.json").read_text())
    public_keys = {name: load_pem_public_key(pem.encode()) for name, pem in keys.items()}
    used = set()

    @app.get("/realms/controlplane/protocol/openid-connect/certs")
    def certs():
        return data["jwks"]

    @app.post("/realms/controlplane/protocol/openid-connect/token")
    async def issue(request: Request):
        form = parse_qs((await request.body()).decode())
        client, scope = form["client_id"][0], form["scope"][0]
        if (scope not in CLIENTS.get(client, []) or form["grant_type"] != ["client_credentials"]
                or form["client_assertion_type"] != ["urn:ietf:params:oauth:client-assertion-type:jwt-bearer"]):
            raise HTTPException(403)
        assertion = form["client_assertion"][0]
        claims = jwt.decode(assertion, public_keys[client], algorithms=["ES384"], issuer=client,
                            audience=WORKER_ISSUER if client == "svc-status-worker" else ISSUER,
                            options={"require": ["exp", "iat", "sub", "jti"]})
        if (claims["sub"] != client or claims["jti"] in used or
                jwt.get_unverified_header(assertion)["kid"] != "fixture"):
            raise HTTPException(401)
        used.add(claims["jti"])
        return dict(access_token=data["fixture"]["tokens"][scope]["valid"], token_type="Bearer", expires_in=240)


def plane(app):
    from sqlalchemy import create_engine
    from hypermesh_service.interfaces.api import routes
    from hypermesh_service import marketplace, status_probes
    engine = create_engine(f"postgresql+psycopg://postgres:{os.environ['POSTGRES_PASSWORD']}@{os.environ['GRANT_DB']}/postgres")
    with engine.begin() as db:
        db.exec_driver_sql("""CREATE TABLE api_key_discovery (tenant_id uuid, organization_id uuid,
          fingerprint text, purpose text, revoked_at timestamptz, expires_at timestamptz)""")
        db.exec_driver_sql("""INSERT INTO api_key_discovery VALUES
            (%s, gen_random_uuid(), repeat('a',64), 'renter', NULL, now() + interval '1 hour')""", (TENANT,))
        db.exec_driver_sql("""CREATE TABLE plane_marketplace_listings (id uuid, tenant_id uuid,
          seller_id uuid, listing jsonb, created_at timestamptz)""")
        db.exec_driver_sql("""CREATE TABLE status_probe_batches (tenant_id uuid, slot bigint,
          observed_at timestamptz, probes jsonb, PRIMARY KEY (tenant_id,slot))""")
    app.state.hm_persist = SimpleNamespace(engine=engine)
    for router in (routes.router, marketplace.router, status_probes.router):
        app.include_router(router, prefix="/api/v1")


def acl(app, fixture):
    from acl_service.interfaces.api import agent_authority_routes as routes
    from acl_service.staged_identity import ISSUER_SUBJECT, PLANE_SUBJECT
    from acl_service.infrastructure.issuer_credentials import IssuerCredentials
    record = json.loads((ROOT / "record").read_text())
    os.environ.update(S3RCH_PLANE_ACL_SUBJECT=PLANE_SUBJECT, PLANE_ACL_CREDENTIAL_ORIGIN=PLANE,
                      PLANE_ACL_CREDENTIAL_TOKEN="unused-disposable")
    source = IssuerCredentials(TENANT, "fixture", None)
    app.state.credential_bindings = {(UUID(TENANT), ISSUER_SUBJECT): SimpleNamespace(source=source)}
    app.state.agent_authority_slots = asyncio.Semaphore(1)
    app.state.rate_limiter = SimpleNamespace(allow=lambda *_: True)

    def seeded_journal(config, selector, guard):
        guard()
        assert config.scope == fixture["scope"] and config.squad
        assert selector == {k: fixture[k] for k in ("forum", "delegationId")}
        return dict(snapshot=dict(currentKey=record["principal"], completeThrough=int(time.time()),
                                  audience=config.audience, rows=[dict(kind="delegation", record=record)]))

    routes.agent_authority.resolve = seeded_journal
    app.include_router(routes.squad_router)


def serve(role, data):
    from fastapi import FastAPI
    import uvicorn
    app = FastAPI()
    if role == "issuer":
        issuer(app, data)
    elif role == "plane":
        plane(app)
    else:
        acl(app, data["fixture"])
    uvicorn.run(app, host="127.0.0.1", port={"issuer": 9443, "plane": 9444, "acl": 9445}[role],
                ssl_certfile=str(ROOT / "cert"), ssl_keyfile=str(ROOT / "key"), access_log=False)


async def caller(role, fixture):
    # Identity and Marketplace disable proxy/env resolution. Trust only this
    # run's certificate for their HTTPX connections in this process.
    import certifi
    certifi.where = lambda: str(ROOT / "cert")
    client, setting = {"gateway": ("svc-gateway", "GATEWAY_PRIVATE_KEY"),
                       "squad": ("svc-plane", "PLANE_PRIVATE_KEY"),
                       "marketplace": ("svc-marketplace", "MARKETPLACE_PRIVATE_KEY")}[role]
    os.environ[setting] = (ROOT / client).read_text()
    if role == "gateway":
        from hypermesh_gateway_service.control_plane import HttpControlPlane
        os.environ.update(HYPERMESH_STARTUP_SCOPED_KEYS="1", HYPERMESH_REQUIRE_KEY_VALIDATE="1",
                          HYPERMESH_REQUIRE_KEY_SCOPE="1")
        rows = await HttpControlPlane(PLANE, "unused-ticket-fixture").list_key_index()
        assert any(row.fingerprint == "a" * 64 and str(row.tenant_id) == TENANT for row in rows)
    elif role == "squad":
        from hypermesh_service import squad_acl
        os.environ.update(SQUAD_ACL_ORIGIN=ACL, SQUAD_ACL_TENANT=TENANT, SQUAD_S3RCH_ORIGIN="https://test.s3r.ch")
        result = await squad_acl.load_delegation(fixture["delegationId"], forum_id=fixture["forum"])
        squad_acl.verify_delegation_for_forum(result, forum_id=fixture["forum"], agent="agent")
    else:
        from marketplace_service import listings
        os.environ["HYPERMESH_PLANE_URL"] = PLANE
        page = await listings.plane(listings.Actor(sub=uuid4(), tenant_id=TENANT), "GET")
        assert page == {"items": [], "total": 0}
    print("Caller passed", role)


def matrix(fixture):
    import httpx
    from scripts.service_grants import exercise
    with httpx.Client(verify=True, timeout=10) as client:
        def send(host, path, headers, body):
            url = {"plane": PLANE, "acl": ACL}[host] + path
            response = (client.get(url, headers=headers) if body is None
                        else client.post(url, headers=headers, json=body))
            data = response.json() if response.status_code == 200 else None
            if data and "history" in data:
                assert len(data["history"]) == 6
                assert all(rows and rows[-1]["latencyMs"] == 1 for rows in data["history"].values())
            return response.status_code, data
        exercise(fixture, send)
    print("All 44 route cases passed")


if __name__ == "__main__":
    role = sys.argv[1]
    os.environ.update(KEYCLOAK_ISSUER=ISSUER, KEYCLOAK_JWKS_URL=ISSUER + "/protocol/openid-connect/certs",
                      KEYCLOAK_CLIENT_KEY_ID="fixture", STATUS_SPANOPTICON_TENANT_ID=TENANT)
    if role == "seed":
        seed()
    else:
        data = json.loads((ROOT / "data").read_text())
        if role in ("issuer", "plane", "acl"):
            serve(role, data)
        elif role == "matrix":
            matrix(data["fixture"])
        else:
            asyncio.run(caller(role, data["fixture"]))

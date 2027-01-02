"""Isolated service pilot. No live issuer, database or user session."""
import asyncio
import base64
import json
import os
import time
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs
from uuid import uuid4

import httpx
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from fastapi import FastAPI
from fastapi.testclient import TestClient

from scripts.content_review.service_pilot import exercise, valid_rates

ISSUER = "https://issuer.invalid/realms/controlplane"
CERTS = ISSUER + "/protocol/openid-connect/certs"
MODEL = "review"
AI = "svc-ai-service"
AUDITOR = "svc-aiuditor"


def run():
    legacy_plane, legacy_status = uuid4().hex, uuid4().hex
    actor = dict(tenant_id=str(uuid4()), member_id=str(uuid4()), subject="fixture")
    os.environ.update(PLANE_AI_TOKEN=legacy_plane, VERIFICATION_PLATFORM_STATUS_TOKEN=legacy_status,
                      HYPERMESH_DEPLOYMENT_TIER="test", KEYCLOAK_ISSUER=ISSUER,
                      KEYCLOAK_JWKS_URL=CERTS, HYPERMESH_PLANE_URL="https://plane.invalid",
                      AIUDITOR_VERIFICATION_URL="https://verification.invalid",
                      AI_REVIEW_MODEL_COSTS_JSON=json.dumps({MODEL: dict(
                          input_per_million="1", output_per_million="2", complete_flat_usd="0")}))
    from ai_service import plane
    from aiuditor_service.content_review import verification
    from controlplane_service_tokens import ServiceKeys
    from hypermesh_service import ai_data
    from verification_service import platform_status_api as owner

    plane_app = FastAPI()
    plane_app.include_router(ai_data.router, prefix="/api/v1")
    status_app = FastAPI()
    lifecycle = httpx.MockTransport(lambda _: httpx.Response(200, json={"blocked": False}))
    config = SimpleNamespace(status_keys=ServiceKeys(ISSUER, CERTS), platform_status_token=legacy_status,
                             user_url="https://user.invalid", lifecycle_token="fixture", grants_token="")
    owner.register_platform_status(status_app, None, config, lifecycle, None)

    def projection(store, principal, *, identity):
        return dict(tenant_id=principal.tenant, member_id=principal.person, identity_verified=False,
                    policy_version="platform-status-v1", identity_expires_at=None, permissions=[],
                    permission_expires_at={})

    realm = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    other_realm = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(realm.public_key(), as_dict=True)
    keys = {name: ec.generate_private_key(ec.SECP384R1()) for name in (AI, AUDITOR)}
    grants = {AI: ("plane", "plane.ai"), AUDITOR: ("verification", "verification.status")}
    issued = {}
    seen = set()

    def issue(replica, case):
        if case == "valid":
            return issued[replica]
        if case == "sibling":
            return issued["ai-service-1" if replica == "aiuditor" else "aiuditor"]
        if case == "retired":
            return legacy_status if replica == "aiuditor" else legacy_plane
        caller = AUDITOR if replica == "aiuditor" else AI
        audience, scope = grants[caller]
        claims = dict(iss=ISSUER, sub="service-account", typ="Bearer", account_type="service",
                      aud=audience, azp=caller, scope=scope, exp=int(time.time()) + 300, jti=str(uuid4()))
        changes = {"grant": {}, "unknownKey": {}, "invalidSignature": {},
                   "wrongIssuer": dict(iss="https://other.invalid"),
                   "wrongAudience": dict(aud="other"), "wrongScope": dict(scope="other"),
                   "wrongClient": dict(azp="svc-other"), "expired": dict(exp=1),
                   "user": dict(account_type="human")}
        # Isolate key selection from signature verification with identical grant claims.
        kid = "unknown" if case == "unknownKey" else "fixture"
        signing_key = other_realm if case == "invalidSignature" else realm
        return jwt.encode(claims | changes[case], signing_key, algorithm="RS256", headers={"kid": kid})

    async def call(replica):
        caller = AUDITOR if replica == "aiuditor" else AI
        setting = "AIUDITOR_PRIVATE_KEY" if caller == AUDITOR else "AI_SERVICE_PRIVATE_KEY"
        raw = keys[caller].private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8,
                                         serialization.NoEncryption())
        async def dispatch(request):
            if str(request.url) == ISSUER + "/protocol/openid-connect/token":
                form = parse_qs(request.content.decode())
                assert form["client_id"] == [caller] and form["scope"] == [grants[caller][1]]
                assertion, = form["client_assertion"]
                claims = jwt.decode(assertion, keys[caller].public_key(), algorithms=["ES384"],
                                    issuer=caller, audience=ISSUER)
                assert claims["sub"] == caller and claims["jti"] not in seen
                seen.add(claims["jti"])
                issued[replica] = issue(replica, "grant")
                return httpx.Response(200, json=dict(token_type="Bearer", expires_in=300,
                                                     access_token=issued[replica]))
            assert request.url.host == grants[caller][0] + ".invalid"
            app = plane_app if caller == AI else status_app
            return await httpx.ASGITransport(app=app).handle_async_request(request)

        client = httpx.AsyncClient
        with patch.dict(os.environ, {setting: base64.b64encode(raw).decode(), "KEYCLOAK_CLIENT_KEY_ID": caller}), \
                patch.object(httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(dispatch), **kw)):
            if caller == AI:
                reply = await plane.call(actor["tenant_id"], "model-rates", body={"models": [MODEL]})
                assert valid_rates(reply["models"][MODEL])
            else:
                person = verification.Principal(source="auth_verification_v1", **actor)
                reply = await verification.read_status(None, person, False)
                assert reply is not None and str(reply.member_id) == actor["member_id"]

    def send(replica, path, headers, body):
        with TestClient(status_app if replica == "aiuditor" else plane_app) as client:
            response = client.post(path, headers=headers, json=body)
            return response.status_code, response.json()

    with patch.object(owner, "platform_status", projection), patch.object(
            jwt.PyJWKClient, "fetch_data", return_value={"keys": [dict(jwk, kid="fixture", alg="RS256", use="sig")]}):
        # Independent loops give each replica a separate cache and the same client key.
        for replica in ("ai-service-1", "ai-service-2", "aiuditor"):
            asyncio.run(call(replica))
        assert len(seen) == 3
        results = exercise(actor, MODEL, issue, send)
        print(f"Passed {len(results)} review grant cases")


if __name__ == "__main__":
    run()

"""Manual isolated Squad qualification using Plane's own PostgreSQL fixtures."""
import hashlib
import os
import uuid

import pytest

pytest_plugins = ["test_schema_startup_postgres"]


@pytest.mark.skipif(os.getenv("SQUAD_SCALE_CI") != "1", reason="manual isolated cross-service qualification")
def test_squad_owner_65(sea_journals, monkeypatch, tmp_path):
    import base64
    import json
    import secrets
    import subprocess
    from types import SimpleNamespace
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from fastapi.testclient import TestClient
    from acl_service.infrastructure import browser_graph as graph, issuer_credentials as issuer
    import sea_history

    client, domain, _ = sea_journals
    app = client.app
    tenant, source, at = domain["tenant"], domain["source"], domain["evaluatedAt"]
    url = "https://auth.test.hyperme.sh/realms/controlplane"
    token = secrets.token_hex(32)
    for name, value in {"PLANE_SEA_ENROLLMENT_TOKEN": token, "KEYCLOAK_ISSUER": url,
                        "SEA_ENROLLMENT_TENANT_ID": tenant, "S3RCH_ACL_ENROLLMENT_ISSUER": url,
                        "PLANE_ACL_CREDENTIAL_ORIGIN": "https://plane.example"}.items():
        monkeypatch.setenv(name, value)
    clock = SimpleNamespace(time=lambda: at)
    monkeypatch.setattr(issuer, "time", clock)
    monkeypatch.setattr(sea_history, "time", clock)
    witness = ec.generate_private_key(ec.SECP384R1())
    der = witness.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption())
    monkeypatch.setenv("SEA_HISTORY_SIGNER_DER", base64.b64encode(der).decode())
    point = witness.public_key().public_numbers()
    x, y = [base64.urlsafe_b64encode(n.to_bytes(48, "big")).decode() for n in (point.x, point.y)]
    jwk = dict(kty="EC", crv="P-384", kid="sea-enrollment-v1", alg="ES384", use="sig",
               x=x, y=y, notBefore=0, notAfter=10000)
    trust = dict(jwks={"keys": [jwk]}, pinnedIss=[url], policy=dict(allowedDomains=[], allowedUris=[], allowedChainIds=[]))
    policy = dict(trust=trust, until=10000)
    def web(**payload):
        return subprocess.check_output(["node", "--import", "tsx", "squad-scale.ts"],
                                       cwd="candidates/web", input=json.dumps(payload).encode()).decode().strip()

    def post(path, body, **kwargs):
        response = client.post(path, json=body, **kwargs)
        assert response.status_code == 200, (path, response.status_code, response.text[:120])
        return response.json()

    def auth(operation, **body):
        return post("https://plane.example/hypermesh/internal/auth/sea/" + operation, dict(tenant=tenant, **body),
                    headers={"Authorization": "Bearer " + token})

    starts = []
    for index in range(1, 66):
        sub = str(uuid.uuid4())
        key = json.dumps(["s3rch-sea-v1", tenant, url, "s3rch-web", sub], separators=(",", ":"))
        account = hashlib.sha256(key.encode()).hexdigest()
        challenge = auth("challenge", account=account)
        assert challenge["principal"] is None
        starts.append(dict(challenge, account=account, history=dict(tenant=tenant, iss=url, sub=sub, issuedAt=at)))
    signed = json.loads(web(starts=starts, tenant=tenant, at=at))
    proofs = signed["proofs"]
    assert len(set(p["principal"] for p in proofs)) == 65
    for start, proof in zip(starts, proofs, strict=True):
        credential = dict(tenant=tenant, iss=url, sub=start["history"]["sub"])
        history = sea_history.attest(SimpleNamespace(principal=proof["principal"], challenge=proof["challenge"],
                                     history=sea_history.History(**proof["history"])), credential)
        assert auth("complete", account=start["account"], principal=proof["principal"],
                    challenge=proof["challenge"], history=history)["principal"] == proof["principal"]
    print("65 distinct fresh enrollments committed")
    credentials = issuer.IssuerCredentials(tenant, source, lambda _: policy)
    credentials.store.close()
    credentials.store = TestClient(app, base_url="https://plane.example/hypermesh/internal/acl/credential-source/",
                                   headers={"Authorization": "Bearer verifier"})
    for index in (0, 64):
        identity = dict(kind="oidc", iss=url, sub=starts[index]["history"]["sub"], tenant=tenant)
        projection, digest, _ = credentials.read_bound(identity, at, lambda: None)
        assert projection["principal"] == projection["currentKey"] == proofs[index]["principal"]
    squad = signed["squad"]
    scope, owner = squad["scope"], squad["principal"]
    browser = SimpleNamespace(tenant=tenant, source=source, principal=owner, current_key=owner,
                              subject=identity["sub"], credentials=credentials, authority_digest=digest,
                              policy=policy, trust=trust, guard=lambda t: None)
    binding = dict(tenant=tenant, source=source, principal=owner, scope=scope, forum=squad["forum"],
                   audience="https://test.s3r.ch")
    path = tmp_path / "bindings.json"
    path.write_text(json.dumps(dict(version=1, bindings=[binding])))
    path.chmod(0o600)
    monkeypatch.setenv(graph.CONFIG, str(path))
    monkeypatch.setattr(graph.plane_journal, "_post", post)
    journal = graph.BrowserGraph(browser, scope, *graph._settings(browser, scope), "rows")
    body = dict(evaluatedAt=at, forum=squad["forum"], rows=signed["rows"])
    assert journal.owner_change("create", body, lambda: None)
    result = journal.read(scope, at, lambda: None)
    accounts = result["snapshot"]["history"]["accounts"]
    assert [a["principal"] for a in accounts] == [owner]
    assert web(result=result, squad=squad, at=at) == owner
    print("Owner 65 signed Squad creation and independent roster verification passed. Snapshot accounts=1")
    journal.append(scope, at, result["fence"], signed["grants"], lambda: None)
    reread = journal.read(scope, at, lambda: None)["snapshot"]
    grants = [row for row in reread["rows"] if row["record"].get("accessor") == proofs[0]["principal"]]
    assert {row["kind"] for row in grants} == {"see", "post"}
    print("Owner 65 granted owner 1 access and read back both signed grants")
    credentials.store.close()

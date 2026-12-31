"""Run against an isolated Plane installation. No host or shared database access."""
import base64
import os
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from uuid import UUID, uuid4

from cryptography.hazmat.primitives.asymmetric import ed25519, mldsa, ec
from cryptography.hazmat.primitives import hashes, serialization
from fastapi import FastAPI
from fastapi.testclient import TestClient

from hypermesh_service import lab_controller as lab
from hypermesh_service.interfaces.api import routes


def scenario(key):
    alias = "agx64-1"
    tenant = UUID(lab.TENANT)
    row = SimpleNamespace(id=uuid4(), tenant_id=tenant, host_name=alias, enrolled=True, lab=False,
                          last_heartbeat_at=None, sell_state="n/a", leaser_selling_hold=False,
                          admin_selling_hold=False, reboot_required=False, path_b_state="uncertified")
    session = Mock()
    session.scalar.return_value = None
    capacity = Mock(devices={(tenant, row.id)})
    operation = uuid4()
    store = SimpleNamespace(_persist=None, shared_capacity=capacity)
    public = key.public_key().public_bytes(serialization.Encoding.DER,
                                           serialization.PublicFormat.SubjectPublicKeyInfo)

    def handle(persist, body, shared=None):
        if shared is None:
            return {"id": row.id, "last_heartbeat_at": row.last_heartbeat_at}
        status, drained = lab.reserve_maintenance(session, row, body, shared)
        return {"status": status, "drained": drained}

    def post(action):
        issued = int(time.time())
        payload = dict(alias=alias, issued=issued)
        prefix = f"{lab.TENANT}/{lab.PRIMARY}/{alias}"
        if action == "observe":
            path = "controller"
            message = f"plane-lab-v1/{prefix}/observe/{issued}"
        else:
            path = "maintenance"
            payload.update(device_id=str(row.id), operation=str(operation), action=action)
            message = f"plane-lab-maintenance-v1/{prefix}/{row.id}/{operation}/{action}/{issued}"
        args = (ec.ECDSA(hashes.SHA384()),) if isinstance(key, ec.EllipticCurvePrivateKey) else ()
        payload["signature"] = base64.b64encode(key.sign(message.encode(), *args)).decode()
        response = client.post("/api/v1/hypermesh/agent/test-lab-" + path,
                               headers={"X-Tenant-ID": str(tenant)}, json=payload)
        response.raise_for_status()
        return response.json()

    app = FastAPI()
    app.include_router(routes.router, prefix="/api/v1")
    with patch.dict(os.environ, PLANE_TEST_LAB_CONTROLLER_SPKI=base64.b64encode(public).decode()), \
            patch.object(routes, "_store", return_value=store), \
            patch.object(routes, "require_enroll_tenant", return_value=tenant), \
            patch.object(lab, "aliases", return_value=[alias]), \
            patch.object(lab, "check_authority", AsyncMock()), \
            patch.object(lab, "handle", handle), TestClient(app) as client:
        assert post("observe")["id"] == str(row.id)
        capacity.maintenance.return_value = "occupied"
        assert post("acquire") == {"status": "occupied", "drained": False}
        capacity.maintenance.assert_called_with(tenant, row.id, operation, "busy")
        capacity.maintenance.return_value = "held"
        assert post("first-start") == {"status": "held", "drained": True}
        capacity.maintenance.assert_called_with(tenant, row.id, operation, "acquire")
        row.last_heartbeat_at = time.time()
        assert post("first-start")["drained"] is False
        capacity.maintenance.return_value = "released"
        assert post("release")["status"] == "released"
        capacity.maintenance.assert_called_with(tenant, row.id, operation, "release")


if __name__ == "__main__":
    for key in (ed25519.Ed25519PrivateKey.generate(), ec.generate_private_key(ec.SECP384R1()),
                mldsa.MLDSA44PrivateKey.generate(), mldsa.MLDSA65PrivateKey.generate(),
                mldsa.MLDSA87PrivateKey.generate()):
        scenario(key)

"""CI-only loopback services. No live deployment inputs or user records."""
import asyncio
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import ssl
import subprocess
from threading import Event, Thread
import uuid
import unittest

from fastapi import HTTPException
from test_bot_forum import OwnerTaskStatusTests


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        case = self.server.case
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert self.headers["X-Tenant-ID"] == case.auth["tenant_id"]
        if self.path == "/api/v1/aiuditor/review":
            assert self.headers["X-Internal-Token"] == "x" * 40
            assert body["routing"]["model_id"] == "fixture"
            self.server.reviews += 1
            status = 200
            result = {"action": "allow", "reason": "synthetic",
                      "route": {"allow_models": [{"model_id": "fixture"}]}}
        else:
            assert self.path == "/api/v1/hypermesh/bots" + case.url
            assert self.headers["Authorization"] == "Bearer fixture"
            assert body == self.server.scope
            if not self.server.denied and self.server.reads == 2:
                # Hold the third request until the real Conductor deadline.
                self.server.timeouts += 1
                self.server.release.wait(timeout=35)
                return
            response = asyncio.run(case.client.post(case.url, json=body))
            status, result = response.status_code, response.json()
            assert response.headers["cache-control"] == "no-store"
            assert status == (403 if self.server.denied else 200)
            assert result == self.server.expected
            assert case.state == case.original
            self.server.reads += 1
        encoded = json.dumps(result).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)


def verify(server, scenario):
    class Qualification(OwnerTaskStatusTests):
        def test_contract(self):
            check(server, scenario, self)

    result = unittest.TextTestRunner().run(Qualification("test_contract"))
    if not result.wasSuccessful():
        raise RuntimeError("owner contract failed")


def check(server, scenario, case):
    server.case = case
    server.scope = dict(case.body)
    server.denied = scenario != "owner"
    if scenario == "forum":
        server.scope["forum_id"] = "another-forum"
    if scenario == "tenant":
        case.state["tenant_id"] = case.original["tenant_id"] = str(uuid.uuid4())
    if scenario == "revoked":
        case.admit.side_effect = HTTPException(403)
    server.expected = case.contract["denied"] if server.denied else dict(case.contract["success"], task_id=case.task)
    grant = dict(origin=server.origin, bearer="fixture", tenant_id=case.auth["tenant_id"],
                 bot_id=case.state["bot_id"], task_id=case.task, request=server.scope,
                 selected=dict(tier="cheap", provider="fixture", model_id="fixture", locality="local"),
                 expires="2099-01-01T00:00:00Z", reads=3)
    for major in (1, 2):
        server.reads = server.reviews = 0
        server.timeouts = 0
        server.release = Event()
        try:
            result = subprocess.run(
                [f"client{major}/bin/python", str(Path(__file__).with_name("client.py"))],
                input=json.dumps(dict(grant=grant, denied=server.denied, expected=server.expected)),
                stderr=subprocess.PIPE, text=True, timeout=50, check=True)
        finally:
            server.release.set()
        outcomes = ["refused"] + (["refused"] * 2 if server.denied else ["success", "success", "refused"])
        assert result.stderr.splitlines() == ["readSquadTaskStatus " + value for value in outcomes]
        assert server.timeouts == int(not server.denied)
        assert server.reads == 2 and server.reviews == 2 + server.timeouts
    assert case.database.execute.await_count == 4
    assert case.state == case.original
    print(f"{scenario}: four reads, unchanged bot state, no reconnect replay")



def main():
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.minimum_version = ssl.TLSVersion.TLSv1_3
        tls.load_cert_chain("cert.pem", "key.pem")
        server.socket = tls.wrap_socket(server.socket, server_side=True)
        server.origin = f"https://127.0.0.1:{server.server_port}"
        config = json.loads(Path("candidates/conductor/examples/endpoints.json").read_text())
        config["aiuditor"] = dict(mode="http", url=server.origin + "/api/v1/aiuditor/review", fail_closed=True)
        Path("endpoints.json").write_text(json.dumps(config))
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            for scenario in ("owner", "forum", "tenant", "revoked"):
                verify(server, scenario)
        finally:
            server.shutdown()


if __name__ == "__main__":
    main()

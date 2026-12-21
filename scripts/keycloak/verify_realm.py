"""Assert imported controlplane realm clients, brokers, and mapper names."""
from __future__ import annotations

import argparse
import json
import os
import urllib.error
import urllib.parse
import urllib.request

from scripts.http_guard import keycloak_admin_base

REALM = "controlplane"
REQUIRED_CLIENTS = frozenset({
    "controlplane-frontend",
    "hypermesh-native",
    "hypermesh-host-setup",
    "s3rch-web",
})
REQUIRED_BROKERS = frozenset({"microsoft", "github", "google"})
REQUIRED_MAPPER_NAMES = {
    "microsoft": frozenset({"microsoft-email", "microsoft-tenant"}),
    "github": frozenset({"github-email", "github-provider"}),
    "google": frozenset({"google-email", "google-hosted-domain"}),
}


def admin_token(base: str, username: str, password: str) -> str:
    base = keycloak_admin_base(base)
    data = urllib.parse.urlencode({
        "grant_type": "password",
        "client_id": "admin-cli",
        "username": username,
        "password": password,
    }).encode()
    request = urllib.request.Request(
        f"{base.rstrip('/')}/realms/master/protocol/openid-connect/token",
        data=data,
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        body = json.loads(response.read())
    token = body.get("access_token")
    if not token:
        raise ValueError("admin token refused")
    return str(token)


def admin_get(base: str, token: str, path: str):
    base = keycloak_admin_base(base)
    request = urllib.request.Request(
        f"{base}/admin/realms/{REALM}{path}",
        headers={"Authorization": f"Bearer {token}"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            raw = response.read(2_000_000)
    except urllib.error.HTTPError as exc:
        raise ValueError(f"admin read failed: {path} HTTP {exc.code}") from None
    except OSError as exc:
        raise ValueError(f"admin read failed: {path}") from exc
    return json.loads(raw) if raw else None


def verify(base: str, username: str, password: str) -> None:
    base = keycloak_admin_base(base)
    token = admin_token(base, username, password)
    realm = admin_get(base, token, "")
    if realm.get("realm") != REALM or realm.get("enabled") is not True:
        raise ValueError("controlplane realm missing or disabled")
    clients = admin_get(base, token, "/clients")
    ids = {
        row.get("clientId")
        for row in clients
        if isinstance(row, dict) and row.get("clientId")
    }
    missing = REQUIRED_CLIENTS - ids
    if missing:
        raise ValueError(f"missing clients: {sorted(missing)}")
    for alias in REQUIRED_BROKERS:
        provider = admin_get(base, token, f"/identity-provider/instances/{alias}")
        if not isinstance(provider, dict) or provider.get("alias") != alias:
            raise ValueError(f"missing broker {alias}")
        mappers = admin_get(base, token, f"/identity-provider/instances/{alias}/mappers") or []
        names = {row.get("name") for row in mappers if isinstance(row, dict)}
        broker_missing = REQUIRED_MAPPER_NAMES[alias] - names
        if broker_missing:
            raise ValueError(f"{alias} missing mappers: {sorted(broker_missing)}")
    frontend = next(
        row for row in clients if row.get("clientId") == "controlplane-frontend"
    )
    internal_id = frontend["id"]
    protocol = admin_get(base, token, f"/clients/{internal_id}/protocol-mappers/models") or []
    claim_names = {row.get("name") for row in protocol if isinstance(row, dict)}
    if not claim_names:
        raise ValueError("frontend protocol mappers missing")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=os.environ.get("KEYCLOAK_INTERNAL_URL", ""))
    parser.add_argument("--username", default=os.environ.get("KC_BOOTSTRAP_ADMIN_USERNAME", ""))
    parser.add_argument("--password", default=os.environ.get("KC_BOOTSTRAP_ADMIN_PASSWORD", ""))
    args = parser.parse_args()
    if not args.base_url or not args.username or not args.password:
        parser.error("admin endpoint and credentials required")
    verify(args.base_url, args.username, args.password)
    print(json.dumps({"status": "ok"}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
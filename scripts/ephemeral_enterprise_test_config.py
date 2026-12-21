#!/usr/bin/env python3
"""Write disposable enterprise profile env files for ephemeral Compose/Helm CI."""
import argparse
import secrets
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import urlparse

_EPHEMERAL_GATEWAY_TICKET_PUBLIC_KEY_B64 = "ntk8AdzTWBZUGOoEiWX8lli5l07gHHzxwZjrm57KCY0="

SERVICE_ENV_FILES = (
    "portal",
    "edge",
    "auth",
    "user",
    "acl",
    "storage",
    "gateway",
    "plane",
    "payment",
    "verification",
    "s3rch-web",
    "hyperme-web",
)


def _allowed_ci_host(host: str) -> bool:
    if host in {"keycloak", "localhost"}:
        return True
    try:
        address = ip_address(host)
    except ValueError:
        return False
    return address.is_loopback or address.is_private or address.is_link_local


def assert_ci_issuer_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "http":
        raise ValueError("CI issuer URLs must use plain http against a disposable local issuer")
    if parsed.username or parsed.password:
        raise ValueError("CI issuer URLs must not embed credentials")
    host = parsed.hostname
    if not host or not _allowed_ci_host(host):
        raise ValueError(f"CI issuer host is not permitted: {host!r}")


def jwks_url_for_issuer(issuer: str) -> str:
    assert_ci_issuer_url(issuer)
    return issuer.rstrip("/") + "/protocol/openid-connect/certs"


def write_env(directory: Path, name: str, values: dict[str, str]) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{name}.env"
    path.write_text("".join(f"{key}={value}\n" for key, value in values.items()) + "\n")


def materialize(config_dir: Path, issuer: str, database_url: str, *, discovery_issuer: str | None = None) -> None:
    assert_ci_issuer_url(issuer)
    if discovery_issuer:
        assert_ci_issuer_url(discovery_issuer)
    jwks_url = jwks_url_for_issuer(issuer)
    plane_origin = "http://plane:8000"
    shared_oidc = {
        "KEYCLOAK_ISSUER": issuer,
        "KEYCLOAK_JWKS_URL": jwks_url,
    }
    exchange_secret = secrets.token_hex(32)
    gateway_secret = secrets.token_hex(32)
    api_keys_internal_token = secrets.token_hex(32)
    for service in SERVICE_ENV_FILES:
        lines = dict(shared_oidc)
        if service == "plane":
            lines.update(
                {
                    "DATABASE_URL": database_url,
                    "ACCOUNTING_BACKEND": "none",
                    "ACCOUNTING_DATABASE_URL": database_url,
                    "USER_SCOPED_AUTHORITY_REQUIRED": "1",
                }
            )
        elif service in {"auth", "user", "acl", "storage", "payment", "verification"}:
            lines.update({"HYPERMESH_PLANE_URL": plane_origin, "PLANE_SERVICE_URL": plane_origin})
        elif service == "edge":
            lines.update(
                {
                    "API_KEY_EXCHANGE_JWT_SECRET": exchange_secret,
                    "CPEDGE_AUTH_SERVICE_URL": "http://auth:8000",
                    "CPEDGE_USER_SERVICE_URL": "http://user:8000",
                    "CPEDGE_API_KEYS_SERVICE_URL": "http://auth:8000",
                    "CPEDGE_STORAGE_SERVICE_URL": "http://storage:8000",
                    "CPEDGE_HYPERMESH_SERVICE_URL": "http://gateway:8000",
                }
            )
        elif service == "gateway":
            lines.update(
                {
                    "PORT": "8000",
                    "FASTAPI_ENV": "production",
                    "API_KEY_EXCHANGE_JWT_SECRET": exchange_secret,
                    "API_KEYS_INTERNAL_TOKEN": api_keys_internal_token,
                    "HYPERMESH_TICKET_ED25519_PUBLIC_KEY": _EPHEMERAL_GATEWAY_TICKET_PUBLIC_KEY_B64,
                    "HYPERMESH_GATEWAY_SERVICE_SECRET": gateway_secret,
                    "HYPERMESH_API_KEYS_URL": "http://auth:8000",
                    "HYPERMESH_REQUIRE_KEY_VALIDATE": "0",
                    "HYPERMESH_WG_APPLY": "0",
                    "HYPERMESH_ASSIGNMENT_REFRESH_S": "0",
                }
            )
        elif service == "portal":
            lines.update(
                {
                    "PORTAL_INTERNAL_PLANE_URL": plane_origin,
                    "AUTH_KEYCLOAK_ISSUER": issuer,
                    "AUTH_KEYCLOAK_ID": "minimum-owner",
                }
            )
        write_env(config_dir, service, lines)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config-dir", required=True, type=Path)
    parser.add_argument("--issuer", required=True)
    parser.add_argument("--discovery-issuer", default=None)
    parser.add_argument("--database-url", required=True)
    args = parser.parse_args(argv)
    materialize(
        args.config_dir.resolve(),
        args.issuer,
        args.database_url,
        discovery_issuer=args.discovery_issuer,
    )


if __name__ == "__main__":
    main()
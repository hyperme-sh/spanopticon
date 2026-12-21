#!/usr/bin/env python3
"""Write disposable enterprise profile env files for ephemeral Compose/Helm CI."""
import argparse
import json
import secrets
from pathlib import Path
from urllib.request import urlopen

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


def discovery(issuer: str) -> dict:
    with urlopen(issuer.rstrip("/") + "/.well-known/openid-configuration", timeout=30) as response:
        return json.load(response)


def write_env(directory: Path, name: str, values: dict[str, str]) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{name}.env"
    path.write_text("".join(f"{key}={value}\n" for key, value in values.items()) + "\n")


def materialize(config_dir: Path, issuer: str, database_url: str, *, discovery_issuer: str | None = None) -> None:
    document = discovery(discovery_issuer or issuer)
    jwks_url = document["jwks_uri"]
    if discovery_issuer and discovery_issuer != issuer:
        jwks_url = jwks_url.replace(discovery_issuer.rstrip("/"), issuer.rstrip("/"), 1)
    plane_origin = "http://plane:8000"
    shared_oidc = {
        "KEYCLOAK_ISSUER": issuer,
        "KEYCLOAK_JWKS_URL": jwks_url,
    }
    exchange_secret = secrets.token_hex(32)
    gateway_secret = secrets.token_hex(32)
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
                    "HYPERMESH_GATEWAY_SERVICE_SECRET": gateway_secret,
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
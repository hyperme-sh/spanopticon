#!/usr/bin/env python3
"""Loopback-only HTTP helpers for disposable ephemeral CI scripts."""
from __future__ import annotations

import argparse
import json
import re
import shlex
import sys
import time
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.ephemeral_enterprise_test_config import assert_ci_issuer_url  # noqa: E402

_DOCKER_ENDPOINT = re.compile(r"^[\w.:-]+$")
_DISCOVERY_NAME = "discovery.json"


def assert_discovery_output(path: Path) -> Path:
    resolved = path.resolve()
    if resolved.name != _DISCOVERY_NAME:
        raise ValueError(f"unexpected output filename: {resolved.name!r}")
    if any(part == ".." for part in path.parts):
        raise ValueError("discovery output path must not traverse parents")
    return resolved


def assert_docker_endpoint(endpoint: str) -> str:
    endpoint = endpoint.strip()
    if not endpoint or "://" in endpoint or "/" in endpoint:
        raise ValueError("docker endpoint must be host:port from docker port")
    if not _DOCKER_ENDPOINT.fullmatch(endpoint):
        raise ValueError(f"invalid docker endpoint: {endpoint!r}")
    return endpoint


def issuer_urls_for_endpoint(endpoint: str) -> tuple[str, str]:
    endpoint = assert_docker_endpoint(endpoint)
    external_issuer = f"http://{endpoint}/realms/minimum"  # NOSONAR - disposable loopback issuer in CI
    discovery_url = external_issuer + "/.well-known/openid-configuration"
    assert_ci_issuer_url(external_issuer)
    assert_ci_issuer_url(discovery_url)
    return discovery_url, external_issuer


def fetch_openid_configuration(discovery_url: str, expected_issuer: str, output: Path) -> None:
    assert_ci_issuer_url(discovery_url)
    assert_ci_issuer_url(expected_issuer)
    output = assert_discovery_output(output)
    with urlopen(discovery_url, timeout=30) as response:  # NOSONAR - host allowlisted above
        document = json.load(response)
    issuer = document.get("issuer")
    if issuer != expected_issuer:
        raise ValueError(f"OpenID issuer mismatch: expected {expected_issuer!r}, got {issuer!r}")
    output.write_text(json.dumps(document))


def probe_loopback_port(port: int, path: str, *, timeout: float = 20) -> None:
    if port < 1 or port > 65535:
        raise ValueError(f"invalid loopback port: {port}")
    if not path.startswith("/"):
        raise ValueError("probe path must start with /")
    url = f"http://127.0.0.1:{port}{path}"  # NOSONAR - loopback-only ephemeral CI probe
    assert_ci_issuer_url(url)
    with urlopen(url, timeout=timeout) as response:  # NOSONAR - loopback-only CI probe
        if response.status >= 400:
            raise RuntimeError(f"HTTP probe failed with status {response.status} for {url}")


def bootstrap_keycloak(
    docker_endpoint: str,
    discovery_output: Path,
    *,
    issuer_host: str,
    max_attempts: int,
) -> dict[str, str]:
    discovery_url, external_issuer = issuer_urls_for_endpoint(docker_endpoint)
    discovery_output = assert_discovery_output(discovery_output)
    last_error: Exception | None = None
    for _ in range(max_attempts):
        try:
            fetch_openid_configuration(discovery_url, external_issuer, discovery_output)
            break
        except (OSError, ValueError, json.JSONDecodeError) as error:
            last_error = error
            time.sleep(2)
    else:
        raise RuntimeError("Keycloak discovery never became ready") from last_error
    internal_issuer = f"http://{issuer_host}/realms/minimum"  # NOSONAR - docker-network issuer for CI
    assert_ci_issuer_url(internal_issuer)
    return {
        "EPHEMERAL_ISSUER": internal_issuer,
        "EPHEMERAL_ISSUER_EXTERNAL": external_issuer,
    }


def emit_exports(values: dict[str, str]) -> None:
    for key, value in values.items():
        print(f"export {key}={shlex.quote(value)}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    bootstrap = sub.add_parser("bootstrap-keycloak", help="Wait for Keycloak discovery and print exports")
    bootstrap.add_argument("--docker-endpoint", required=True)
    bootstrap.add_argument("--discovery-output", required=True, type=Path)
    bootstrap.add_argument("--issuer-host", default="keycloak:8080")
    bootstrap.add_argument("--max-attempts", type=int, default=45)

    probe = sub.add_parser("probe-loopback", help="GET a loopback CI health endpoint")
    probe.add_argument("--port", type=int, required=True)
    probe.add_argument("--path", default="/api/v1/health/")
    probe.add_argument("--timeout", type=float, default=20)

    args = parser.parse_args(argv)
    if args.command == "bootstrap-keycloak":
        emit_exports(
            bootstrap_keycloak(
                args.docker_endpoint,
                args.discovery_output,
                issuer_host=args.issuer_host,
                max_attempts=args.max_attempts,
            )
        )
    elif args.command == "probe-loopback":
        probe_loopback_port(args.port, args.path, timeout=args.timeout)


if __name__ == "__main__":
    main(sys.argv[1:])
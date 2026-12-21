#!/usr/bin/env python3
"""Loopback-only HTTP helpers for disposable ephemeral CI scripts."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.ephemeral_enterprise_test_config import assert_ci_issuer_url  # noqa: E402


def fetch_openid_configuration(discovery_url: str, expected_issuer: str, output: Path) -> None:
    assert_ci_issuer_url(discovery_url)
    assert_ci_issuer_url(expected_issuer)
    with urlopen(discovery_url, timeout=30) as response:
        document = json.load(response)
    issuer = document.get("issuer")
    if issuer != expected_issuer:
        raise ValueError(f"OpenID issuer mismatch: expected {expected_issuer!r}, got {issuer!r}")
    output.write_text(json.dumps(document))


def probe_loopback(url: str, *, timeout: float = 20) -> None:
    assert_ci_issuer_url(url)
    with urlopen(url, timeout=timeout) as response:
        if response.status >= 400:
            raise RuntimeError(f"HTTP probe failed with status {response.status} for {url}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    fetch = sub.add_parser("fetch-discovery", help="Download OpenID discovery and verify issuer")
    fetch.add_argument("--url", required=True)
    fetch.add_argument("--expected-issuer", required=True)
    fetch.add_argument("--output", required=True, type=Path)

    probe = sub.add_parser("probe", help="GET a loopback/private CI URL")
    probe.add_argument("--url", required=True)
    probe.add_argument("--timeout", type=float, default=20)

    args = parser.parse_args(argv)
    if args.command == "fetch-discovery":
        fetch_openid_configuration(args.url, args.expected_issuer, args.output)
    elif args.command == "probe":
        probe_loopback(args.url, timeout=args.timeout)


if __name__ == "__main__":
    main(sys.argv[1:])
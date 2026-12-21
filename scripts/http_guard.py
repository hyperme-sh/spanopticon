"""Bounded HTTPS client targets for CI scripts."""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request

_HYPERME_HOST = re.compile(r"^(?:[a-z0-9-]+\.)*hyperme\.sh$", re.IGNORECASE)
_LOOPBACK = frozenset({"127.0.0.1", "localhost"})


def keycloak_admin_base(value: str) -> str:
    parsed = urllib.parse.urlsplit((value or "").strip())
    if not parsed.scheme or not parsed.netloc or parsed.params or parsed.query or parsed.fragment:
        raise ValueError("exact admin base URL required")
    host = parsed.hostname or ""
    if parsed.scheme == "https" and _HYPERME_HOST.fullmatch(host):
        return f"{parsed.scheme}://{parsed.netloc}".rstrip("/")
    if parsed.scheme == "http" and host in _LOOPBACK:
        return f"{parsed.scheme}://{parsed.netloc}".rstrip("/")
    raise ValueError("admin base host refused")


def https_json(url: str, *, timeout: float = 15, allowed_hosts: re.Pattern[str] | None = None):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("https url required")
    pattern = allowed_hosts or _HYPERME_HOST
    if not pattern.fullmatch(parsed.hostname):
        raise ValueError("https host refused")
    request = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read(65536))
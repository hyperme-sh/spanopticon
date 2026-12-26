"""Run docker compose health probes on the stacks TEST plane VM over SSH."""
from __future__ import annotations

import re
import ipaddress
import os
import subprocess
import tempfile
from pathlib import Path

from scripts.test_vm_nightly.targets import COMPOSE_PROJECT


_UNHEALTHY = re.compile(r"\b(unhealthy|exited|dead|restarting)\b", re.IGNORECASE)


def address(value):
    user, separator, host = value.partition("@")
    if user != "azureuser" or not separator:
        raise ValueError("invalid TEST endpoint")
    return str(ipaddress.IPv4Address(host))


def remote_probe(env, name):
    """Both hops use pinned keys. The router relays only to the TEST guest."""
    target = address(env["STACKS_TEST_SSH_TARGET"])
    jump = address(env["STACKS_TEST_JUMP_HOST"])
    with tempfile.TemporaryDirectory(dir=env.get("RUNNER_TEMP")) as tmp:
        root = Path(tmp)
        (root / "known_hosts").write_text(env["STACKS_TEST_KNOWN_HOSTS"].strip() + "\n")
        with open(root / "identity", "x", opener=lambda path, flags: os.open(path, flags, 0o600)) as key:
            key.write(env["TEST_SSH_KEY"].rstrip() + "\n")
        common = """User azureuser
BatchMode yes
IdentitiesOnly yes
IdentityFile ./identity
IdentityAgent none
StrictHostKeyChecking yes
GlobalKnownHostsFile /dev/null
UserKnownHostsFile ./known_hosts
ConnectTimeout 12
RequestTTY no
ClearAllForwardings yes
"""
        (root / "config").write_text(common + f"""Host span-router
    HostName {jump}
    HostKeyAlias span-router
Host span-test
    HostName {target}
    HostKeyAlias span-test
    ProxyCommand /usr/bin/ssh -F ./config span-router relay
""")
        return subprocess.check_output(
            ["/usr/bin/ssh", "-F", "./config", "span-test", name], cwd=root,
            env={"PATH": os.defpath}, stdin=subprocess.DEVNULL, text=True, timeout=85,
        )


def remote_compose_ps(env):
    return remote_probe(env, "compose-status")


def parse_compose_ps(output: str) -> None:
    lines = [line for line in output.splitlines() if line.strip()]
    if not lines:
        raise ValueError(f"compose project {COMPOSE_PROJECT} reported no services")
    for line in lines:
        _name, separator, status = line.partition("\t")
        if not separator or not status.strip():
            raise ValueError(f"compose status line refused: {line}")
        status_lower = status.strip().lower()
        if _UNHEALTHY.search(status_lower):
            raise ValueError(f"compose service unhealthy: {line}")
        if not (status_lower.startswith("up") or "running" in status_lower):
            raise ValueError(f"compose service unhealthy: {line}")


def assert_plane_services_running(env: dict) -> None:
    parse_compose_ps(remote_compose_ps(env))
"""Run docker compose health probes on the stacks TEST plane VM over SSH."""
from __future__ import annotations

import re
import ipaddress
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from scripts.test_vm_nightly.targets import COMPOSE_PROJECT


_UNHEALTHY = re.compile(r"\b(unhealthy|exited|dead|restarting)\b", re.IGNORECASE)


def address(value):
    user, separator, host = value.partition("@")
    if user != "azureuser" or not separator:
        raise ValueError("invalid TEST endpoint")
    return str(ipaddress.IPv4Address(host))


def _banner_timeout(error):
    return (error.returncode == 255 and not error.stdout and
            (error.stderr or "").splitlines() == [
                "Connection timed out during banner exchange",
                "Connection to UNKNOWN port 65535 timed out",
            ])


def remote_probe(env, name, *, startup_input=None):
    """Both hops use pinned keys. The router relays only to the TEST guest."""
    options = {"stdin": subprocess.DEVNULL, "stderr": subprocess.PIPE}
    if startup_input is not None:
        if name not in ("startup-user", "startup-auth", "startup-acl") or len(startup_input.encode()) > 256:
            raise ValueError("Invalid startup transport")
        options = {"input": startup_input, "stderr": subprocess.PIPE}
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
        command = ["/usr/bin/ssh", "-F", "./config", "span-test", name]
        try:
            return subprocess.check_output(
                command, cwd=root, env={"PATH": os.defpath}, text=True, timeout=85, **options,
            )
        except subprocess.CalledProcessError as error:
            if startup_input is not None:
                raise
            if not _banner_timeout(error):
                sys.stderr.write(error.stderr or "")
                raise
        print("TEST SSH banner timed out before probe execution. Retrying once.", file=sys.stderr)
        return subprocess.check_output(
            command, cwd=root, env={"PATH": os.defpath}, text=True, timeout=85, stdin=subprocess.DEVNULL,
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


def report_coturn(env: dict) -> None:
    raw = remote_probe(env, "coturn-inventory")
    if len(raw.strip()) > 1024:
        raise ValueError("oversized coturn inventory")
    inventory = json.loads(raw)
    if not isinstance(inventory, dict) or set(inventory) != {
        "running_coturn_images", "coturn_host_service_package",
    }:
        raise ValueError("invalid coturn inventory")
    images = inventory["running_coturn_images"]
    package = inventory["coturn_host_service_package"]
    if not isinstance(images, list) or not all(
        isinstance(image, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._/@:-]{0,511}", image)
        for image in images
    ):
        raise ValueError("invalid coturn images")
    if not isinstance(package, str) or not re.fullmatch(
        r"inactive|unknown|untracked|[0-9][A-Za-z0-9.+:~_-]*", package,
    ):
        raise ValueError("invalid coturn package")
    print(json.dumps(inventory, sort_keys=True), flush=True)


def check_registration_authority(env):
    if remote_probe(env, "host-registration-authority") != "host-registration-authority-confirmed\n":
        raise ValueError("TEST Host registration authority unavailable")


def assert_plane_services_running(env: dict) -> None:
    report_coturn(env)
    parse_compose_ps(remote_compose_ps(env))


def check_host_setup(env):
    """The guest checks grant confirmation, session lookup and negative controls."""
    if remote_probe(env, "host-setup") != "existing-host-confirmed\n":
        raise ValueError("TEST Host setup did not confirm existing membership")

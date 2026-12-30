"""Run docker compose health probes on the stacks TEST plane VM over SSH."""
from __future__ import annotations

from contextlib import contextmanager
import re
import select
import ipaddress
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from scripts.test_vm_nightly.targets import COMPOSE_PROJECT


_UNHEALTHY = re.compile(r"\b(unhealthy|exited|dead|restarting)\b", re.IGNORECASE)
BUDGET_READINESS_PROBE = "payment-budget-readiness"


def address(value):
    user, separator, host = value.partition("@")
    if user != "azureuser" or not separator:
        raise ValueError("invalid TEST endpoint")
    return str(ipaddress.IPv4Address(host))


@contextmanager
def ssh_workspace(env, name):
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
        yield root, command


@contextmanager
def integration_lock(env):
    """Keep stdin open for the entire hourly suite. EOF releases the guest flock."""
    with ssh_workspace(env, "integration-lock") as (root, command):
        with subprocess.Popen(command, cwd=root, env={"PATH": os.defpath},
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as session:
            try:
                if not select.select([session.stdout], [], [], 1900)[0]:
                    raise TimeoutError("TEST Compose access timed out")
                if session.stdout.readline(64) != b"integration-ready\n":
                    raise RuntimeError("TEST Compose lock unavailable")
                print("TEST shared Compose lock acquired", flush=True)
                yield
                if session.poll() is not None:
                    raise RuntimeError("TEST Compose lock lost")
                session.stdin.close()
                if session.wait(timeout=15):
                    raise RuntimeError("TEST Compose lock session failed")
                print("TEST shared Compose lock released", flush=True)
            finally:
                if session.poll() is None:
                    session.kill()


def remote_probe(env, name, *, startup_input=None):
    """Both hops use pinned keys. The router relays only to the TEST guest."""
    options = {"stdin": subprocess.DEVNULL}
    if startup_input is not None:
        if name not in ("startup-user", "startup-auth", "startup-acl") or len(startup_input.encode()) > 256:
            raise ValueError("Invalid startup transport")
        options = {"input": startup_input, "stderr": subprocess.PIPE}
    with ssh_workspace(env, name) as (root, command):
        if name == "pricing-http":
            try:
                first = subprocess.run(
                    command, cwd=root, env={"PATH": os.defpath}, text=True, timeout=85,
                    capture_output=True, check=False, **options,
                )
            except subprocess.TimeoutExpired as error:
                if error.stderr:
                    sys.stderr.write(error.stderr.decode(errors="replace"))
                raise
            sys.stderr.write(first.stderr)
            if (first.returncode != 255 or first.stdout or
                    "Connection timed out during banner exchange" not in first.stderr.splitlines()):
                first.check_returncode()
                return first.stdout
            print("Pricing SSH banner timed out. Retrying once.", flush=True)
        return subprocess.check_output(
            command, cwd=root, env={"PATH": os.defpath}, text=True, timeout=85, **options,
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


def check_payment_budget_readiness(env: dict) -> None:
    if remote_probe(env, BUDGET_READINESS_PROBE) != "budget-readiness-verified\n":
        raise ValueError("Payment budget writer readiness unavailable")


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
    check_payment_budget_readiness(env)


def check_host_setup(env):
    """The guest checks grant confirmation, session lookup and negative controls."""
    if remote_probe(env, "host-setup") != "existing-host-confirmed\n":
        raise ValueError("TEST Host setup did not confirm existing membership")
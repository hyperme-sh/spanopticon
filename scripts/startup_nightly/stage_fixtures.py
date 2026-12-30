"""Resolve isolated, declared TEST inputs after workflow authorization."""
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
from urllib.parse import urlencode
from urllib.request import Request, ProxyHandler, build_opener

from scripts.ci_scheduler.startup_gate import require_startup_nightly
from scripts.startup_nightly.login import login
from startup.command import NoRedirect
from startup.contract import validate
from startup.consumer_nightly import validate_targets

VAULT = "kv-fyber-eus2-cg47"
ISSUER = "https://auth.test.hyperme.sh"
BASE = {"user", "auth", "acl", "observer", "mapping_p384", "owner_password", "owner_otp"}
CONTROL_SLOT = "test-fixture-startup-gateway-control-key"
CONSUMERS = {"same_email_password", "same_email_otp", "consumer_key"}


def read_secret(name):
    result = subprocess.run(
        ["az", "keyvault", "secret", "show", "--vault-name", VAULT, "--name", name,
         "--query", "value", "--output", "json", "--only-show-errors"],
        capture_output=True, timeout=30, check=True,
    )
    value = json.loads(result.stdout)
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Missing TEST owner credential")
    return value


def consumer_fields(fixture):
    # A single version supplies both the credential and its public owner IDs.
    name = fixture["runtime"]["consumer_key"]
    if name != "test-fixture-startup-consumer-key":
        raise ValueError("Unexpected consumer credential")
    result = subprocess.run(
        ["az", "keyvault", "secret", "show", "--vault-name", VAULT, "--name", name,
         "--query", "{key:value,metadata:tags}", "--output", "json", "--only-show-errors"],
        capture_output=True, timeout=30, check=True,
    )
    record = json.loads(result.stdout)
    raw = record["key"]
    metadata = record["metadata"] or {}
    if not isinstance(metadata, dict) or any(not k.startswith("startup_") for k in metadata):
        raise ValueError("Invalid TEST target metadata")
    fields = {k.removeprefix("startup_"): v for k, v in metadata.items()}
    return fields, raw


def consumer_record(fixture, mapping):
    fields, raw = consumer_fields(fixture)
    targets = validate_targets(fixture.get("targets", fields), mapping)
    if fields and fields != targets:
        raise ValueError("TEST consumer target drift")
    if (not isinstance(raw, str) or not re.fullmatch(r"[a-f0-9]{16}\.[A-Za-z0-9_-]{43}", raw)
            or raw.split(".")[0] != targets["key_prefix"]):
        raise ValueError("Consumer credential mismatch")
    return targets, raw


class ControlUnavailable(ValueError):
    """Only fixed reason strings may reach the nightly log."""


def control_key(names, renter):
    if names.get("gateway_control_key") != CONTROL_SLOT:
        raise ControlUnavailable("slot undeclared")
    try:
        raw = read_secret(CONTROL_SLOT)
    except subprocess.TimeoutExpired:
        raise ControlUnavailable("vault timeout") from None
    except subprocess.SubprocessError:
        raise ControlUnavailable("vault read failed") from None
    except ValueError:
        raise ControlUnavailable("invalid vault response") from None
    if not re.fullmatch(r"[a-f0-9]{16}\.[A-Za-z0-9_-]{43}", raw):
        raise ControlUnavailable("invalid key format")
    if raw.split(".")[0] == renter.split(".")[0]:
        raise ControlUnavailable("same prefix as renter")
    return raw


def observe_token(secret):
    body = urlencode({"client_id": "startup-nightly-reader", "client_secret": secret,
                      "grant_type": "client_credentials"}).encode()
    request = Request(ISSUER + "/realms/controlplane/protocol/openid-connect/token", data=body)
    with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=20) as response:
        return json.loads(response.read(32768))["access_token"]


def stage(env):
    suite = env["NIGHTLY_SUITE"]
    consumers = suite == "startup-consumers"
    if suite not in {"startup-identity", "startup-consumers"}:
        raise ValueError("Invalid suite")
    require_startup_nightly(env, suite=suite)
    fixture = json.loads(env["STARTUP_TEST_FIXTURES"])
    if (env["STARTUP_KEY_VAULT"] != VAULT or env["KEYCLOAK_INTERNAL_URL"] != ISSUER
            or fixture["environment"] != "test" or fixture["version"] != 1):
        raise ValueError("Expected TEST topology")
    names = fixture["runtime"]
    expected = {k: "test-fixture-startup-" + k.replace("_", "-") for k in BASE | CONSUMERS}
    if names not in (expected, dict(expected, gateway_control_key=CONTROL_SLOT)):
        raise ValueError("Undeclared startup secrets")
    origins = fixture["origins"]
    if (set(fixture["consumers"]) != {"keys", "marketplace", "plane", "gateway"}
            or origins != {k: "https://api.test.hyperme.sh" if k != "user" else "https://user.test.hyperme.sh"
                           for k in ("user", "auth", "acl", *fixture["consumers"])}):
        raise ValueError("Invalid TEST origins")
    tmp = Path(env["TMPDIR"]).resolve(strict=True)
    if (tmp.parent != Path("/dev/shm") or not tmp.name.startswith("span-startup.")
            or tmp.stat().st_uid != os.geteuid() or stat.S_IMODE(tmp.stat().st_mode) != 0o700):
        raise ValueError("Expected a private memory-backed job directory")
    root = tmp / "startup-owner-fixture"
    root.mkdir(mode=0o700)

    def write(name, value):
        # The existing owner commands require single-link regular files.
        # Never persist credentials on the self-hosted runner's workspace disk.
        path = root / name
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
        try:
            data = value.encode()
            if os.write(fd, data) != len(data):
                raise OSError("Incomplete in-memory fixture")
        finally:
            os.close(fd)
        return str(path)

    try:
        mapping = validate(json.loads(read_secret(names["mapping_p384"])))
        owner = fixture["identities"][0]
        if (mapping["binding"]["version"] != 2 or mapping["owner"]["tenant_id"] != fixture["tenant_id"]
                or mapping["binding"]["oidc"]["subject"] != owner["subject"]
                or mapping["binding"]["oidc"]["broker_subject"] != owner["broker_subject"]):
            raise ValueError("Unexpected TEST identity")
        if consumers:
            try:
                targets, raw = consumer_record(fixture, mapping)
            except (ValueError, KeyError, TypeError, subprocess.SubprocessError):
                print("startup-consumers: deployed targets unavailable or inconsistent", flush=True)
                raise
        config = {"STARTUP_IDENTITY_CONFIG_FILE": write("mapping.json", json.dumps(mapping))}
        for key in ("user", "auth", "acl"):
            config[f"STARTUP_{key.upper()}_URL"] = origins[key]
            config[f"STARTUP_{key.upper()}_TOKEN_FILE"] = write(key, read_secret(names[key]))
        config["STARTUP_KEYCLOAK_ADMIN_TOKEN_FILE"] = write("observer", observe_token(read_secret(names["observer"])))
        def broker(index, prefix):
            return login(env["KEYCLOAK_INTERNAL_URL"], fixture["identities"][index],
                         read_secret(names[prefix + "_password"]), read_secret(names[prefix + "_otp"]))

        document = {"owner": "hyperme-sh/spanopticon", "isolated": True, "environment": config,
                    "foreign_organization_id": fixture["foreign_organization_id"],
                    "state_dir": str(root / "state"), "broker_token_file": write("broker", broker(0, "owner"))}
        if consumers:
            document.update(consumer_urls={key: origins[key] for key in fixture["consumers"]},
                            targets=targets,
                            same_email_token_file=write("same_email", broker(1, "same_email")),
                            consumer_key_file=write("consumer_key", raw))
            try:
                control = control_key(names, raw)
            except ControlUnavailable as reason:
                # Preserve all other startup checks. Gateway requires a positive control.
                print(f"startup-consumers: Gateway control unavailable ({reason})", flush=True)
            else:
                document["gateway_control_file"] = write("gateway_control", control)
        write("consumers.json" if consumers else "fixture.json", json.dumps(document))
        return root
    except BaseException:
        shutil.rmtree(root)
        raise


if __name__ == "__main__":
    try:
        stage(os.environ)
    except Exception:
        raise SystemExit("Unable to resolve the declared TEST startup fixture") from None

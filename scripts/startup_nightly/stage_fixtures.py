"""Resolve isolated, declared TEST inputs after workflow authorization."""
import json
import os
from pathlib import Path
import shutil
import subprocess
from urllib.parse import urlencode
from urllib.request import Request, ProxyHandler, build_opener

from scripts.ci_scheduler.startup_gate import require_startup_nightly
from startup.command import NoRedirect
from startup.contract import validate

VAULT = "kv-fyber-eus2-cg47"
ISSUER = "https://auth.test.hyperme.sh"
BASE = {"user", "auth", "acl", "observer", "mapping", "broker"}
CONSUMERS = {"same_email", "consumer_key", "targets"}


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
    if names != expected:
        raise ValueError("Undeclared startup secrets")
    origins = fixture["origins"]
    if (set(fixture["consumers"]) != {"keys", "marketplace", "plane", "gateway"}
            or origins != {k: "https://api.test.hyperme.sh" if k != "user" else "https://user.test.hyperme.sh"
                           for k in ("user", "auth", "acl", *fixture["consumers"])}):
        raise ValueError("Invalid TEST origins")
    tmp = env["TMPDIR"]
    if not tmp or tmp != env["RUNNER_TEMP"]:
        raise ValueError("Expected runner temporary directory")
    root = Path(tmp).resolve(strict=True) / "startup-owner-fixture"
    root.mkdir(mode=0o700)

    def write(name, value):
        path = root / name
        with open(path, "x", opener=lambda p, flags: os.open(p, flags, 0o600)) as stream:
            stream.write(value)
        return str(path)

    try:
        mapping = validate(json.loads(read_secret(names["mapping"])))
        owner = fixture["identities"][0]
        if (mapping["binding"]["version"] != 2 or mapping["owner"]["tenant_id"] != fixture["tenant_id"]
                or mapping["binding"]["oidc"]["subject"] != owner["subject"]
                or mapping["binding"]["oidc"]["broker_subject"] != owner["broker_subject"]):
            raise ValueError("Unexpected TEST identity")
        config = {"STARTUP_IDENTITY_CONFIG_FILE": write("mapping.json", json.dumps(mapping))}
        for key in ("user", "auth", "acl"):
            config[f"STARTUP_{key.upper()}_URL"] = origins[key]
            config[f"STARTUP_{key.upper()}_TOKEN_FILE"] = write(key, read_secret(names[key]))
        config["STARTUP_KEYCLOAK_ADMIN_TOKEN_FILE"] = write("observer", observe_token(read_secret(names["observer"])))
        document = {"owner": "hyperme-sh/spanopticon", "isolated": True, "environment": config,
                    "foreign_organization_id": fixture["foreign_organization_id"],
                    "state_dir": str(root / "state"), "broker_token_file": write("broker", read_secret(names["broker"]))}
        if consumers:
            document.update(consumer_urls={key: origins[key] for key in fixture["consumers"]},
                            targets=json.loads(read_secret(names["targets"])),
                            same_email_token_file=write("same_email", read_secret(names["same_email"])),
                            consumer_key_file=write("consumer_key", read_secret(names["consumer_key"])))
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

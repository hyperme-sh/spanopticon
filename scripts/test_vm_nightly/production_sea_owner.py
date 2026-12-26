"""Run only inside the disposable production Keycloak owner job."""
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
from urllib.parse import quote
from urllib.request import build_opener, HTTPRedirectHandler, ProxyHandler, Request
from uuid import UUID, uuid4

from scripts.ci_scheduler.authorize import authorize

ROOT = Path(__file__).resolve().parents[2]
MOUNT = Path("/run/keycloak-owner")
MARKER = "s3rchProductionCanary"
ACTOR = re.compile(r"sea-canary-[a-f0-9]{32}@example\.invalid")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def api(path, method="GET", body=None):
    host = (MOUNT / "host").read_text().strip()
    if not re.fullmatch(r"ca-prod-keycloak-spano-eus2\.[a-z0-9-]+\.eastus2\.azurecontainerapps\.io", host):
        raise ValueError("Unexpected private issuer")
    token = (MOUNT / "token").read_text().strip()
    request = Request(f"https://{host}/admin/realms/controlplane/{path}", method=method,
                      data=None if body is None else json.dumps(body).encode(),
                      headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=10) as response:
        if response.status != {"POST": 201, "GET": 200, "DELETE": 204, "PUT": 204}[method]:
            raise RuntimeError("Owner request failed")
        if method == "GET":
            return json.load(response)
        return None


def preflight():
    callbacks = [origin + path for origin in ("https://s3r.ch", "https://www.s3r.ch")
                 for path in ("/", "/contacts", "/contacts/", "/feed", "/feed/", "/feed/squad",
                              "/feed/squad/", "/forum", "/forum/", "/identity/devices",
                              "/identity/devices/", "/media", "/media/")]
    client, = api("clients?clientId=s3rch-web")
    path = "clients/" + str(UUID(client["id"]))
    live = api(path)
    audience, = [m for m in api(path + "/protocol-mappers/models")
                 if m.get("config", {}).get("included.custom.audience") == "s3rch-sea-enrollment"]
    if not (live["clientId"] == "s3rch-web" and live["publicClient"] and live["enabled"]
            and live["standardFlowEnabled"] and not live["directAccessGrantsEnabled"]
            and not live["implicitFlowEnabled"] and not live["serviceAccountsEnabled"]
            and live["attributes"]["pkce.code.challenge.method"] == "S256"
            and sorted(live["redirectUris"]) == sorted(callbacks)
            and set(live["webOrigins"]) == {"https://s3r.ch", "https://www.s3r.ch"}
            and audience["protocolMapper"] == "oidc-audience-mapper"
            and audience["config"]["access.token.claim"] == "true"
            and audience["config"]["id.token.claim"] == "false"):
        raise ValueError("Production browser client is not ready")


def owned_path(row):
    name = row["username"]
    if (not ACTOR.fullmatch(name) or row["email"] != name
            or row["attributes"].get(MARKER) != ["forum"]):
        raise ValueError("Unrecognized account")
    return "users/" + str(UUID(row["id"]))


def retire(rows):
    failed = False
    for row in rows:
        try:
            path = owned_path(row)
            live = api(path)
            if owned_path(live) != path or live["username"] != row["username"]:
                raise ValueError("Identity changed")
            api(path, "PUT", {"enabled": False})
            api(path, "DELETE")
        except Exception:
            failed = True
    if failed:
        raise RuntimeError("Canary retirement incomplete")


def create(owned):
    name = f"sea-canary-{uuid4().hex}@example.invalid"
    password = secrets.token_urlsafe(40) + "Aa1!"
    api("users", "POST", {"username": name, "email": name, "emailVerified": True,
        "firstName": "Forum", "lastName": "Canary",
        "enabled": False, "attributes": {MARKER: ["forum"]},
        "credentials": [{"type": "password", "temporary": False, "value": password}]})
    row, = api("users?exact=true&username=" + quote(name, safe=""))
    if row["username"] != name:
        raise ValueError("Unexpected username")
    owned.append(row)
    path = owned_path(row)
    roles = api(path + "/role-mappings")
    # Keycloak normally assigns a composite realm default on creation.
    defaults = roles.get("realmMappings", [])
    if [role["name"] for role in defaults] == ["default-roles-controlplane"]:
        api(path + "/role-mappings/realm", "DELETE", defaults)
        roles = api(path + "/role-mappings")
    if (row["enabled"] or api(path + "/groups") or roles.get("clientMappings")
            or roles.get("realmMappings") or row.get("requiredActions")):
        raise ValueError("Expected an unprivileged account")
    api(path, "PUT", {"enabled": True})
    return {"username": name, "password": password}


def run(retire_only=False):
    occurrence = os.environ.get("CI_SCHEDULER_OCCURRENCE")
    approved = (ROOT / "scripts/test_vm_nightly/production-occurrence.txt").read_text().strip()
    if not occurrence or occurrence != approved or not re.fullmatch(r"spanopticon-integration-[0-9]{8}T[0-9]{2}07Z", approved):
        raise RuntimeError("Disabled")
    if not retire_only:
        authorize()
    # Serialized workflow. Reap marked subjects after interrupted runs before issuing new ones.
    retire(api("users?q=" + MARKER + "%3Aforum&briefRepresentation=false&max=100"))
    if retire_only:
        return
    preflight()
    owned = []
    try:
        actors = [create(owned) for _ in range(4)]
        image = (MOUNT / "browser-image-id").read_text().strip()
        if not re.fullmatch("sha256:[a-f0-9]{64}", image):
            raise ValueError("Invalid browser image")
        subprocess.run(["docker", "run", "--pull=never", "--rm", "-i", "--read-only",
                        "--cap-drop=ALL", "--security-opt=no-new-privileges", "--user=1000:1000",
                        "--tmpfs=/tmp:rw,nosuid,nodev,size=1g", "--env=HOME=/tmp",
                        "--volume", f"{ROOT}/browser-spec:/app/scripts:ro",
                        "--entrypoint=node", image, "/app/scripts/production-sea.mjs"],
                       input=json.dumps(actors).encode(), check=True, timeout=480)
    finally:
        retire(owned)


if __name__ == "__main__":
    try:
        run(retire_only=sys.argv[1:] == ["--retire"])
    except Exception:
        sys.exit("Production verification or retirement failed. Check the Keycloak owner job.")

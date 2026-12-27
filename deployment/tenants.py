"""Render operator-owned tenant declarations for isolated realm and portal installations."""
import argparse
import base64
import json
import ipaddress
import os
from pathlib import Path
import re
from urllib.parse import urlsplit
from uuid import UUID

from deployment.artifact_files import new_output, open_directory, open_regular, write_new
from deployment.product_overlay import validate_tenant_version
from deployment.shared_issuer import bind_shared_issuer


def identifier(value):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", value):
        raise ValueError("Invalid deployment identifier")
    return value


def https(value, origin=False):
    url = urlsplit(value)
    if (url.scheme != "https" or not url.hostname or url.username is not None or url.password is not None
            or url.fragment or url.query or (origin and url.path) or any(c.isspace() for c in value)):
        raise ValueError("Expected an HTTPS origin or endpoint")
    if origin:
        host = url.hostname.lower()
        if ":" in host:
            host = f"[{host}]"
        port = url.port
        return "https://" + host + (f":{port}" if port is not None and port != 443 else "")
    return value


def compatibility_line(plane):
    """A declaration check. The transport must authenticate the remote advertisement."""
    repo = plane["repository"]
    if not re.fullmatch(r"[a-z0-9][a-z0-9.-]*/[a-z0-9][a-z0-9.-]*", repo):
        raise ValueError("Invalid plane repository")
    if "compatibility_line" in plane:
        line = plane["compatibility_line"]
        if "version" in plane or not isinstance(line, str) or not re.fullmatch(
                r"0\.(0|[1-9][0-9]*)|[1-9][0-9]*", line):
            raise ValueError("Expected a unique stable plane compatibility line")
        compatible = tuple(map(int, line.split(".")))
    else:
        version = plane["version"]
        if not re.fullmatch(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", version):
            raise ValueError("Expected a stable plane version")
        major, minor, _ = map(int, version.split("."))
        compatible = (major, minor) if major == 0 else (major,)
    protocol = plane["protocol_version"]
    if type(protocol) is not int or protocol < 1:
        raise ValueError("Invalid peer protocol version")
    environment = identifier(plane["environment"])
    return environment, repo, compatible, protocol


def render(catalog, *, shared_realm=None):
    outputs, routes, versions = {}, {}, {}
    origins, realms = set(), set()
    for tenant in catalog["tenants"]:
        uid = str(UUID(tenant["id"]))
        name = tenant["name"].strip()
        if uid in outputs or not name or len(name) > 100 or any(ord(c) < 32 or c in "<>" for c in name):
            raise ValueError("Invalid tenant identity or display name")
        overlay = identifier(tenant["plane_overlay"])
        peers = tenant["peers"]
        plane = tenant.get("plane")
        if plane is not None:
            compatibility_line(plane)
        keys = set()
        for peer in peers:
            if set(peer) != {"url", "public_key", "plane"}:
                raise ValueError("Peer requires URL, public key and plane compatibility declaration")
            if plane is None or compatibility_line(peer["plane"]) != compatibility_line(plane):
                raise ValueError("Incompatible peer plane")
            https(peer["url"], origin=True)
            key = base64.b64decode(peer["public_key"], validate=True)
            if len(key) != 32 or key in keys:
                raise ValueError("Expected a unique 32-byte peer public key")
            keys.add(key)
        outputs[uid] = {"plane.json": {"tenant_id": uid, "overlay": overlay, "peers": peers}}
        if "network" in tenant:
            outputs[uid]["plane.json"]["network"] = tenant["network"]
        if plane is not None:
            outputs[uid]["plane.json"]["plane"] = plane
        listener = tenant.get("peer_listener")
        if listener is not None:
            if set(listener) != {"bind", "port", "cert_file", "key_file", "ca_file"}:
                raise ValueError("Expected peer listener address and secret file references")
            if plane is None or not tenant.get("network"):
                raise ValueError("Peer listener requires plane and network declarations")
            ipaddress.ip_address(listener["bind"])
            if type(listener["port"]) is not int or not 1024 <= listener["port"] <= 65535:
                raise ValueError("Expected unprivileged listener port")
            for field in ("cert_file", "key_file", "ca_file"):
                path = listener[field]
                if (not isinstance(path, str) or not re.fullmatch(r"/[A-Za-z0-9_./-]+", path)
                    or ".." in Path(path).parts or path.endswith("/")):
                    raise ValueError("Expected absolute secret file reference")
            outputs[uid]["peer-listener.json"] = {
                "schema_version": 1, "tenant_id": uid, **listener,
                "peer_pins": sorted(peer["public_key"] for peer in peers),
            }
        if "tenant_version" in tenant:
            validate_tenant_version(tenant["tenant_version"])
            versions[uid] = tenant["tenant_version"]
        login = tenant.get("login")
        if login is None:
            continue
        origin = https(login["portal_origin"], origin=True)
        realm = identifier(login["realm"])
        issuer = https(login["keycloak_origin"], origin=True) + "/realms/" + realm
        client = identifier(login["client_id"])
        if origin in origins or issuer in realms:
            raise ValueError("Duplicate portal origin or realm issuer")
        origins.add(origin)
        realms.add(issuer)
        picker = login.get("show_tenant_picker", False)
        if type(picker) is not bool:
            raise ValueError("Expected boolean show_tenant_picker")
        brokers = []
        for alias, registration in login.get("providers", {}).items():
            if alias not in {"google", "github", "microsoft"}:
                raise ValueError("Unsupported broker")
            client_id = registration.get("client_id")
            if "client_id_env" in registration:
                if client_id or not re.fullmatch(r"[A-Z][A-Z0-9_]+", registration["client_id_env"]):
                    raise ValueError("Invalid client ID reference")
                client_id = "${" + registration["client_id_env"] + "}"
            if not client_id or not registration.get("secret_env"):
                continue
            ref = registration["secret_env"]
            if not re.fullmatch(r"[A-Z][A-Z0-9_]+", ref):
                raise ValueError("Invalid broker secret environment reference")
            config = {"clientId": client_id, "clientSecret": "${" + ref + "}"}
            provider = alias
            if alias == "microsoft":
                directory = registration["directory_id"]
                if directory == "common":
                    work = [str(UUID(t)) for t in registration["allowed_work_directories"]]
                    directories = sorted(set(work + ["9188040d-6c67-4c5b-b112-36a304b66dad"]))
                else:
                    directory = str(UUID(directory))
                    directories = [directory]
                base = "https://login.microsoftonline.com/" + directory
                provider = "oidc"
                config.update(authorizationUrl=base+"/oauth2/v2.0/authorize", tokenUrl=base+"/oauth2/v2.0/token",
                              issuer=",".join(f"https://login.microsoftonline.com/{t}/v2.0" for t in directories), jwksUrl=base+"/discovery/v2.0/keys",
                              userInfoUrl="https://graph.microsoft.com/oidc/userinfo", validateSignature="true",
                              useJwksUrl="true", defaultScope="openid profile email", prompt="select_account")
            brokers.append(dict(alias=alias, providerId=provider, enabled=True, storeToken=False, config=config))
        routes[uid] = {"name": name, "url": origin + "/login"}
        outputs[uid]["realm.json"] = dict(realm=realm, enabled=True, displayName=name,
            loginTheme=login.get("theme", "keycloak.v2"), identityProviders=brokers, clients=[dict(
                clientId=client, name=name, enabled=True, protocol="openid-connect", publicClient=True,
                standardFlowEnabled=True, directAccessGrantsEnabled=False, webOrigins=[origin],
                redirectUris=[origin + "/api/auth/callback/keycloak"], attributes={"pkce.code.challenge.method":"S256"})])
        outputs[uid]["portal.json"] = dict(AUTH_URL=origin, AUTH_KEYCLOAK_ISSUER=issuer, AUTH_KEYCLOAK_ID=client,
            NEXT_PUBLIC_KEYCLOAK_ISSUER=issuer, NEXT_PUBLIC_AUTH_SCOPES_REQUIRED="true", NEXT_PUBLIC_LOGIN_TENANT_ID=uid,
            NEXT_PUBLIC_PORTAL_BRAND=name, NEXT_PUBLIC_TENANT_PICKER=str(picker).lower(),
            NEXT_PUBLIC_SSO_PROVIDERS=",".join(b["alias"] for b in brokers))
    for files in outputs.values():
        if "portal.json" in files:
            files["portal.json"]["PORTAL_TENANT_ROUTES"] = json.dumps(routes)
            if versions:
                files["portal.json"]["PORTAL_TENANT_VERSIONS"] = json.dumps(versions)
    bind_shared_issuer(catalog, outputs, shared_realm)
    return outputs


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", nargs="?", type=Path, help="Confirm TENANT_CATALOG_FILE")
    parser.add_argument("output", nargs="?", type=Path, help="Confirm TENANT_RENDER_OUTPUT")
    args = parser.parse_args(argv)
    catalog = Path(os.environ.get('TENANT_CATALOG_FILE', 'catalog.json')).absolute()
    output = Path(os.environ.get('TENANT_RENDER_OUTPUT', 'tenant-deployment')).absolute()
    if args.catalog is not None and args.catalog.absolute() != catalog:
        parser.error('Catalog must match TENANT_CATALOG_FILE')
    if args.output is not None and args.output.absolute() != output:
        parser.error('Output must match TENANT_RENDER_OUTPUT')
    with open_regular(catalog) as source:
        declarations = json.load(source)
    realm = None
    if realm_file := os.environ.get("TENANT_SHARED_REALM_FILE"):
        with open_regular(realm_file) as source:
            realm = json.load(source)
    artifacts = render(declarations, shared_realm=realm)
    with new_output(output) as root:
        for uid, files in artifacts.items():
            os.mkdir(uid, mode=0o700, dir_fd=root)
            with open_directory(uid, dir_fd=root) as directory:
                for filename, value in files.items():
                    write_new(directory, filename, (json.dumps(value, indent=2) + '\n').encode())


if __name__ == "__main__":
    main()

"""Contract checks for the operator-bound shared issuer."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from deployment.tenants import main, render
from scripts.keycloak import verify_realm

ISSUER = "77988404-4488-4a8f-a636-3dbdaee411f2"
PRODUCT = "db08e180-e7f6-448f-a600-61587c62018a"
PAGES = ["/", "/contacts", "/contacts/", "/feed", "/feed/", "/feed/squad", "/feed/squad/",
         "/forum", "/forum/", "/identity/devices", "/identity/devices/", "/media", "/media/"]
BROKERS = ["microsoft", "google", "github"]


def catalog(environment="test"):
    origins = ["https://test.s3r.ch"] if environment == "test" else ["https://s3r.ch", "https://www.s3r.ch"]
    providers = {alias: {"client_id_env": alias.upper() + "_ID", "secret_env": alias.upper() + "_SECRET"}
                 for alias in BROKERS}
    providers["microsoft"].update(directory_id="common", allowed_work_directories=[])
    login = dict(portal_origin="https://portal.example.test", keycloak_origin="https://auth.example.test",
                 realm="controlplane", client_id="controlplane-frontend", providers=providers)
    binding = dict(issuer_network="hyperme.sh", client_id="s3rch-web", public_client=True,
                   pkce="S256", providers=BROKERS.copy(),
                   callback_urls=[origin + path for origin in origins for path in PAGES])
    return {"environment": environment, "tenants": [
        dict(id=PRODUCT, name="s3r.ch", network="s3r.ch", peers=[], plane_overlay="s3rch", product_oidc=binding),
        dict(id=ISSUER, name="Hypermesh", network="hyperme.sh", peers=[], plane_overlay="hypermesh", login=login),
    ]}


def declaration():
    return dict(realm="controlplane", enabled=True, users=[{"username": "fixture"}],
                clients=[dict(clientId=name, publicClient=True, protocolMappers=[{"name": "identity"}])
                         for name in verify_realm.REQUIRED_CLIENTS],
                identityProviderMappers=[dict(identityProviderAlias=alias, name=name)
                                         for alias, names in verify_realm.REQUIRED_MAPPER_NAMES.items()
                                         for name in names])


class SharedIssuerTests(unittest.TestCase):
    def test_portal_is_unchanged_and_product_has_no_second_issuer(self):
        for env, origins in (("test", ["https://test.s3r.ch"]),
                             ("production", ["https://s3r.ch", "https://www.s3r.ch"])):
            data = catalog(env)
            files = render(data)
            self.assertEqual(set(files[PRODUCT]), {"plane.json"})
            client = files[ISSUER]["realm.json"]["clients"].pop()
            self.assertEqual(client["clientId"], "s3rch-web")
            self.assertEqual(client["webOrigins"], origins)
            self.assertEqual(client["redirectUris"], [host + path for host in origins for path in PAGES])
            self.assertEqual(client["attributes"], {"pkce.code.challenge.method": "S256"})
            self.assertTrue(client["publicClient"] and client["standardFlowEnabled"])
            self.assertNotIn("secret", client)
            for field in ("implicitFlowEnabled", "directAccessGrantsEnabled", "serviceAccountsEnabled", "fullScopeAllowed"):
                self.assertFalse(client[field])
            del data["tenants"][0]["product_oidc"]
            self.assertEqual(files, render(data))

    def test_production_catalog_uses_a_plane_compatibility_line(self):
        data = catalog("production")
        plane = dict(environment="production", repository="hyperme-sh/hypermesh-plane",
                     compatibility_line="0.2", protocol_version=1)
        for tenant in data["tenants"]:
            tenant["plane"] = plane
        files = render(data)
        self.assertEqual(len(files[ISSUER]["realm.json"]["clients"][-1]["redirectUris"]), 26)
        self.assertEqual(files[PRODUCT]["plane.json"]["plane"], plane)
        for invalid in ({"version": "0.3.0"}, {"compatibility_line": "0.02"}):
            data["tenants"][0]["plane"] = dict(plane, **invalid)
            with self.assertRaises(ValueError):
                render(data)

    def test_refuse_invalid_product(self):
        for change in (dict(client_id="other"), dict(public_client=1), dict(pkce="plain"),
                       dict(issuer_network="missing"), dict(providers=["google"]), dict(secret="invalid")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                data = catalog()
                data["tenants"][0]["product_oidc"].update(change)
                render(data)

    def test_refuse_redirect_drift(self):
        for suffix in ("/api/identity/oauth/callback", "/feed//", "/*", "/feed", "/?q", ".example.org/"):
            with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                data = catalog()
                data["tenants"][0]["product_oidc"]["callback_urls"][0] = "https://test.s3r.ch" + suffix
                render(data)
        data = catalog()
        data["environment"] = "production"
        with self.assertRaises(ValueError):
            render(data)

    def test_missing_issuer_or_incomplete_brokers(self):
        data = catalog()
        del data["tenants"][1]["login"]["providers"]["google"]
        with self.assertRaisesRegex(ValueError, "broker"):
            render(data)
        data["tenants"].pop()
        with self.assertRaisesRegex(ValueError, "issuer"):
            render(data)

    def test_rendered_import_satisfies_admin_contract(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "catalog").write_text(json.dumps(catalog()))
            (root / "source").write_text(json.dumps(declaration()))
            with patch.dict(os.environ, TENANT_CATALOG_FILE=str(root / "catalog"),
                            TENANT_SHARED_REALM_FILE=str(root / "source"), TENANT_RENDER_OUTPUT=str(root / "out")):
                main([])
            realm = json.loads((root / "out" / ISSUER / "realm.json").read_text())
        self.assertNotIn("users", realm)
        clients = realm["clients"]
        self.assertEqual(len(clients), len(verify_realm.REQUIRED_CLIENTS))
        frontend = clients[0]
        frontend["id"] = "frontend"
        responses = {"": realm, "/clients": clients,
                     "/clients/frontend/protocol-mappers/models": frontend["protocolMappers"]}
        for broker in realm["identityProviders"]:
            path = "/identity-provider/instances/" + broker["alias"]
            responses[path] = broker
            responses[path + "/mappers"] = [m for m in realm["identityProviderMappers"]
                                             if m["identityProviderAlias"] == broker["alias"]]
        with patch.object(verify_realm, "admin_token", return_value="fixture"), \
             patch.object(verify_realm, "admin_get", side_effect=lambda base, token, path: responses[path]):
            verify_realm.verify("http://127.0.0.1:8080", "fixture", "fixture")

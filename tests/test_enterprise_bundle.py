import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

import yaml

from deployment import enterprise_bundle as bundle

ROOT = Path(__file__).resolve().parents[1]
PRESETS = ROOT / "profiles/enterprise"
TAG = "0.24.0-test.7"
SHA = "a" * 40


class LocalLayout:
    def __init__(self, layout, reference):
        self.root = layout / "blobs/sha256"
        self.repository, self.manifest = reference.split("@")
        self.corrupt_archive = False

    def get(self, kind, identifier, limit):
        if kind == "manifests":
            return self.read(self.manifest), {"Docker-Content-Digest": self.manifest}
        raw = self.read(identifier)
        if self.corrupt_archive and raw.startswith(b"\x1f\x8b"):
            raw += b"x"
        return raw, {}

    def read(self, digest):
        return (self.root / digest.split(":")[1]).read_bytes()


class EnterpriseBundles(TestCase):
    def test_each_preset_contains_only_its_configuration_and_resolves_exact_tag(self):
        for profile in bundle.PROFILES:
            with self.subTest(profile=profile), TemporaryDirectory() as scratch:
                root = Path(scratch)
                first = bundle.package(PRESETS, profile, TAG, SHA, root / "first")
                second = bundle.package(PRESETS, profile, TAG, SHA, root / "second")
                self.assertEqual(first, second)
                client = LocalLayout(root / "first", first)
                manifest = json.loads(client.read(client.manifest))
                data = client.read(manifest["layers"][1]["digest"])
                with tarfile.open(fileobj=io.BytesIO(data)) as archive:
                    self.assertCountEqual(archive.getnames(), [
                        "README.md", f"compose.{profile}.yaml", "helm/Chart.yaml", "helm/values.yaml",
                        f"helm/values.{profile}.yaml", "helm/templates/workloads.yaml",
                    ])
                selected = bundle.resolve(profile, "test", client)
                self.assertEqual(selected["candidate"], TAG)
                self.assertEqual(selected["bundle_reference"], first)
                self.assertTrue(all(image.endswith(":test") for image in selected["images"].values()))
                with self.assertRaisesRegex(ValueError, "identity differs"):
                    bundle.resolve(profile, "0.24.0-test.8", client)
                client.corrupt_archive = True
                with self.assertRaisesRegex(ValueError, "digest or size differs"):
                    bundle.resolve(profile, TAG, client)

    def test_only_the_main_publication_workflow_can_publish(self):
        with self.assertRaisesRegex(ValueError, "Only the main"):
            bundle.publish(".", {"GITHUB_EVENT_NAME": "pull_request"})

    def test_the_crypto_sdk_is_not_a_publishable_base_preset(self):
        self.assertCountEqual(bundle.PROFILES, ("s3rch", "hyperme", "spanopticon"))
        with self.assertRaisesRegex(ValueError, "Unknown enterprise configuration"):
            bundle.repository("crypto-sdk")


@skipUnless(os.environ.get("CHECK_ENTERPRISE_RENDER") == "1", "Native render check runs in CI")
class EnterprisePresetRender(TestCase):
    PLATFORM_SERVICES = ("portal", "edge", "auth", "user", "acl", "storage", "gateway", "plane", "verification")
    DATABASE_URL = "postgresql://plane-db.invalid/plane"
    FORBIDDEN = (
        r"(?i)payment[_.:/-]?service|controlplane[_.:/-]?billing|stripe|wallet|usdc|"
        r"redis|kafka|service[_.:/-]?bus|sqlite"
    )

    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.config = Path(scratch.name)
        for name in ("s3rch-web", "payment", *self.PLATFORM_SERVICES):
            (self.config / f"{name}.env").touch()
        (self.config / "plane.env").write_text(
            f"ACCOUNTING_DATABASE_URL={self.DATABASE_URL}\nACCOUNTING_BACKEND=none\n"
        )

    def render(self, preset, enabled=(), backend=None):
        env = {**os.environ, "SPANOPTICON_CONFIG_DIR": str(self.config), "COMPOSE_PROFILES": ""}
        env.pop("PLANE_ACCOUNTING_BACKEND", None)
        compose_args = [arg for service in enabled for arg in ("--profile", service)]
        helm_args = [arg for service in enabled for arg in ("--set", f"services.{service}.enabled=true")]
        if backend:
            env["PLANE_ACCOUNTING_BACKEND"] = backend
            helm_args.extend(["--set", f"services.plane.accountingBackend={backend}"])
        compose = subprocess.check_output(
            ["docker", "compose", "-p", "enterprise", "--env-file", "/dev/null",
             "-f", str(PRESETS / f"compose.{preset}.yaml"), *compose_args, "config", "--format", "json"],
            cwd=self.config, env=env,
        )
        helm = subprocess.check_output(
            ["helm", "template", "enterprise", str(PRESETS / "helm"),
             "-f", str(PRESETS / f"helm/values.{preset}.yaml"), *helm_args],
        )
        return json.loads(compose), [item for item in yaml.safe_load_all(helm) if item]

    def assert_services_match(self, compose, helm, expected):
        compose_images = {name: spec["image"] for name, spec in compose.get("services", {}).items()}
        containers = {
            container["name"]: container
            for item in helm if item["kind"] == "Deployment"
            for container in item["spec"]["template"]["spec"]["containers"]
        }
        self.assertEqual(set(compose_images), set(expected))
        self.assertEqual({name: spec["image"] for name, spec in containers.items()}, compose_images)
        return containers

    def assert_plane_accounting(self, compose, helm, plane, backend):
        compose_env = compose["services"]["plane"]["environment"]
        self.assertEqual(compose_env["ACCOUNTING_BACKEND"], backend)
        self.assertEqual(compose_env["ACCOUNTING_DATABASE_URL"], self.DATABASE_URL)
        env = {entry["name"]: entry for entry in plane["env"]}
        binding = env["ACCOUNTING_BACKEND"]["valueFrom"]["configMapKeyRef"]
        self.assertEqual(binding["key"], "ACCOUNTING_BACKEND")
        config_map = next(
            item for item in helm if item["kind"] == "ConfigMap" and item["metadata"]["name"] == binding["name"]
        )
        self.assertEqual(config_map["data"], {"ACCOUNTING_BACKEND": backend})
        self.assertIn({"secretRef": {"name": "plane-secrets"}}, plane["envFrom"])
        self.assertFalse(any(item["kind"] == "Secret" for item in helm))

    def test_base_presets_exclude_payment_crypto_and_non_postgres_dependencies(self):
        for preset, expected in (("s3rch", ("s3rch-web",)), ("hyperme", ("hyperme-web",)), ("spanopticon", ())):
            with self.subTest(preset=preset):
                compose, helm = self.render(preset)
                self.assert_services_match(compose, helm, expected)
                self.assertNotRegex(json.dumps([compose, helm]), self.FORBIDDEN)

        compose, helm = self.render("spanopticon", self.PLATFORM_SERVICES)
        containers = self.assert_services_match(compose, helm, self.PLATFORM_SERVICES)
        self.assertNotRegex(json.dumps([compose, helm]), self.FORBIDDEN)
        self.assert_plane_accounting(compose, helm, containers["plane"], "internal")

    def test_plane_backend_can_be_selected_explicitly(self):
        for backend in ("none", "http"):
            with self.subTest(backend=backend):
                compose, helm = self.render("spanopticon", ("plane",), backend)
                containers = self.assert_services_match(compose, helm, ("plane",))
                self.assert_plane_accounting(compose, helm, containers["plane"], backend)

    def test_hosted_payment_requires_an_explicit_selection(self):
        enabled = ("portal", "payment", "verification")
        compose, helm = self.render("spanopticon", enabled)
        self.assert_services_match(compose, helm, enabled)

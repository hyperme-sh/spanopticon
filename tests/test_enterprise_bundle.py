import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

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
    def test_aiuditor_requires_operator_settings(self):
        service = yaml.safe_load((PRESETS / "compose.aiuditor.yaml").read_text())["services"]["aiuditor"]
        for name in ("API_KEY_EXCHANGE_JWT_SECRET", "HYPERMESH_SERVICE_URL"):
            env = {"API_KEY_EXCHANGE_JWT_SECRET": "sample", "HYPERMESH_SERVICE_URL": "http://plane"}
            for value in (None, " "):
                if value is None:
                    del env[name]
                else:
                    env[name] = value
                result = subprocess.run([sys.executable, *service["entrypoint"][1:]],
                                        env=env, capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stderr.strip(), "Missing AIuditor settings: " + name)

    def test_aiuditor_machine_authority(self):
        model = yaml.safe_load((PRESETS / "compose.aiuditor.yaml").read_text())
        service = model["services"]["aiuditor"]
        self.assertEqual(service["environment"], {"AIUDITOR_ROLE": "operator", "AIUDITOR_DATABASE_AUTH": "compose"})
        self.assertTrue(service["env_file"][0].endswith("/aiuditor.env"))
        self.assertIn("AIUDITOR_IMAGE:?", service["image"])
        self.assertFalse(service.get("ports"))
        self.assertEqual(set(service["networks"]), {"aiuditor-db", "aiuditor-plane"})
        self.assertIn("/ready", service["healthcheck"]["test"][-1])

    def test_api_keys_proxy_uses_plane_without_database_or_host_ports(self):
        model = yaml.safe_load((PRESETS / "compose.api-keys.yaml").read_text())
        proxy = model["services"]["api-keys"]
        self.assertEqual(proxy["depends_on"], ["plane"])
        self.assertEqual(proxy["environment"], {
            "API_KEYS_PLANE_PROXY_ONLY": "1", "PLANE_SERVICE_URL": "http://plane:8000",
        })
        self.assertFalse(proxy.get("ports") or proxy.get("secrets") or proxy.get("env_file"))
        self.assertIn("/api/v1/health/", proxy["healthcheck"]["test"][-1])


    PUBLICATION_ENV = {
        "GITHUB_REPOSITORY": "hyperme-sh/spanopticon",
        "GITHUB_REF": "refs/heads/main",
        "GITHUB_WORKFLOW_REF": bundle.WORKFLOW,
        "GITHUB_ACTOR": "cchamilt",
        "GITHUB_TRIGGERING_ACTOR": "cchamilt",
        "GITHUB_SHA": "b" * 40,
        "GITHUB_RUN_ID": "7",
        "GHCR_USERNAME": "unit",
        "GHCR_TOKEN": "unit",
    }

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
                    expected = [
                        "README.md", f"compose.{profile}.yaml", "helm/Chart.yaml", "helm/values.yaml",
                        f"helm/values.{profile}.yaml", "helm/templates/workloads.yaml",
                        "render_compose_haproxy.py", "helm/files/haproxy-image",
                        "helm/files/render-haproxy.sh", "helm/templates/haproxy.yaml",
                    ]
                    if profile == "s3rch":
                        expected.extend(("compose.s3rch-peer.yaml", "helm/values.s3rch-peer.yaml"))
                    if profile == "spanopticon":
                        expected.extend(("compose.opensource.yaml", "helm/values.opensource.yaml", "compose.api-keys.yaml", "compose.aiuditor.yaml", "compose.pricing.yaml", "compose.coturn.yaml",
                      "compose.ai.yaml", "compose.turn.yaml"))
                    expected.extend(("service-requirements/README.md", "service-requirements/manifest.yaml"))
                    index = yaml.safe_load(archive.extractfile("service-requirements/manifest.yaml"))
                    for service in index["services"]:
                        path = f"service-requirements/{service['detail']}"
                        expected.append(path)
                        self.assertEqual(archive.extractfile(path).read(), (PRESETS / path).read_bytes())
                    self.assertCountEqual(archive.getnames(), expected)
                with self.assertRaises(ValueError):
                    bundle.resolve(profile, "test", client)
                selected = bundle.resolve(profile, "latest", client)
                self.assertEqual(selected["candidate"], TAG)
                self.assertEqual(selected["bundle_reference"], first)
                self.assertRegex(selected["images"]["haproxy"], r"^docker\.io/library/haproxy:[0-9]+\.[0-9]+-alpine$")
                self.assertTrue(all(image.endswith(":latest") for name, image in selected["images"].items()
                                    if name != "haproxy"))
                with self.assertRaisesRegex(ValueError, "identity differs"):
                    bundle.resolve(profile, "0.24.0-test.8", client)
                client.corrupt_archive = True
                with self.assertRaisesRegex(ValueError, "digest or size differs"):
                    bundle.resolve(profile, TAG, client)

    def test_optional_internal_apis(self):
        for name in ("ai", "turn"):
            model = yaml.safe_load((PRESETS / f"compose.{name}.yaml").read_text())
            service = model["services"][name]
            self.assertEqual(service["profiles"], [name])
            self.assertTrue(service["image"].startswith("${" + name.upper() + "_IMAGE:"))
            self.assertNotIn("ports", service)
            self.assertIn("/api/v1/health/", service["healthcheck"]["test"][-1])
        service = yaml.safe_load((PRESETS / "compose.turn.yaml").read_text())["services"]["turn"]
        self.assertEqual(service["secrets"], ["turn_auth_secret"])
        self.assertIn("/run/secrets/turn_auth_secret", service["command"][0])

    def test_only_the_main_publication_workflow_can_publish(self):
        with self.assertRaisesRegex(ValueError, "Only the main"):
            bundle.publish(".", {"GITHUB_EVENT_NAME": "pull_request"})

    def test_manual_publication_requires_an_owner_dispatch_from_main(self):
        dispatch = self.PUBLICATION_ENV | {"GITHUB_EVENT_NAME": "workflow_dispatch"}
        for rejected in (
            {"GITHUB_REF": "refs/heads/feature"},
            {"GITHUB_REPOSITORY": "other/spanopticon"},
            {"GITHUB_WORKFLOW_REF": "other.yml"},
            {"GITHUB_ACTOR": "another-user"},
            {"GITHUB_TRIGGERING_ACTOR": "another-user"},
            {"GITHUB_EVENT_NAME": "push"},
        ):
            with self.subTest(rejected=rejected), self.assertRaisesRegex(ValueError, "Only the main"):
                bundle.publish(PRESETS, dispatch | rejected, source_revision=SHA)
        for revision in (None, "main"):
            with self.subTest(revision=revision), self.assertRaisesRegex(ValueError, "Only the main"):
                bundle.publish(PRESETS, dispatch, source_revision=revision)

    def test_manual_publication_packages_only_spanopticon_from_the_approved_source(self):
        env = self.PUBLICATION_ENV | {"GITHUB_EVENT_NAME": "workflow_dispatch"}
        repo = bundle.repository("spanopticon")
        reference = repo + "@sha256:" + "c" * 64
        result = {"bundle_reference": reference, "source_revision": SHA}
        with (
            patch.object(bundle, "package", return_value=reference) as package,
            patch.object(bundle, "Registry") as registry,
            patch.object(bundle, "resolve", return_value=result) as resolve,
            patch.object(bundle, "run") as run,
        ):
            registry.return_value.optional_manifest.return_value = None
            self.assertEqual(bundle.publish(PRESETS, env, source_revision=SHA), {"spanopticon": result})

        self.assertEqual(package.call_count, 1)
        root, profile, candidate, revision, _ = package.call_args.args
        self.assertEqual((root, profile, candidate, revision), (PRESETS, "spanopticon", TAG, SHA))
        registry.assert_called_once_with(repo, "unit", "unit")
        self.assertEqual([call.args[:2] for call in resolve.call_args_list],
                         [("spanopticon", TAG), ("spanopticon", "latest")])
        self.assertIn(f"{repo}:{TAG}", run.call_args_list[1].args[0])
        self.assertEqual(run.call_args_list[2].args[0][:4], ["oras", "tag", reference, "latest"])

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
        for name in ("payment", *self.PLATFORM_SERVICES):
            (self.config / f"{name}.env").touch()
        (self.config / "portal.env").write_text("PORTAL_INTERNAL_PLANE_URL=https://plane.example\n")
        (self.config / "plane.env").write_text(
            f"ACCOUNTING_DATABASE_URL={self.DATABASE_URL}\nACCOUNTING_BACKEND=none\n"
        )

    def render(self, preset, enabled=(), backend=None):
        env = {**os.environ, "SPANOPTICON_CONFIG_DIR": str(self.config), "COMPOSE_PROFILES": ""}
        env.pop("PLANE_ACCOUNTING_BACKEND", None)
        env.pop("PLANE_IMAGE", None)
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

    def test_open_source_install_uses_portal_and_the_internal_quota_ledger(self):
        compose, helm = self.render("opensource")
        expected = ("portal", "edge", "auth", "user", "acl", "storage", "gateway", "plane")
        containers = self.assert_services_match(compose, helm, expected)
        self.assert_plane_accounting(compose, helm, containers["plane"], "internal")
        self.assertEqual(
            compose["services"]["portal"]["environment"]["NEXT_PUBLIC_PORTAL_INSTALL_MODE"], "internal",
        )
        self.assertIn({"name": "NEXT_PUBLIC_PORTAL_INSTALL_MODE", "value": "internal"},
                      containers["portal"]["env"])
        self.assertEqual(
            compose["services"]["portal"]["environment"]["PORTAL_INTERNAL_PLANE_URL"], "https://plane.example",
        )
        self.assertIn({"configMapRef": {"name": "portal-config"}}, containers["portal"]["envFrom"])
        for service in ("plane", "user"):
            self.assertEqual(compose["services"][service]["environment"]["USER_SCOPED_AUTHORITY_REQUIRED"], "1")
            self.assertIn({"name": "USER_SCOPED_AUTHORITY_REQUIRED", "value": "1"}, containers[service]["env"])
        for name, container in containers.items():
            self.assertRegex(container["image"], r"^ghcr\.io/hyperme-sh/[^@]+:v[0-9]+\.[0-9]+(?:\.[0-9]+)?$")
            if name == "plane":
                self.assertTrue(container["image"].startswith("ghcr.io/hyperme-sh/hypermesh-plane/core:"))
        self.assertNotRegex(json.dumps([compose, helm]), self.FORBIDDEN + r"|verification|hyperme-web|imagePullSecrets")

    def test_peer_opt_in_serves_one_tenant_from_one_durable_volume(self):
        (self.config / "s3rch-peer.env").touch()
        compose = json.loads(subprocess.check_output([
            "docker", "compose", "-p", "s3rch", "-f", str(PRESETS / "compose.s3rch-peer.yaml"),
            "config", "--format", "json"], env={**os.environ, "SPANOPTICON_CONFIG_DIR": str(self.config),
                                                   "GUN_PEER_IMAGE": "ghcr.io/hyperme-sh/gun-peer:v1.0.0"}))
        peer = compose["services"]["s3rch-peer"]
        self.assertEqual(peer["image"], "ghcr.io/hyperme-sh/gun-peer:v1.0.0")
        self.assertNotIn("build", peer)
        self.assertEqual(peer["volumes"][0]["target"], "/data")
        self.assertEqual(peer["volumes"][0]["type"], "volume")
        self.assertFalse(peer.get("ports"))
        proxy = json.loads(subprocess.check_output([
            "python3", str(PRESETS / "render_compose_haproxy.py"), "--domain", "example.org",
            "--cert-dir", str(self.config), "--subnet", "192.0.2.0/24"], input=json.dumps(compose).encode()))
        self.assertIn("s3rch-peer.example.org s3rch-peer 8080", proxy["configs"]["haproxy_backends"]["content"])
        manifests = list(yaml.safe_load_all(subprocess.check_output([
            "helm", "template", "s3rch", str(PRESETS / "helm"), "-f", str(PRESETS / "helm/values.s3rch-peer.yaml"),
            "--set", "services.s3rch-peer.image=ghcr.io/hyperme-sh/gun-peer:v1.0.0",
            "--set", "haproxy.enabled=true,haproxy.domain=example.org,haproxy.tlsSecret=peer-tls"])))
        resources = {item["metadata"]["name"]: item for item in manifests if item and item["kind"] == "Deployment"}
        deployment = resources["s3rch-s3rch-peer"]["spec"]
        self.assertEqual(deployment["replicas"], 1)
        self.assertEqual(deployment["strategy"]["type"], "Recreate")
        pod = deployment["template"]["spec"]
        self.assertEqual(pod["containers"][0]["image"], peer["image"])
        self.assertEqual(pod["volumes"][0]["persistentVolumeClaim"]["claimName"], "s3rch-peer-data")
        self.assertEqual(pod["containers"][0]["volumeMounts"][0]["mountPath"], "/data")
        self.assertIn("s3rch-peer.example.org s3rch-s3rch-peer.default.svc.cluster.local 8080", json.dumps(manifests))

    def test_base_presets_exclude_payment_crypto_and_non_postgres_dependencies(self):
        for preset, expected in (("s3rch", ()), ("hyperme", ("hyperme-web",)), ("spanopticon", ())):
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

    def test_plane_presets_select_the_public_core_on_a_tag(self):
        compose, helm = self.render("spanopticon", ("plane",))
        containers = self.assert_services_match(compose, helm, ("plane",))
        self.assert_plane_core(compose["services"]["plane"]["image"])
        self.assert_plane_core(containers["plane"]["image"])
        env = {**os.environ, "TEST_POSTGRES_PASSWORD": "0" * 48, "TEST_TICKET_KEY": "0" * 64}
        env.pop("PLANE_IMAGE", None)
        fleet = json.loads(subprocess.check_output(
            ["docker", "compose", "-p", "fleet", "--env-file", "/dev/null",
             "-f", str(ROOT / "fleet/plane/compose.yaml"), "config", "--format", "json"],
            env=env, text=True,
        ))
        for name in ("plane", "provision"):
            self.assert_plane_core(fleet["services"][name]["image"])
        helm = subprocess.check_output(
            ["helm", "template", "plane", str(ROOT / "fleet/plane/chart"), "--set", "existingSecret=plane-test"],
            text=True,
        )
        deployment = next(item for item in yaml.safe_load_all(helm)
                          if item and item["kind"] == "Deployment" and item["metadata"]["name"] == "plane-plane")
        pod = deployment["spec"]["template"]["spec"]
        containers = {container["name"]: container for container in pod["containers"]}
        init_containers = {container["name"]: container for container in pod["initContainers"]}
        self.assert_plane_core(containers["plane"]["image"])
        self.assert_plane_core(init_containers["provision"]["image"])

    def assert_plane_core(self, image):
        self.assertNotIn("@", image)
        repository, tag = image.rsplit(":", 1)
        self.assertEqual(repository, "ghcr.io/hyperme-sh/hypermesh-plane/core")
        self.assertEqual(tag, "latest")

    def test_hosted_payment_requires_an_explicit_selection(self):
        enabled = ("portal", "payment", "verification")
        compose, helm = self.render("spanopticon", enabled)
        self.assert_services_match(compose, helm, enabled)

    def render_tls(self, preset, profiles, helm_options=()):
        flags = [arg for service in profiles for arg in ("--profile", service)]
        base = ["docker", "compose", "-p", "enterprise", "--env-file", "/dev/null",
                "-f", str(PRESETS / f"compose.{preset}.yaml"), *flags]
        env = {**os.environ, "SPANOPTICON_CONFIG_DIR": str(self.config), "COMPOSE_PROFILES": ""}
        model = subprocess.check_output([*base, "config", "--no-env-resolution", "--format", "json"],
                                        cwd=self.config, env=env)
        override = self.config / "haproxy.compose.json"
        override.write_bytes(subprocess.check_output(
            [sys.executable, str(PRESETS / "render_compose_haproxy.py"),
             "--domain", "enterprise.example", "--subnet", "172.31.244.0/24",
             "--cert-dir", str(self.config / "tls")],
            input=model,
        ))
        compose = subprocess.check_output(
            [*base, "-f", str(override), "--profile", "haproxy", "config", "--format", "json"],
            cwd=self.config, env=env,
        )
        helm_flags = [arg for service in profiles for arg in ("--set", f"services.{service}.enabled=true")]
        helm = subprocess.check_output(
            ["helm", "template", "enterprise", str(PRESETS / "helm"), "-n", "example",
             "-f", str(PRESETS / f"helm/values.{preset}.yaml"), *helm_flags,
             "--set", "haproxy.enabled=true,haproxy.domain=enterprise.example,haproxy.tlsSecret=proxy-tls",
             "--set", "haproxy.trustedProxyCidrs={192.0.2.10/32}", *helm_options],
        )
        return json.loads(compose), [item for item in yaml.safe_load_all(helm) if item]

    def checked_haproxy_config(self, image, renderer, rows):
        (self.config / "render.sh").write_text(renderer)
        (self.config / "backends").write_text(rows)
        return subprocess.check_output(
            ["docker", "run", "--rm", "--user", f"{os.getuid()}:{os.getgid()}",
             "--mount", f"type=bind,source={self.config},target=/check,readonly",
             "--entrypoint", "sh", image, "-ec",
             "sh /check/render.sh /check/backends /check/tls > /tmp/haproxy.cfg; "
             "haproxy -c -f /tmp/haproxy.cfg >&2; cat /tmp/haproxy.cfg"],
            text=True,
        )

    def test_opt_in_haproxy_has_only_enabled_backends_and_owns_public_ports(self):
        tls = self.config / "tls"
        tls.mkdir()
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
             "-subj", "/CN=enterprise.example", "-keyout", str(self.config / "fixture.key"),
             "-out", str(self.config / "fixture.crt")],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True,
        )
        (tls / "fixture.pem").write_bytes(
            (self.config / "fixture.crt").read_bytes() + (self.config / "fixture.key").read_bytes()
        )
        cases = (
            ("hyperme", (), ("hyperme-web",)),
            ("spanopticon", ("auth", "edge", "gateway", "portal"), ("auth", "edge", "gateway", "portal")),
        )
        for preset, profiles, expected in cases:
            with self.subTest(preset=preset):
                compose, helm = self.render_tls(preset, profiles)
                containers = self.assert_services_match(compose, helm, (*expected, "haproxy"))
                published = {name for name, spec in compose["services"].items() if spec.get("ports")}
                self.assertEqual(published, {"haproxy"})
                services = {item["metadata"]["name"]: item["spec"] for item in helm if item["kind"] == "Service"}
                self.assertTrue(all(service.get("type", "ClusterIP") == "ClusterIP"
                                    for service in services.values()))
                self.assertEqual([port["port"] for port in services["enterprise-haproxy"]["ports"]], [80, 443])
                config = next(item["data"] for item in helm
                              if item["kind"] == "ConfigMap" and item["metadata"]["name"] == "enterprise-haproxy")
                renderer = (PRESETS / "helm/files/render-haproxy.sh").read_text()
                self.assertEqual(config["render.sh"], renderer)
                compose_rows = compose["configs"]["haproxy_backends"]["content"]
                inventory = lambda rows: {tuple(row.split()[i] for i in (0, 1, 3)) for row in rows.splitlines()}
                self.assertEqual(inventory(compose_rows), inventory(config["backends"]))
                for backend_rows in (compose_rows, config["backends"]):
                    rendered = self.checked_haproxy_config(containers["haproxy"]["image"], renderer, backend_rows)
                    self.assertEqual({line.split()[1] for line in rendered.splitlines()
                                      if line.startswith("backend ")}, set(expected))
                    http = rendered.split("frontend http\n", 1)[1].split("frontend https\n", 1)[0]
                    self.assertIn("http-request redirect prefix https://", http)
                    self.assertNotIn("use_backend", http)
                    self.assertNotIn("default_backend", http)
                    self.assertIn("http-request return status 421 unless sni_matches", rendered)
                    self.assertLess(rendered.index("del-header X-Forwarded-"),
                                    rendered.index("set-header X-Forwarded-For"))
                    self.assertNotIn("X-Tenant-ID", rendered)

                for service, setting in (("edge", "CPEDGE_TRUSTED_PROXY_CIDRS"),
                                         ("gateway", "FORWARDED_ALLOW_IPS")):
                    if service in expected:
                        self.assertEqual(compose["services"][service]["environment"][setting], "172.31.244.2/32")
                        self.assertIn({"name": setting, "value": "192.0.2.10/32"}, containers[service]["env"])

    def test_only_haproxy_can_use_node_ports_for_the_existing_tcp_edge(self):
        _, helm = self.render_tls("hyperme", (), (
            "--set", "haproxy.service.type=NodePort,haproxy.service.nodePorts.http=30080,"
            "haproxy.service.nodePorts.https=30443",
        ))
        services = {item["metadata"]["name"]: item["spec"] for item in helm if item["kind"] == "Service"}
        proxy = services.pop("enterprise-haproxy")
        self.assertEqual(proxy["type"], "NodePort")
        self.assertEqual(proxy["externalTrafficPolicy"], "Local")
        self.assertEqual([port["nodePort"] for port in proxy["ports"]], [30080, 30443])
        self.assertTrue(all(service.get("type", "ClusterIP") == "ClusterIP"
                            for service in services.values()))

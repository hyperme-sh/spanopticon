import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[1]


class EphemeralCiWorkflowTests(unittest.TestCase):
    def test_compose_workflow_avoids_schedule_and_targets_paths(self):
        workflow = (ROOT / ".github/workflows/ephemeral-compose-integration.yml").read_text()
        self.assertNotIn("on.schedule", workflow)
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn("content_review:", workflow)
        self.assertIn("profiles/enterprise/**", workflow)
        self.assertIn("scripts/**", workflow)

    def test_helm_workflow_runs_enterprise_and_minimum(self):
        workflow = (ROOT / ".github/workflows/ephemeral-helm-smoke.yml").read_text()
        parsed = yaml.load(workflow, Loader=yaml.BaseLoader)
        self.assertEqual(set(parsed["jobs"]), {"enterprise", "minimum"})
        self.assertIn("ephemeral_enterprise_helm_smoke.sh", workflow)
        self.assertIn("qualify.sh helm keycloak", workflow)
        self.assertNotIn("on.schedule", workflow)

    def test_compose_integration_script_uses_network_teardown(self):
        script = (ROOT / "scripts/ephemeral_compose_integration.sh").read_text()
        self.assertIn("docker compose", script)
        self.assertIn("down --volumes", script)
        self.assertIn("trap cleanup EXIT", script)

    def test_enterprise_test_config_uses_discovery(self):
        with tempfile.TemporaryDirectory() as scratch:
            config = Path(scratch) / "config"
            from scripts import ephemeral_enterprise_test_config as generator

            generator.materialize(
                config,
                "http://keycloak:8080/realms/minimum",
                "postgresql://x",
                discovery_issuer="http://127.0.0.1:8080/realms/minimum",
            )
            edge = (config / "edge.env").read_text()
            self.assertIn("KEYCLOAK_ISSUER=http://keycloak:8080/realms/minimum", edge)
            self.assertIn(
                "KEYCLOAK_JWKS_URL=http://keycloak:8080/realms/minimum/protocol/openid-connect/certs",
                edge,
            )
            plane = (config / "plane.env").read_text()
            self.assertIn("DATABASE_URL=postgresql://x", plane)
            gateway = (config / "gateway.env").read_text()
            gateway_secret = gateway.split("API_KEY_EXCHANGE_JWT_SECRET=", 1)[1].split("\n", 1)[0]
            edge_secret = edge.split("API_KEY_EXCHANGE_JWT_SECRET=", 1)[1].split("\n", 1)[0]
            self.assertGreaterEqual(len(gateway_secret), 32)
            self.assertEqual(gateway_secret, edge_secret)

    def test_discovery_rejects_untrusted_issuer_hosts(self):
        from scripts.ephemeral_enterprise_test_config import assert_ci_issuer_url

        with self.assertRaises(ValueError):
            assert_ci_issuer_url("https://evil.example/realms/minimum")
        with self.assertRaises(ValueError):
            assert_ci_issuer_url("http://metadata.google.internal/")
        assert_ci_issuer_url("http://127.0.0.1:8080/realms/minimum")
        assert_ci_issuer_url("http://keycloak:8080/realms/minimum")

    def test_spanopticon_gateway_smoke_uses_enterprise_compose_profile(self):
        script = (ROOT / "scripts/ephemeral_compose_integration.sh").read_text()
        self.assertIn("compose.spanopticon.yaml", script)
        self.assertIn("--profile gateway", script)
        self.assertNotIn("fleet/gateway/compose.yaml", script)

    def test_ephemeral_ci_http_rejects_untrusted_endpoints(self):
        from scripts.ephemeral_ci_http import assert_docker_endpoint, probe_loopback_port

        with self.assertRaises(ValueError):
            assert_docker_endpoint("http://evil.example:1")
        with self.assertRaises(ValueError):
            probe_loopback_port(80, "http://evil.example")

    def test_intake_prerequisite_guard_lists_missing_configuration(self):
        from scripts.check_intake_mirror_prerequisites import main as guard

        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(SystemExit) as err:
                guard()
        message = str(err.exception)
        for name in (
            "ACR_NAME",
            "SPANOPTICON_INTAKE_ACR_CLIENT_ID",
            "AZURE_TENANT_ID",
            "AZURE_SUBSCRIPTION_ID",
        ):
            self.assertIn(name, message)


class IntakeMirrorPrerequisiteContract(unittest.TestCase):
    def test_registry_name_is_not_a_host_or_path(self):
        from scripts.check_intake_mirror_prerequisites import REQUIRED_VARS, main

        with patch.dict(os.environ, dict.fromkeys(REQUIRED_VARS, "fixture"), clear=True):
            main()
            for invalid in ("fixture.azurecr.io", "fixture/repo", "   ", "abcd"):
                os.environ["ACR_NAME"] = invalid
                with self.assertRaisesRegex(SystemExit, "ACR_NAME"):
                    main()

    def test_genesis_mirror_reports_all_missing_settings_before_login(self):
        from scripts.check_intake_mirror_prerequisites import main

        client = "SPANOPTICON_GENESIS_ACR_CLIENT_ID"
        with patch.dict(os.environ, {client: "  ", "AZURE_TENANT_ID": ""}, clear=True):
            with self.assertRaises(SystemExit) as err:
                main(genesis=True)
            for name in ("ACR_NAME", client, "AZURE_TENANT_ID", "AZURE_SUBSCRIPTION_ID"):
                self.assertIn(name, str(err.exception))
            self.assertNotIn("SPANOPTICON_INTAKE_ACR_CLIENT_ID", str(err.exception))
            os.environ.update(ACR_NAME="fixture", AZURE_TENANT_ID="tenant",
                              AZURE_SUBSCRIPTION_ID="subscription", SPANOPTICON_GENESIS_ACR_CLIENT_ID="client")
            main(genesis=True)
        workflow = (ROOT / ".github/workflows/publish-intake.yml").read_text().split("  genesis-mirror:")[1]
        self.assertLess(workflow.index("check_intake_mirror_prerequisites.py --genesis"),
                        workflow.index("azure/login@"))

    def test_publish_intake_runs_preflight_before_azure_login(self):
        workflow = (ROOT / ".github/workflows/publish-intake.yml").read_text()
        preflight = workflow.index("check_intake_mirror_prerequisites.py")
        login = workflow.index("azure/login@")
        self.assertLess(preflight, login)


if __name__ == "__main__":
    unittest.main()
from pathlib import Path
from unittest import TestCase

import yaml


class ServiceRequirementsTests(TestCase):
    def test_index_matches_enterprise_presets(self):
        enterprise = Path(__file__).resolve().parents[1] / "profiles/enterprise"
        docs = enterprise / "service-requirements"
        index = yaml.safe_load((docs / "manifest.yaml").read_text())
        presets = index["compose_files"]
        self.assertEqual(set(presets), {p.name for p in enterprise.glob("compose.*.yaml")})
        details = {item["name"]: item["detail"] for item in index["services"]}
        seen = set()
        for name, preset in presets.items():
            services = yaml.safe_load((enterprise / name).read_text())["services"]
            self.assertEqual(set(preset["services"]), set(services), name)
            for service, config in services.items():
                with self.subTest(preset=name, service=service):
                    seen.add(service)
                    self.assertEqual(preset["services"][service]["detail"], details[service])
                    doc = yaml.safe_load((docs / details[service]).read_text())
                    self.assertEqual(doc["service"], service)
                    self.assertTrue(doc["requirements"])
                    if config.get("env_file"):
                        self.assertIn(doc["compose"]["env_file"], config["env_file"])
        self.assertEqual(seen, set(details))

    def test_conditional_settings(self):
        docs = Path(__file__).resolve().parents[1] / "profiles/enterprise/service-requirements"

        def required_for(service, **settings):
            items = yaml.safe_load((docs / f"{service}.yaml").read_text())["requirements"]
            return {item["name"] for item in items if item.get("required_when") == settings}

        self.assertEqual(required_for("plane", ACCOUNTING_BACKEND="http"),
                         {"ACCOUNTING_URL", "ACCOUNTING_TOKEN"})
        self.assertEqual(required_for("verification", role="worker", VERIFICATION_DELIVERY_MODE="operator"),
                         {"VERIFICATION_ADAPTER_SOCKET"})
        self.assertEqual(required_for("payment", PLANE_STARTUP_MODE="staged"),
                         {"PLANE_PAYMENT_BUDGET_TOKEN"})

    def test_plane_owns_database_and_clients_use_http(self):
        docs = Path(__file__).resolve().parents[1] / "profiles/enterprise/service-requirements"
        index = yaml.safe_load((docs / "manifest.yaml").read_text())
        clients = {"auth", "user", "acl", "storage", "payment"}
        self.assertLessEqual(clients | {"plane"}, {item["name"] for item in index["services"]})
        for item in index["services"]:
            with self.subTest(service=item["name"]):
                doc = yaml.safe_load((docs / item["detail"]).read_text())
                settings = {row["name"]: row for row in doc["requirements"]}
                if item["name"] in {"plane", "aiuditor"}:
                    self.assertIs(settings["DATABASE_URL"]["required"], True)
                else:
                    self.assertTrue(settings.keys().isdisjoint({
                        "DATABASE_URL", "DATABASE_URL_FILE", "PAYMENT_DATABASE_MANAGED_IDENTITY_CLIENT_ID",
                    }))
                if item["name"] in clients:
                    for key in ("HYPERMESH_PLANE_URL", "PLANE_SERVICE_URL"):
                        self.assertIs(settings[key]["required"], True)
                        self.assertEqual(settings[key]["delivery"], "environment")

    def test_payment_plane_credentials_and_origin(self):
        docs = Path(__file__).resolve().parents[1] / "profiles/enterprise/service-requirements"
        payer = "PLANE_PAYMENT_PAYER_TOKEN"
        budget = "PLANE_PAYMENT_BUDGET_TOKEN"
        plane = {item["name"]: item for item in yaml.safe_load((docs / "plane.yaml").read_text())["requirements"]}
        payment = {item["name"]: item for item in yaml.safe_load((docs / "payment.yaml").read_text())["requirements"]}
        for name in (payer, budget):
            self.assertEqual(plane[name]["delivery"], "environment")
            self.assertTrue(plane[name]["required"])
            self.assertIn("distinct", plane[name]["notes"])
        self.assertEqual(payment[payer]["delivery"], "environment")
        self.assertTrue(payment[payer]["required"])
        self.assertIn("distinct", payment[payer]["notes"])
        self.assertFalse(payment[budget]["required"])
        self.assertEqual(payment[budget]["required_when"], {"PLANE_STARTUP_MODE": "staged"})
        self.assertEqual(payment[budget]["delivery"], "environment")
        self.assertIn("distinct", payment[budget]["notes"])
        self.assertIn("plane_budgets", payment[budget]["notes"])
        self.assertIn("HTTPS", payment["HYPERMESH_PLANE_URL"]["notes"])

    def test_ai_review_settings_declared(self):
        docs = Path(__file__).resolve().parents[1] / "profiles/enterprise/service-requirements"
        plane = {item["name"]: item for item in yaml.safe_load((docs / "plane.yaml").read_text())["requirements"]}
        ai = {item["name"]: item for item in yaml.safe_load((docs / "ai.yaml").read_text())["requirements"]}
        costs = plane["AI_REVIEW_MODEL_COSTS_JSON"]
        token = plane["PLANE_AI_TOKEN"]
        self.assertFalse(costs["required"])
        self.assertIn("ai-review-journal", costs["notes"])
        self.assertIn("accounting-only", costs["notes"])
        self.assertIn("self-hosted", ai["AI_REVIEW_POLICY_JSON"]["notes"])
        self.assertIn("complete_flat_usd", costs["notes"])
        self.assertIn("plane-secrets", token["notes"])
        self.assertIn("distinct", token["notes"])
        self.assertIn("do not put", token["notes"].lower())
        self.assertIn("plane-config", token["notes"])
        self.assertEqual(ai["AI_REVIEW_POLICY_JSON"]["delivery"], "environment")
        self.assertIn("platform-review-api", ai["AI_REVIEW_POLICY_JSON"]["notes"])
        for name in ("HYPERMESH_PLANE_URL", "PLANE_SERVICE_URL"):
            self.assertEqual(ai[name]["required"], "one_of:plane_url")

    def test_user_host_tenant_connection(self):
        docs = Path(__file__).resolve().parents[1] / "profiles/enterprise/service-requirements"
        for service in ("plane", "user"):
            items = yaml.safe_load((docs / f"{service}.yaml").read_text())["requirements"]
            settings = {item["name"]: item for item in items}
            token = settings["PLANE_USER_HOST_TENANT_TOKEN"]
            self.assertEqual(token["delivery"], "environment")
            self.assertFalse(token["required"])
            self.assertIn("distinct", token["notes"])
            if service == "user":
                self.assertIn("HTTPS", settings["HYPERMESH_PLANE_URL"]["notes"])

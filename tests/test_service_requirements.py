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
        for service in ("plane", "payment"):
            rows = yaml.safe_load((docs / f"{service}.yaml").read_text())["requirements"]
            settings = {item["name"]: item for item in rows}
            for name in ([payer, budget] if service == "plane" else [payer]):
                self.assertEqual(settings[name]["delivery"], "environment")
                self.assertTrue(settings[name]["required"])
                self.assertIn("distinct", settings[name]["notes"])
            if service == "payment":
                self.assertNotIn(budget, settings)
                self.assertIn("HTTPS", settings["HYPERMESH_PLANE_URL"]["notes"])

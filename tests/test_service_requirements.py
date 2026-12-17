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

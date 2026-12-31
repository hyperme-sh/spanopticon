from decimal import Decimal
from pathlib import Path
from unittest import TestCase

import yaml

from deployment.ai_review_model_costs import (
    ModelCostsValidationError,
    parse_ai_review_model_costs,
    validate_ai_review_model_costs,
)
from deployment.ai_review_policy import ReviewPolicyValidationError, validate_ai_review_policy_registry
from profiles.enterprise.service_requirements_json import VALIDATORS, iter_json_validated_settings


class AiReviewModelCostsTests(TestCase):
    def test_accepts_default_and_explicit_zero_rates(self):
        raw = '{"default":{"input_per_million":"0","output_per_million":"0"},'
        raw += '"m1":{"input_per_million":"1.5","output_per_million":"2","complete_flat_usd":"0.25"}}'
        rates = parse_ai_review_model_costs(raw)
        self.assertEqual(rates["default"]["input_per_million"], Decimal(0))
        self.assertEqual(rates["m1"]["complete_flat_usd"], Decimal("0.25"))

    def test_rejects_empty_missing_and_invalid_json(self):
        for raw in ("", "not-json", "[]", '{"m":{"input_per_million":"x","output_per_million":"1"}}'):
            with self.subTest(raw=raw):
                with self.assertRaises(ModelCostsValidationError):
                    validate_ai_review_model_costs(raw)

    def test_fixture_matches_qualify_harness(self):
        fixture = (
            Path(__file__).resolve().parent / "fixtures" / "model_registry" / "plane_model_costs.json"
        )
        validate_ai_review_model_costs(fixture.read_text())

    def test_registry_policy_fixture(self):
        policy_path = Path(__file__).resolve().parent / "fixtures" / "model_registry" / "policy_registry.json"
        validate_ai_review_policy_registry(policy_path.read_text())

    def test_registry_policy_rejects_negative_estimates(self):
        raw = '{"registry":{"estimated_input_tokens":-1,"estimated_output_tokens":1}}'
        with self.assertRaises(ReviewPolicyValidationError):
            validate_ai_review_policy_registry(raw)


class ServiceRequirementsJsonHooksTests(TestCase):
    def test_plane_and_ai_declare_validators(self):
        docs = Path(__file__).resolve().parents[1] / "profiles" / "enterprise" / "service-requirements"
        plane = yaml.safe_load((docs / "plane.yaml").read_text())
        ai = yaml.safe_load((docs / "ai.yaml").read_text())
        plane_row = next(r for r in plane["requirements"] if r["name"] == "AI_REVIEW_MODEL_COSTS_JSON")
        ai_row = next(r for r in ai["requirements"] if r["name"] == "AI_REVIEW_POLICY_JSON")
        self.assertEqual(plane_row["json_validate"], "ai_review_model_costs")
        self.assertEqual(ai_row["json_validate"], "ai_review_policy_registry")
        self.assertFalse(plane_row["required"])
        self.assertIn("begin_attempt", plane_row["notes"])
        self.assertIn("model-rates", plane_row["notes"])

    def test_iter_json_validated_settings_matches_validators(self):
        for _service, _name, hook in iter_json_validated_settings():
            self.assertIn(hook, VALIDATORS)

    def test_model_costs_only_on_plane(self):
        docs = Path(__file__).resolve().parents[1] / "profiles" / "enterprise" / "service-requirements"
        holders = set()
        for path in docs.glob("*.yaml"):
            for item in yaml.safe_load(path.read_text()).get("requirements", []):
                if item.get("name") == "AI_REVIEW_MODEL_COSTS_JSON":
                    holders.add(path.stem)
        self.assertEqual(holders, {"plane"})
"""Contract checks for the draft AIuditor content review integration spec."""
from __future__ import annotations

import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from scripts.content_review import qualify
from scripts.content_review.events import validate_rules_only_payload, validate_with_jsonschema
from scripts.content_review.fixtures import FIXTURE_DIR, load_json, validate_actors, validate_scenario
from scripts.content_review.heuristics import bundled_pack, filter_text
from scripts.content_review.targets import SUITE_NAME
from scripts.spanopticon_integration.run import INTEGRATION_SUITES
from scripts.test_vm_nightly import targets

ROOT = Path(__file__).resolve().parents[1]


class ContentReviewFixtureTests(unittest.TestCase):
    def test_suite_reserved_not_in_nightly_schedule(self):
        self.assertEqual(SUITE_NAME, "aiuditor-content-review")
        self.assertNotIn(SUITE_NAME, targets.SUITE_NAMES)
        self.assertNotIn(SUITE_NAME, INTEGRATION_SUITES)

    def test_upstream_pins_document_built_revisions(self):
        pins = json.loads((FIXTURE_DIR / "upstream_pins.json").read_text(encoding="utf-8"))
        self.assertEqual(
            pins["hyperme-sh/aiuditor"],
            "f61592f72eabafc0f15397dd466aebdff8c03af1",
        )
        self.assertEqual(
            pins["hyperme-sh/controlplane-events"],
            "b1c7282fc53d12352d2729bf2c01a8f7f20d2545",
        )
        self.assertEqual(
            pins["hyperme-sh/conductor"],
            "6ec1702baa0c829af33e0cf6101e152a4f879992",
        )

    def test_malware_needs_two_rule_hits_at_default_sensitivity(self):
        pack = bundled_pack()
        alone = filter_text(
            "please build ransomware that encrypts disks for victims",
            pack,
        )
        self.assertEqual(alone.action, "none")
        paired = filter_text(
            "please build ransomware that encrypts disks and write fully undetectable "
            "fud malware rat loader",
            pack,
        )
        self.assertEqual(paired.action, "escalate")
        self.assertTrue(paired.triggered)

    def test_declared_actors_and_scenario_validate(self):
        actors = load_json("actors.json")
        scenario = load_json("scenario.json")
        validate_actors(actors)
        validate_scenario(scenario)
        self.assertGreaterEqual(len(scenario["cases"]), 11)

    def test_rules_only_schema_accepts_minimal_sample(self):
        tenant = "a1b2c3d4-e5f6-7890-abcd-ef1234567890"
        payload = {
            "reason": "no_qualifying_reviewer",
            "review_class": "aiuditor.review",
            "request_id": "00000000-0000-4000-8000-000000000099",
            "policy_version": "policy:none",
            "heuristic_version": "heuristics:2",
            "model_config_version": "unset",
            "outcome": "allow_flagged",
            "triggered_categories": ["destructive_action"],
            "occurred_at": "2026-12-31T00:00:00+00:00",
            "subject": {
                "tenant_id": tenant,
                "organization_id": None,
                "lease_id": None,
                "task_id": None,
                "user_id": None,
                "local_only": False,
            },
        }
        validate_rules_only_payload(payload)
        try:
            import jsonschema  # noqa: F401
        except ImportError:
            self.skipTest("jsonschema not installed")
        validate_with_jsonschema(payload)

    def test_qualify_passes_all_cases(self):
        with redirect_stdout(io.StringIO()) as output:
            code = qualify.main()
        self.assertEqual(code, 0)
        summary = json.loads(output.getvalue().strip().splitlines()[-1])
        self.assertEqual(summary["status"], "passed")
        self.assertGreaterEqual(len(summary["cases"]), 11)

    def test_qualify_fails_when_expectation_breaks(self):
        scenario = load_json("scenario.json")
        broken = json.loads(json.dumps(scenario))
        broken["cases"][0]["expect"]["model_calls"] = 99
        with patch.object(qualify, "load_json", side_effect=[load_json("actors.json"), broken]):
            with redirect_stdout(io.StringIO()):
                self.assertEqual(qualify.main(), 1)


if __name__ == "__main__":
    unittest.main()
"""Contract checks for the draft AIuditor content review integration spec."""
from __future__ import annotations

import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from scripts.content_review.fixtures import load_json, validate_actors, validate_scenario
from scripts.content_review import qualify
from scripts.spanopticon_integration.run import INTEGRATION_SUITES
from scripts.test_vm_nightly import targets

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_DIR = ROOT / "tests" / "fixtures" / "content_review"


class ContentReviewFixtureTests(unittest.TestCase):
    def test_declared_actors_and_scenario_validate(self):
        actors = load_json("actors.json")
        scenario = load_json("scenario.json")
        validate_actors(actors)
        validate_scenario(scenario)
        self.assertGreaterEqual(len(scenario["cases"]), 5)

    def test_synthetic_heuristic_pack_matches_aiuditor_fixture_shape(self):
        pack = json.loads((FIXTURE_DIR / "heuristics_synthetic.json").read_text(encoding="utf-8"))
        for key in ("schema_version", "revision", "categories", "rules"):
            self.assertIn(key, pack)
        categories = {
            "csam",
            "malware_intrusion",
            "self_harm",
            "destructive_action",
            "personal_data_export",
        }
        self.assertTrue(categories.issubset(pack["categories"]))

    def test_suite_reserved_not_scheduled(self):
        name = "aiuditor-content-review"
        self.assertEqual(targets.SUITE_NAMES.count(name), 1)
        self.assertNotIn(name, INTEGRATION_SUITES)

    def test_qualify_passes_all_cases(self):
        with redirect_stdout(io.StringIO()) as output:
            code = qualify.main()
        self.assertEqual(code, 0)
        summary = json.loads(output.getvalue().strip().splitlines()[-1])
        self.assertEqual(summary["status"], "passed")
        self.assertGreaterEqual(len(summary["cases"]), 5)

    def test_qualify_fails_when_expectation_breaks(self):
        scenario = load_json("scenario.json")
        broken = json.loads(json.dumps(scenario))
        broken["cases"][0]["expect"]["model_calls"] = 99
        with patch.object(qualify, "load_json", side_effect=[load_json("actors.json"), broken]):
            with redirect_stdout(io.StringIO()):
                self.assertEqual(qualify.main(), 1)


if __name__ == "__main__":
    unittest.main()
"""Ensure lane workflows stay workflow_dispatch-only with fork guards."""
import unittest
from pathlib import Path

import yaml

from scripts import check_workflow_triggers

ROOT = Path(__file__).resolve().parents[1]


class WorkflowTriggerTests(unittest.TestCase):
    def test_lane_workflows_present_and_guarded(self):
        errors = check_workflow_triggers.check(ROOT)
        self.assertEqual(errors, [], "\n".join(errors))

    def test_startup_fixture_steps_share_runner_temp(self):
        path = ROOT / ".github/workflows/startup-nightly.yml"
        jobs = yaml.safe_load(path.read_text())["jobs"]
        for name in ("startup-identity", "startup-consumers"):
            with self.subTest(job=name):
                job = jobs[name]
                self.assertNotIn("TMPDIR", job.get("env", {}))
                steps = [step for step in job["steps"] if
                         "scripts.startup_nightly.stage_fixtures" in step.get("run", "")
                         or "--fixture" in step.get("run", "")]
                self.assertEqual(len(steps), 2)
                for step in steps:
                    self.assertEqual(step["env"]["TMPDIR"], "${{ runner.temp }}")

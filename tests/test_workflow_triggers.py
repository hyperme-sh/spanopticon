"""Ensure lane workflows stay workflow_dispatch-only with fork guards."""
import unittest
from pathlib import Path

from scripts import check_workflow_triggers

ROOT = Path(__file__).resolve().parents[1]


class WorkflowTriggerTests(unittest.TestCase):
    def test_lane_workflows_present_and_guarded(self):
        errors = check_workflow_triggers.check(ROOT)
        self.assertEqual(errors, [], "\n".join(errors))
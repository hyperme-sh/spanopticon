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

    def test_scheduled_jobs_use_restricted_group_and_recheck_authorization(self):
        for workflow in check_workflow_triggers.SCHEDULER_WORKFLOWS:
            path = ROOT / ".github/workflows" / workflow
            jobs = yaml.safe_load(path.read_text())["jobs"]
            for name, job in jobs.items():
                with self.subTest(workflow=workflow, job=name):
                    if name == "aiuditor-postgres" and workflow == "spanopticon-integration.yml":
                        self.assertEqual(job["runs-on"], "ubuntu-24.04")
                        self.assertNotIn("environment", job)
                        self.assertEqual(job["needs"], "authorize")
                        self.assertEqual(job["steps"][1]["run"], "python3 -m scripts.ci_scheduler.authorize")
                        continue
                    if name == "keycloak-owner" and workflow == "spanopticon-integration.yml":
                        self.assertEqual(job["environment"], "production")
                        self.assertIn("keycloak-owner-ephemeral", job["runs-on"])
                        self.assertEqual(job["needs"], "authorize")
                        self.assertIn("needs.authorize.outputs.production == 'true'", job["if"])
                        continue
                    self.assertEqual(job["runs-on"]["group"], "spanopticon-test-vm")
                    self.assertEqual(job["runs-on"]["labels"], "debrunner")
                    if workflow == "startup-nightly.yml" and name == "gateway-only":
                        self.assertEqual(job["environment"], "test")
                        self.assertEqual(job["permissions"], {"contents": "read", "id-token": "write"})
                        self.assertIn("python3 -m scripts.startup_nightly.qualify_gateway",
                                      [step.get("run") for step in job["steps"]])
                        continue
                    if name != "authorize":
                        self.assertEqual(job["needs"], "authorize")
                        self.assertEqual(job["environment"], "test")
                        self.assertEqual(job["steps"][1]["run"], "python3 -m scripts.ci_scheduler.authorize")

    def test_startup_fixture_steps_share_private_memory(self):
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
                    self.assertEqual(step["env"]["TMPDIR"], "${{ steps.memory.outputs.dir }}")

    def test_gateway_dispatch_is_separate_from_scheduler(self):
        path = ROOT / ".github/workflows/startup-nightly.yml"
        workflow = yaml.safe_load(path.read_text())
        inputs = workflow[True]["workflow_dispatch"]["inputs"]
        self.assertIs(inputs["gateway_only"]["default"], False)
        self.assertFalse(inputs["scheduler_occurrence"]["required"])
        jobs = workflow["jobs"]
        self.assertIn("!inputs.gateway_only", jobs["authorize"]["if"])
        self.assertIn("inputs.gateway_only &&", jobs["gateway-only"]["if"])
        reject = jobs["gateway-only"]["steps"][0]
        self.assertEqual(reject["if"], "inputs.full_test || inputs.scheduler_occurrence != ''")
        self.assertEqual(reject["run"], "exit 1")
        self.assertIn("github.ref == 'refs/heads/main'", jobs["gateway-only"]["if"])
        self.assertIn("github.repository == 'hyperme-sh/spanopticon'", jobs["gateway-only"]["if"])
        self.assertIn("inputs.gateway_only && 'test-gateway-qualification'", workflow["concurrency"]["group"])

    def test_full_startup_dispatch_reuses_test_jobs(self):
        workflow = yaml.safe_load((ROOT / ".github/workflows/startup-nightly.yml").read_text())
        inputs = workflow[True]["workflow_dispatch"]["inputs"]
        self.assertIs(inputs["full_test"]["default"], False)
        self.assertEqual(workflow["env"]["STARTUP_FULL_TEST"], "${{ inputs.full_test }}")
        self.assertIn("!inputs.full_test", workflow["concurrency"]["cancel-in-progress"])
        for name in ("startup-identity", "startup-consumers", "portal-keycloak-browser"):
            job = workflow["jobs"][name]
            self.assertEqual(job["needs"], "authorize")
            self.assertEqual(job["environment"], "test")
            self.assertNotIn("scheduler_occurrence", job["if"])
            self.assertEqual(job["steps"][-1]["if"], "failure() && !inputs.full_test")

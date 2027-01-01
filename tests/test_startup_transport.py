import hmac
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import yaml
from scripts.startup_nightly import owner_transport as transport
from scripts.test_vm_nightly import ssh_compose

ROOT = Path(__file__).resolve().parents[1]


class TransportTests(unittest.TestCase):
    config = {"binding": {"version": 2, "oidc": {"broker_subject": "person"}}, "owner": {"tenant_id":"tenant"}}

    def test_step_scoped_credentials(self):
        jobs = yaml.safe_load((ROOT / ".github/workflows/startup-nightly.yml").read_text())["jobs"]
        for job, spec in jobs.items():
            steps = [step for step in spec["steps"] if "TEST_SSH_KEY" in step.get("env", {})]
            if job in ("startup-identity", "startup-consumers"):
                self.assertEqual(len(steps), 1)
                self.assertIn("--fixture", steps[0]["run"])
            else:
                self.assertFalse(steps)

    def test_rejects_unverified_dispatch(self):
        with self.assertRaises(ValueError):
            transport.connect({"NIGHTLY_SUITE":"startup-identity"})

    @patch.object(transport, "require_startup_dispatch")
    @patch.object(transport.time, "time", return_value=1800000000)
    def test_owner_specific_private_calls(self, clock, authorize):
        stamp = "a"*64
        with tempfile.TemporaryDirectory() as root:
            env = transport.connect(dict(
                NIGHTLY_SUITE="startup-consumers", TMPDIR=root, TEST_SSH_KEY="fixture",
                STACKS_TEST_SSH_TARGET="azureuser@192.0.2.1", STACKS_TEST_JUMP_HOST="azureuser@192.0.2.2",
                STACKS_TEST_KNOWN_HOSTS="pins", GH_TOKEN="excluded",
            ))
            authorize.assert_called_once()
            for owner in ("user", "auth", "acl"):
                expected = dict(person_id="person", status="reconciled", mapping_sha256=stamp)
                if owner == "auth":
                    expected.update(status="bound", tenant_id="tenant", broker_subject="person", permissions=[])
                with patch.object(ssh_compose.subprocess, "check_output", return_value=json.dumps(expected)) as call:
                    self.assertEqual(transport.reconcile(env, owner, self.config, stamp, "b"*64), expected)
                argv, = call.call_args.args
                self.assertEqual(argv[-1], "startup-" + owner)
                kwargs = call.call_args.kwargs
                self.assertFalse(kwargs["cwd"].exists())
                self.assertNotIn("b"*64, str(call.call_args))
                self.assertNotIn("TEST_SSH_KEY", kwargs["env"])
                proof = hmac.digest(b"b"*64, f"spanopticon-test-v1:{owner}:{stamp}:1800000000".encode(), "sha256")
                self.assertEqual(json.loads(kwargs["input"]), dict(mapping_sha256=stamp, issued=1800000000, proof=proof.hex()))

    @patch.object(transport, "remote_probe", return_value="{}")
    def test_missing_binding_or_wrong_reply_refused(self, probe):
        with self.assertRaises(ValueError):
            transport.reconcile({}, "other", self.config, "a"*64, "b"*64)
        probe.assert_not_called()
        with self.assertRaises(ValueError):
            transport.reconcile({}, "acl", self.config, "a"*64, "b"*64)
        with self.assertRaises(ValueError):
            ssh_compose.remote_probe({}, "compose-status", startup_input="data")

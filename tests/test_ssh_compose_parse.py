"""Compose status parsing for TEST plane SSH probes."""
import unittest
from unittest.mock import patch

from scripts.test_vm_nightly import ssh_compose
from scripts.test_vm_nightly.ssh_compose import parse_compose_ps


class SshComposeParseTests(unittest.TestCase):
    def test_pinned_transport_and_cleanup(self):
        env = dict(STACKS_TEST_SSH_TARGET="azureuser@192.0.2.1",
                   STACKS_TEST_JUMP_HOST="azureuser@192.0.2.2",
                   TEST_SSH_KEY="fixture", STACKS_TEST_KNOWN_HOSTS="pins")
        def transport(argv, *, cwd, **kwargs):
            self.assertEqual(argv[-1], "compose-status")
            self.assertEqual((cwd / "identity").stat().st_mode & 0o777, 0o600)
            self.assertNotIn("TEST_SSH_KEY", kwargs["env"])
            self.assertIn("StrictHostKeyChecking yes", (cwd / "config").read_text())
            self.assertEqual((cwd / "known_hosts").read_text(), "pins\n")
            return cwd
        with patch.object(ssh_compose.subprocess, "check_output", side_effect=transport):
            directory = ssh_compose.remote_compose_ps(env)
        self.assertFalse(directory.exists())

    def test_endpoint_cannot_inject_options(self):
        with self.assertRaises(ValueError):
            ssh_compose.address("azureuser@localhost\nProxyCommand false")

    def test_accepts_running_and_up(self):
        parse_compose_ps("api\tUp 2 hours (healthy)\nworker\tUp 3 minutes\n")

    def test_rejects_unhealthy_substring_trap(self):
        with self.assertRaisesRegex(ValueError, "unhealthy"):
            parse_compose_ps("api\tUp 2 hours (unhealthy)\n")

    def test_rejects_exited(self):
        with self.assertRaisesRegex(ValueError, "unhealthy"):
            parse_compose_ps("api\tExited (1) 2 hours ago\n")

    def test_rejects_mixed_running_and_exited(self):
        with self.assertRaisesRegex(ValueError, "unhealthy"):
            parse_compose_ps("api\tUp 2 hours (healthy)\nworker\tExited (137) 1 minute ago\n")

    def test_rejects_empty_output(self):
        with self.assertRaisesRegex(ValueError, "no services"):
            parse_compose_ps("   \n")
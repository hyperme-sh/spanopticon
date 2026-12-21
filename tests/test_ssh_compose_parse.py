"""Compose status parsing for TEST plane SSH probes."""
import unittest

from scripts.test_vm_nightly.ssh_compose import parse_compose_ps


class SshComposeParseTests(unittest.TestCase):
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
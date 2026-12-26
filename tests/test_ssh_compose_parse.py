"""Compose status parsing for TEST plane SSH probes."""
import unittest

from scripts.test_vm_nightly import ssh_compose
from scripts.test_vm_nightly.ssh_compose import parse_compose_ps


class SshComposeParseTests(unittest.TestCase):
    def test_remote_command_includes_all_flag(self):
        self.assertIn("ps --all", ssh_compose.compose_ps_remote_command())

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

class BudgetReadinessTests(unittest.TestCase):
    def test_budget_command_includes_no_credential(self):
        command = ssh_compose.budget_check_command()
        assert "exec -T payment" in command
        assert "/api/v1/health/budgets" in command
        assert "r.status==204" in command
        assert "TOKEN" not in command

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

class CoturnInventoryTests(unittest.TestCase):
    def test_reports_only_relay_images(self):
        rows = (
            "plane-test-coturn-1\tregistry/relay:v4.19.2\n"
            "unrelated\tprivate/other:1.0\n"
            "relay\tcoturn/coturn:4.19.2-r0-debian\n"
        )
        self.assertEqual(
            ssh_compose.coturn_images(rows),
            ["coturn/coturn:4.19.2-r0-debian", "registry/relay:v4.19.2"],
        )

    def test_absent_relay_is_an_empty_inventory(self):
        self.assertEqual(ssh_compose.coturn_images("postgres\tpostgres:17\n"), [])

    def test_invalid_row_is_not_an_empty_inventory(self):
        with self.assertRaises(ValueError):
            ssh_compose.coturn_images("invalid")

"""Compose status parsing for TEST plane SSH probes."""
import json
import unittest
import subprocess
from unittest.mock import call, patch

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

    def test_only_retry_initial_banner_timeout(self):
        env = dict(STACKS_TEST_SSH_TARGET="azureuser@192.0.2.1",
                   STACKS_TEST_JUMP_HOST="azureuser@192.0.2.2",
                   TEST_SSH_KEY="fixture", STACKS_TEST_KNOWN_HOSTS="pins")
        message = "Connection timed out during banner exchange\nConnection to UNKNOWN port 65535 timed out\n"
        timeout = subprocess.CalledProcessError(255, "ssh", output="", stderr=message)
        with patch.object(subprocess, "check_output", side_effect=[timeout, "ok"]) as run:
            self.assertEqual(ssh_compose.remote_probe(env, "pricing-http"), "ok")
            self.assertEqual(run.call_args_list[0].args, run.call_args_list[1].args)
        with patch.object(subprocess, "check_output", side_effect=timeout) as run:
            with self.assertRaises(subprocess.CalledProcessError):
                ssh_compose.remote_probe(env, "pricing-http")
            self.assertEqual(run.call_count, 2)
        for code, output, diagnostic, data in (
                (255, "", message, "proof"), (1, "", message, None),
                (255, "started", message, None), (255, "", "Permission denied", None)):
            failure = subprocess.CalledProcessError(code, "ssh", output=output, stderr=diagnostic)
            with patch.object(subprocess, "check_output", side_effect=failure) as run:
                with self.assertRaises(subprocess.CalledProcessError):
                    ssh_compose.remote_probe(env, "startup-user" if data else "pricing-http", startup_input=data)
                run.assert_called_once()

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


class CoturnInventoryTests(unittest.TestCase):
    @patch("scripts.test_vm_nightly.ssh_compose.remote_probe")
    def test_fixed_names_and_separate_service_version(self, remote):
        env = {}
        payload = {
            "running_coturn_images": ["coturn/coturn:4.19.2-r0-debian"],
            "coturn_host_service_package": "4.6.2-1",
        }
        remote.side_effect = [json.dumps(payload), "api\tUp 2 hours"]
        with patch("builtins.print") as output:
            ssh_compose.assert_plane_services_running(env)
        self.assertEqual(remote.call_args_list, [
            call(env, "coturn-inventory"), call(env, "compose-status"),
        ])
        output.assert_called_once_with(json.dumps(payload, sort_keys=True), flush=True)

    @patch("scripts.test_vm_nightly.ssh_compose.remote_probe")
    def test_absent_relay_is_distinct_from_bad_inventory(self, remote):
        payload = {"running_coturn_images": [], "coturn_host_service_package": "inactive"}
        remote.return_value = json.dumps(payload)
        with patch("builtins.print") as output:
            ssh_compose.report_coturn({})
        output.assert_called_once_with(json.dumps(payload, sort_keys=True), flush=True)
        for invalid in [
            None, {}, {**payload, "extra": "unexpected"},
            {**payload, "running_coturn_images": "not a list"},
            {**payload, "running_coturn_images": ["invalid image"]},
            {**payload, "coturn_host_service_package": "bad\nvalue"},
            {**payload, "running_coturn_images": ["x" * 512] * 2},
        ]:
            remote.return_value = json.dumps(invalid)
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                ssh_compose.report_coturn({})

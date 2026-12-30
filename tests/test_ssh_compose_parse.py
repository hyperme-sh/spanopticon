"""Compose status parsing for TEST plane SSH probes."""
import io
import json
import subprocess
import unittest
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


class BudgetReadinessTests(unittest.TestCase):
    def test_uses_fixed_guest_probe(self):
        env = {}
        with patch.object(ssh_compose, "remote_probe", return_value="budget-readiness-verified\n") as probe:
            ssh_compose.check_payment_budget_readiness(env)
        probe.assert_called_once_with(env, ssh_compose.BUDGET_READINESS_PROBE)

    def test_rejects_unexpected_guest_output(self):
        for reply in ("", "ok\n", "budget-readiness-verified\nextra"):
            with patch.object(ssh_compose, "remote_probe", return_value=reply):
                with self.assertRaisesRegex(ValueError, "budget writer readiness"):
                    ssh_compose.check_payment_budget_readiness({})


class CoturnInventoryTests(unittest.TestCase):
    @patch("scripts.test_vm_nightly.ssh_compose.remote_probe")
    def test_fixed_names_and_separate_service_version(self, remote):
        env = {}
        payload = {
            "running_coturn_images": ["coturn/coturn:4.19.2-r0-debian"],
            "coturn_host_service_package": "4.6.2-1",
        }
        remote.side_effect = [
            json.dumps(payload), "api\tUp 2 hours", "budget-readiness-verified\n",
        ]
        with patch("builtins.print") as output:
            ssh_compose.assert_plane_services_running(env)
        self.assertEqual(remote.call_args_list, [
            call(env, "coturn-inventory"),
            call(env, "compose-status"),
            call(env, ssh_compose.BUDGET_READINESS_PROBE),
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


class PricingBannerTests(unittest.TestCase):
    def test_only_retry_empty_banner_timeout_once(self):
        env = dict(STACKS_TEST_SSH_TARGET="azureuser@192.0.2.1",
                   STACKS_TEST_JUMP_HOST="azureuser@192.0.2.2",
                   TEST_SSH_KEY="fixture", STACKS_TEST_KNOWN_HOSTS="pins")
        banner = "Connection timed out during banner exchange\n"
        for code, output, diagnostic, retry in (
            (0, "ok", "notice\n", False),
            (255, "", banner, True),
            (1, "", banner, False),
            (255, "", "Host key verification failed", False),
            (255, "partial", banner, False),
        ):
            first = subprocess.CompletedProcess(["ssh"], code, output, diagnostic)
            with (self.subTest(code=code, diagnostic=diagnostic),
                  patch("sys.stderr", new_callable=io.StringIO) as log,
                  patch.object(subprocess, "run", return_value=first),
                  patch.object(subprocess, "check_output", return_value="ok") as second):
                if code and not retry:
                    with self.assertRaises(subprocess.CalledProcessError):
                        ssh_compose.remote_probe(env, "pricing-http")
                else:
                    self.assertEqual(ssh_compose.remote_probe(env, "pricing-http"), "ok")
                self.assertEqual(log.getvalue(), diagnostic)
                self.assertEqual(second.call_count, int(retry))

        for failure in (subprocess.CalledProcessError(255, "ssh", stderr=banner),
                        subprocess.TimeoutExpired("ssh", 85, stderr=banner.encode())):
            with (patch("sys.stderr", new_callable=io.StringIO) as log,
                  patch.object(subprocess, "run", return_value=subprocess.CompletedProcess(["ssh"], 255, "", banner),
                               side_effect=failure if isinstance(failure, subprocess.TimeoutExpired) else None),
                  patch.object(subprocess, "check_output", side_effect=failure) as second):
                with self.assertRaises(type(failure)):
                    ssh_compose.remote_probe(env, "pricing-http")
                self.assertEqual(log.getvalue(), banner)
                self.assertEqual(second.call_count, int(isinstance(failure, subprocess.CalledProcessError)))
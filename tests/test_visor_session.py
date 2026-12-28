"""Visor process cleanup without starting a desktop."""
import subprocess
import unittest
from unittest.mock import Mock, call

from scripts.test_vm_nightly.visor_session import shutdown


class VisorShutdown(unittest.TestCase):
    def test_timeout_kills_and_reaps_before_reporting_failure(self):
        host = Mock()
        host.wait.side_effect = [subprocess.TimeoutExpired("fixture", 10), -9]
        self.assertEqual(shutdown(host), 1)
        self.assertEqual(host.mock_calls, [
            call.stdin.close(), call.wait(timeout=10), call.kill(), call.wait(),
        ])

    def test_preserves_normal_exit_status(self):
        for status in (0, 7):
            host = Mock()
            host.wait.return_value = status
            self.assertEqual(shutdown(host), status)
            host.kill.assert_not_called()

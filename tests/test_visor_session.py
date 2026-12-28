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


class VisorStartup(unittest.TestCase):
    def test_reap_on_partial_readiness_or_termination(self):
        from unittest.mock import patch
        from scripts.test_vm_nightly import visor_session as visor

        for failure in ("alarm", "termination", "partial"):
            with (self.subTest(failure=failure), patch.object(visor, "signal") as signals,
                  patch.object(visor, "sys") as process, patch("builtins.print")):
                host = Mock()
                if failure == "partial":
                    host.stdout.readline.return_value = b"rea"
                elif failure == "termination":
                    host.stdout.readline.return_value = b"ready\n"
                    process.stdin.buffer.read.side_effect = visor.interrupt_session
                else:
                    host.stdout.readline.side_effect = visor.interrupt_session
                self.assertEqual(visor.serve(host, b"fixture\n"), 1)
                signals.signal.assert_any_call(signals.SIGTERM, visor.interrupt_session)
                signals.signal.assert_any_call(signals.SIGALRM, visor.interrupt_session)
                signals.alarm.assert_has_calls([call(10), call(0)])
                self.assertEqual(host.mock_calls[-2:], [call.kill(), call.wait()])

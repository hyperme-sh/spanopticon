import unittest
from unittest.mock import patch

from scripts.test_vm_nightly import ssh_compose


class IntegrationLockTests(unittest.TestCase):
    def session(self):
        workspace = patch.object(ssh_compose, "ssh_workspace")
        workspace.start().return_value.__enter__.return_value = (".", ["ssh"])
        self.addCleanup(workspace.stop)
        ready = patch.object(ssh_compose.select, "select", return_value=([1], [], []))
        ready.start()
        self.addCleanup(ready.stop)
        process = patch.object(ssh_compose.subprocess, "Popen")
        child = process.start().return_value.__enter__.return_value
        self.addCleanup(process.stop)
        child.stdout.readline.return_value = b"integration-ready\n"
        child.poll.return_value = None
        child.wait.return_value = 0
        return child

    def test_release_after_last_check(self):
        child = self.session()
        with ssh_compose.integration_lock({}):
            child.stdin.close.assert_not_called()
        child.stdin.close.assert_called_once()

    def test_missing_acknowledgement(self):
        child = self.session()
        child.stdout.readline.return_value = b""
        with self.assertRaises(RuntimeError), ssh_compose.integration_lock({}):
            self.fail("suite started without the lock")
        child.kill.assert_called_once()

    def test_lost_session_invalidates_result(self):
        child = self.session()
        with self.assertRaises(RuntimeError), ssh_compose.integration_lock({}):
            child.poll.return_value = 1

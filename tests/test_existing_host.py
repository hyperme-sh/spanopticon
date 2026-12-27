import unittest
from unittest.mock import patch

from scripts.test_vm_nightly import ssh_compose


class HostSetup(unittest.TestCase):
    @patch.object(ssh_compose, "remote_probe")
    def test_requires_guest_confirmation(self, remote):
        remote.return_value = "existing-host-confirmed\n"
        ssh_compose.check_host_setup({})
        remote.assert_called_once_with({}, "host-setup")
        for result in ("", "ok", "existing-host-confirmed\nextra"):
            remote.return_value = result
            with self.assertRaisesRegex(ValueError, "did not confirm"):
                ssh_compose.check_host_setup({})

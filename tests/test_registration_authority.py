import unittest
from unittest.mock import patch

from scripts.test_vm_nightly import ssh_compose


class RegistrationAuthority(unittest.TestCase):
    @patch.object(ssh_compose, "remote_probe")
    def test_exact_read_only_receipt(self, remote):
        remote.return_value = "host-registration-authority-confirmed\n"
        ssh_compose.check_registration_authority({})
        remote.assert_called_once_with({}, "host-registration-authority")
        for result in ("", "existing-host-confirmed\n", "host-registration-authority-confirmed\nextra"):
            remote.return_value = result
            with self.assertRaisesRegex(ValueError, "authority unavailable"):
                ssh_compose.check_registration_authority({})

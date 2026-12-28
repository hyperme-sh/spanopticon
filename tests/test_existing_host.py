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

    def test_full_nightly_passes_both_checks_to_shared_runner(self):
        from scripts.test_vm_nightly import run

        for args in ([], ["--suite", run.SUITE_NAMES[0]], ["--skip-ssh"]):
            with self.subTest(args=args), patch("sys.argv", ["nightly", *args]), \
                    patch.dict(run.os.environ, {}, clear=True), patch.object(run, "refuse_unprovisioned"), \
                    patch.object(ssh_compose, "assert_plane_services_running"), \
                    patch.object(ssh_compose, "check_host_setup") as membership, \
                    patch.object(ssh_compose, "check_registration_authority") as authority, \
                    patch.object(run.suites, "run_selected", return_value=1) as selected:
                result = run.main()
                self.assertEqual(result, 1)
                selected.assert_called_once()
                results = selected.call_args.args[-1]
                for check, name in ((membership, "existing-host-membership"),
                                    (authority, "host-registration-authority")):
                    if args:
                        check.assert_not_called()
                        self.assertNotIn(name, results)
                    else:
                        check.assert_called_once()
                        self.assertEqual(results[name], "ok")

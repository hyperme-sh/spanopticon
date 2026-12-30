from contextlib import redirect_stdout
import io
import json
import subprocess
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

    def test_host_failures_remain_blocking_without_hiding_other_checks(self):
        from scripts.test_vm_nightly import run

        for first, second in ((True, False), (False, True), (True, True)):
            output = io.StringIO()
            with self.subTest(first=first, second=second), redirect_stdout(output), \
                    patch("sys.argv", ["nightly"]), patch.dict(run.os.environ, {}, clear=True), \
                    patch.object(run, "refuse_unprovisioned"), \
                    patch.object(ssh_compose, "integration_lock") as access, \
                    patch.object(ssh_compose, "assert_plane_services_running"), \
                    patch.object(ssh_compose, "check_host_setup") as membership, \
                    patch.object(ssh_compose, "check_registration_authority") as authority, \
                    patch.object(run.suites, "run_suite", return_value="ok") as suite:
                if first:
                    membership.side_effect = subprocess.CalledProcessError(1, "private")
                if second:
                    authority.side_effect = ValueError("private")
                self.assertEqual(run.main(), 1)
                access.assert_called_once()
                membership.assert_called_once()
                authority.assert_called_once()
                self.assertEqual(suite.call_count, len(run.SUITE_NAMES))
                self.assertNotIn("private", output.getvalue())
                report = json.loads(output.getvalue())
                self.assertEqual(report["status"], "failed")
                self.assertEqual(report["suites"]["existing-host-membership"], "failed" if first else "ok")
                self.assertEqual(report["suites"]["host-registration-authority"], "failed" if second else "ok")

    def test_full_nightly_passes_both_checks_to_shared_runner(self):
        from scripts.test_vm_nightly import run

        for args in ([], ["--suite", run.SUITE_NAMES[0]], ["--skip-ssh"]):
            with self.subTest(args=args), patch("sys.argv", ["nightly", *args]), \
                    patch.dict(run.os.environ, {}, clear=True), patch.object(run, "refuse_unprovisioned"), \
                    patch.object(ssh_compose, "integration_lock") as access, \
                    patch.object(ssh_compose, "assert_plane_services_running"), \
                    patch.object(ssh_compose, "check_host_setup") as membership, \
                    patch.object(ssh_compose, "check_registration_authority") as authority, \
                    patch.object(run.suites, "run_selected", return_value=1) as selected:
                result = run.main()
                self.assertEqual(access.call_count, int("--skip-ssh" not in args))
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

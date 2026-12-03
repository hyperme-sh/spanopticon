import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from examples.operator.passwords import verify_password
from profiles.minimum.check import main as check_profile
from profiles.minimum.setup import main as setup_profile


class MinimumIssuerConfigTests(unittest.TestCase):
    def test_setup_writes_private_credentials_and_uses_fixed_openssl_arguments(self):
        with TemporaryDirectory() as directory:
            root = Path(directory) / 'config'

            def write_key(argv, *, cwd, check):
                self.assertEqual(cwd, root)
                self.assertTrue(check)
                self.assertIn(argv[-1], ('issuer.key', 'issuer.pub'))
                (cwd / argv[-1]).touch()

            with patch.dict(os.environ, MINIMUM_CONFIG=str(root)), patch('profiles.minimum.setup.subprocess.run', side_effect=write_key) as run:
                setup_profile([])
            self.assertEqual(run.call_count, 2)
            accounts = json.loads((root / 'accounts.json').read_text())
            clients = json.loads((root / 'clients.json').read_text())
            self.assertEqual(root.stat().st_mode & 0o777, 0o700)
            self.assertEqual((root / 'clients.json').stat().st_mode & 0o777, 0o600)
            for name, account in accounts.items():
                self.assertEqual(account['tenant_id'], clients[name]['tenant_id'])
                self.assertTrue(verify_password(clients[name]['password'], account['password_hash']))

    def test_upgrade_preserves_existing_account_and_private_client_configuration(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            accounts = root / 'accounts.json'
            accounts.write_text(json.dumps({'owner': {'tenant_id': 'tenant', 'subject': 'subject', 'password_hash': 'a' * 64}}))
            accounts.chmod(0o400)
            clients = root / 'clients.json'
            clients.write_text(json.dumps({'owner': {'tenant_id': 'tenant', 'password': 'original test credential'}}))
            previous_clients = clients.read_bytes()
            with patch.dict(os.environ, MINIMUM_CONFIG=directory):
                setup_profile(['--upgrade-password-hashes'])
            account = json.loads(accounts.read_text())['owner']
            self.assertEqual(account['subject'], 'subject')
            self.assertEqual(account['tenant_id'], 'tenant')
            self.assertTrue(verify_password('original test credential', account['password_hash']))
            self.assertEqual(accounts.stat().st_mode & 0o777, 0o400)
            self.assertEqual(clients.read_bytes(), previous_clients)

    def test_profile_rejects_other_or_linked_config_files(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            args = ['--api', 'http://localhost:8000', '--issuer', 'http://localhost:8001']
            (root / 'other.json').write_text('{}')
            (root / 'clients.json').symlink_to(root / 'other.json')
            with patch.dict(os.environ, MINIMUM_CONFIG=directory), patch('profiles.minimum.check.check') as check:
                with patch('sys.stderr'):
                    with self.assertRaises(SystemExit):
                        setup_profile([str(root / 'elsewhere')])
                    with self.assertRaises(SystemExit):
                        check_profile([*args, '--accounts', str(root / 'other.json')])
                    with self.assertRaises(SystemExit):
                        check_profile(args)
                check.assert_not_called()
            self.assertFalse((root / 'elsewhere').exists())

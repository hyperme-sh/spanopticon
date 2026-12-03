import contextlib
import io
from pathlib import Path
import unittest
from unittest.mock import patch

from verification import (
    helm_recovery,
    human_helm_check,
    keycloak_helm_check,
    operator_helm_check,
    rollover_check,
)


class HelmFixtureCommandTests(unittest.TestCase):
    def test_commands_use_the_working_directory_for_fixture_files(self):
        fixture = Path('/job/verification/config')
        issuer = 'http://127.0.0.1:8080/realms/minimum'
        api = 'http://127.0.0.1:8000'
        cases = (
            (human_helm_check, 'prepare', ['prepare'], (fixture,), {}),
            (human_helm_check, 'check', ['check', issuer, api], (fixture, issuer, api), {'retry': False}),
            (human_helm_check, 'check', ['retry', issuer, api], (fixture, issuer, api), {'retry': True}),
            (keycloak_helm_check, 'main', [issuer, api], (fixture, issuer, api, False), {}),
            (keycloak_helm_check, 'main', [issuer, api, '--restored'], (fixture, issuer, api, True), {}),
            (helm_recovery, 'drill', [issuer], (fixture, issuer), {}),
            (helm_recovery, 'verify', [issuer, api], (issuer, api), {}),
            (rollover_check, 'main', ['rotate', issuer, api], ('rotate', fixture, issuer, api), {}),
            (rollover_check, 'main', ['verify', issuer, api], ('verify', fixture, issuer, api), {}),
            (operator_helm_check, 'main', [issuer, api], (issuer, api), {}),
        )
        for module, target, argv, expected, options in cases:
            with self.subTest(module=module.__name__, argv=argv), patch.object(Path, 'cwd', return_value=fixture):
                with patch.object(module, target) as operation:
                    module.cli(argv)
                operation.assert_called_once_with(*expected, **options)

    def test_prepare_refuses_an_explicit_fixture_path(self):
        with patch.object(human_helm_check, 'prepare') as prepare:
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                human_helm_check.cli(['prepare', '/another/fixture'])
        prepare.assert_not_called()

    def test_service_tokens_read_the_fixed_fixture_credentials_file(self):
        with (
            patch.object(Path, 'read_text', autospec=True, return_value='{"owner":"fixture-value"}') as read,
            patch.object(keycloak_helm_check, 'urlopen') as request,
        ):
            request.return_value.__enter__.return_value = io.StringIO('{"access_token":"fixture-result"}')
            tokens = keycloak_helm_check.service_tokens('http://127.0.0.1:8080/realms/minimum')
        read.assert_called_once_with(Path('credentials.json'))
        self.assertEqual(tokens, {'owner': 'fixture-result'})

    def test_worker_restart_is_bound_to_the_disposable_node(self):
        container = 'a' * 64
        node = 'verification-123456789a-control-plane'
        with patch.object(operator_helm_check.subprocess, 'run') as run:
            with self.assertRaisesRegex(ValueError, 'disposable verification node'):
                operator_helm_check.restart_worker('another-node', 'containerd://' + container)
            with self.assertRaisesRegex(ValueError, 'containerd worker ID'):
                operator_helm_check.restart_worker(node, 'unrecognized')
            run.assert_not_called()
            operator_helm_check.restart_worker(node, 'containerd://' + container)
        run.assert_called_once_with(
            ['docker', 'exec', node, 'crictl', 'stop', '--timeout', '1', container],
            check=True, timeout=30, stdout=operator_helm_check.subprocess.DEVNULL,
        )

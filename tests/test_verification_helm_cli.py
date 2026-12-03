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
            (helm_recovery, 'verify', [issuer, api], (fixture, issuer, api), {}),
            (rollover_check, 'main', ['rotate', issuer, api], ('rotate', fixture, issuer, api), {}),
            (rollover_check, 'main', ['verify', issuer, api], ('verify', fixture, issuer, api), {}),
            (operator_helm_check, 'main', [issuer, api, 'node'], (fixture, issuer, api, 'node'), {}),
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

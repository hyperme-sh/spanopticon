"""Offline staging checks with no external credentials or requests."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts.startup_nightly import stage_fixtures as stage


class FixtureTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(dir="/dev/shm", prefix="span-startup.")
        self.addCleanup(tmp.cleanup)
        self.env = dict(TMPDIR=tmp.name, RUNNER_TEMP=tmp.name, NIGHTLY_SUITE="startup-identity",
                        STARTUP_KEY_VAULT=stage.VAULT, KEYCLOAK_INTERNAL_URL=stage.ISSUER)
        self.fixture = {
            "environment": "test", "version": 1, "tenant_id": "tenant",
            "identities": [{"subject": "one", "broker_subject": "two"}],
            "foreign_organization_id": "foreign",
            "runtime": {k: "test-fixture-startup-" + k.replace("_", "-") for k in stage.BASE | stage.CONSUMERS},
            "consumers": ["keys", "marketplace", "plane", "gateway"],
            "origins": {k: "https://api.test.hyperme.sh" for k in ("auth", "acl", "keys", "marketplace", "plane", "gateway")}
        }
        self.fixture["origins"]["user"] = "https://user.test.hyperme.sh"

    def resolve(self):
        return stage.stage({**self.env, "STARTUP_TEST_FIXTURES": json.dumps(self.fixture)})

    @patch.object(stage, "read_secret")
    def test_requires_scheduler(self, read):
        with self.assertRaises(ValueError):
            self.resolve()
        read.assert_not_called()

    @patch.object(stage, "require_startup_nightly")
    @patch.object(stage, "read_secret")
    def test_refuse_previous_mapping_before_vault_access(self, read, gate):
        self.fixture["runtime"]["mapping"] = "test-fixture-startup-mapping"
        del self.fixture["runtime"]["mapping_p384"]
        with self.assertRaisesRegex(ValueError, "Undeclared startup secrets"):
            self.resolve()
        read.assert_not_called()

    @patch.object(stage, "require_startup_nightly")
    @patch.object(stage, "read_secret")
    def test_rejects_foreign_secret_before_read(self, read, gate):
        self.fixture["runtime"]["owner_password"] = "test-fixture-startup-user"
        with self.assertRaises(ValueError):
            self.resolve()
        read.assert_not_called()

    @patch.object(stage, "require_startup_nightly")
    @patch.object(stage, "read_secret", side_effect=RuntimeError)
    def test_missing_input_cleans_private_directory(self, read, gate):
        with self.assertRaises(RuntimeError):
            self.resolve()
        self.assertFalse((Path(self.env["TMPDIR"]) / "startup-owner-fixture").exists())

    @patch.object(stage, "require_startup_nightly")
    @patch.object(stage, "observe_token", return_value="scoped")
    @patch.object(stage, "validate")
    @patch.object(stage, "read_secret", return_value="{}")
    @patch.object(stage, "login", return_value="fresh")
    def test_identity_only(self, login, read, validate, observe, gate):
        validate.return_value = {"binding": {"version": 2, "oidc": self.fixture["identities"][0]},
                                 "owner": {"tenant_id": "tenant"}}
        root = self.resolve()
        self.assertTrue((root / "fixture.json").is_file())
        self.assertEqual({c.args[0] for c in read.call_args_list},
                         {self.fixture["runtime"][key] for key in stage.BASE})
        self.assertTrue(all(path.stat().st_mode & 0o777 == 0o600 for path in root.iterdir()))

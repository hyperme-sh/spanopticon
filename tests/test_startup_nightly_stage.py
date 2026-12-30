"""Offline staging checks with no external credentials or requests."""
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from scripts.startup_nightly import stage_fixtures as stage
from startup.nightly import LANE, fixture_environment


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

    @patch.object(stage.subprocess, "run")
    def test_version_bound_consumer_targets(self, run):
        org = str(uuid4())
        mapping = {"binding": {"platform_admin": {"one": True, "two": False},
                               "organizations": {"one": {"organization_id": org, "tenant_id": str(uuid4())}}}}
        fields = dict(organization_id=org, key_id=str(uuid4()), listing_id=str(uuid4()),
                      lease_id=str(uuid4()), foreign_tenant_id=str(uuid4()), key_prefix="a"*16,
                      catalog_id="selected", foreign_catalog_id="other")
        key = "a"*16 + "." + "b"*43
        tags = {"startup_" + k: v for k, v in fields.items()}
        def resolve(metadata, value=key):
            run.return_value = Mock(stdout=json.dumps(dict(key=value, metadata=metadata)))
            return stage.consumer_record(self.fixture, mapping)

        self.assertEqual(resolve(tags), (fields, key))
        run.assert_called_once()
        self.assertNotIn(key, str(run.call_args))
        for invalid in (None, {}, tags | {"extra": "unknown"}, tags | {"startup_key_prefix": "c"*16},
                        tags | {"startup_foreign_catalog_id": "selected"}):
            with self.assertRaises(ValueError):
                resolve(invalid)
        self.fixture["targets"] = fields
        self.assertEqual(resolve(None), (fields, key))
        with self.assertRaises(ValueError):
            resolve(tags | {"startup_listing_id": str(uuid4())})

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
        self.fixture["runtime"]["gateway_control_key"] = stage.CONTROL_SLOT
        validate.return_value = {"binding": {"version": 2, "oidc": self.fixture["identities"][0]},
                                 "owner": {"tenant_id": "tenant"}}
        root = self.resolve()
        document = json.loads((root / "fixture.json").read_text())
        env = dict(self.env, CI_SCHEDULER_LANE=LANE)
        self.assertEqual(fixture_environment(env, document), {**env, **document["environment"]})
        for field in ("CI_SCHEDULER_LANE", "NIGHTLY_SUITE", "TEST_SSH_KEY", "STACKS_TEST_SSH_TARGET",
                      "STARTUP_OWNER_TRANSPORT", "STARTUP_KEYCLOAK_TOOL"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                fixture_environment(env, {"environment": {**document["environment"], field: "other"}})
        for value in (None, "", "   "):
            with self.subTest(value=value), self.assertRaises(ValueError):
                fixture_environment(env, {"environment": {**document["environment"], "STARTUP_AUTH_URL": value}})
        del document["environment"]["STARTUP_USER_TOKEN_FILE"]
        with self.assertRaises(ValueError):
            fixture_environment(env, document)
        self.assertTrue((root / "fixture.json").is_file())
        self.assertEqual({c.args[0] for c in read.call_args_list},
                         {self.fixture["runtime"][key] for key in stage.BASE})
        self.assertTrue(all(path.stat().st_mode & 0o777 == 0o600 for path in root.iterdir()))

    @patch.object(stage, "read_secret")
    def test_control_read_errors_hide_command_and_response(self, read):
        names = {"gateway_control_key": stage.CONTROL_SLOT}
        for error, reason in (
            (subprocess.TimeoutExpired("private", 30), "vault timeout"),
            (subprocess.CalledProcessError(1, "private", stderr="private"), "vault read failed"),
            (ValueError("private"), "invalid vault response"),
        ):
            with self.subTest(reason=reason):
                read.side_effect = error
                with self.assertRaises(stage.ControlUnavailable) as raised:
                    stage.control_key(names, "renter")
                self.assertEqual(str(raised.exception), reason)

    @patch.object(stage, "read_secret")
    def test_control_slot_and_prefix(self, read):
        renter = "a" * 16 + "." + "b" * 43
        with self.assertRaisesRegex(stage.ControlUnavailable, "slot undeclared"):
            stage.control_key({"gateway_control_key": "other"}, renter)
        read.assert_not_called()
        names = {"gateway_control_key": stage.CONTROL_SLOT}
        for invalid in (renter, renter[:-1] + "c", "bad"):
            read.return_value = invalid
            reason = "invalid key format" if invalid == "bad" else "same prefix as renter"
            with self.assertRaisesRegex(stage.ControlUnavailable, reason):
                stage.control_key(names, renter)
        read.return_value = "c" * 16 + "." + "d" * 43
        self.assertEqual(stage.control_key(names, renter), read.return_value)
        read.assert_called_with(stage.CONTROL_SLOT)

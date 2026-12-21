"""Startup nightly fixture staging contract."""
import base64
import io
import json
import os
import tarfile
import tempfile
import unittest
from pathlib import Path

from scripts.startup_nightly import stage_fixtures


def _identity_envelope(extra_files: dict | None = None) -> dict:
    files = {
        "mapping.json": json.dumps({"binding": {"version": 1}}),
        "broker.token": "broker-secret",
        **(extra_files or {}),
    }
    return {
        "fixture": {
            "owner": "hyperme-sh/spanopticon",
            "isolated": True,
            "broker_token_file": "broker.token",
            "foreign_organization_id": "00000000-0000-4000-8000-000000009999",
            "state_dir": "state",
            "environment": {
                "STARTUP_IDENTITY_CONFIG_FILE": "mapping.json",
                "STARTUP_AUTH_URL": "https://auth.test.hyperme.sh",
            },
        },
        "files": files,
    }


def _consumers_envelope() -> dict:
    return {
        "consumers": {
            "owner": "hyperme-sh/spanopticon",
            "isolated": True,
            "broker_token_file": "broker.token",
            "same_email_token_file": "same.token",
            "consumer_key_file": "key.secret",
            "state_dir": "consumer-state",
            "foreign_organization_id": "00000000-0000-4000-8000-000000009995",
            "environment": {"STARTUP_IDENTITY_CONFIG_FILE": "mapping.json"},
            "targets": {},
            "consumer_urls": {},
        },
        "files": {
            "mapping.json": json.dumps({"binding": {"version": 1}}),
            "broker.token": "broker-secret",
            "same.token": "other-secret",
            "key.secret": "prefix.secret",
        },
    }


class StartupFixtureStageTests(unittest.TestCase):
    def test_stage_materializes_bundle_files_with_private_mode(self):
        with tempfile.TemporaryDirectory() as temporary:
            environment = {
                "TMPDIR": temporary,
                "STARTUP_IDENTITY_FIXTURE_BUNDLE": base64.b64encode(
                    json.dumps(_identity_envelope()).encode()
                ).decode(),
                "STARTUP_CONSUMERS_FIXTURE_BUNDLE": base64.b64encode(
                    json.dumps(_consumers_envelope()).encode()
                ).decode(),
            }
            root = stage_fixtures.stage(environment)
            broker = root / "identity" / "broker.token"
            self.assertTrue(broker.is_file())
            self.assertEqual(broker.stat().st_mode & 0o777, 0o600)
            self.assertTrue((root / "identity" / "state").is_dir())

    def test_refuses_path_traversal_in_bundle(self):
        envelope = _identity_envelope({"../escape": "x"})
        with tempfile.TemporaryDirectory() as temporary:
            environment = {
                "TMPDIR": temporary,
                "STARTUP_IDENTITY_FIXTURE_BUNDLE": base64.b64encode(
                    json.dumps(envelope).encode()
                ).decode(),
                "STARTUP_CONSUMERS_FIXTURE_BUNDLE": base64.b64encode(
                    json.dumps(_consumers_envelope()).encode()
                ).decode(),
            }
            with self.assertRaisesRegex(ValueError, "path refused"):
                stage_fixtures.stage(environment)

    def test_fails_when_referenced_file_missing(self):
        envelope = _identity_envelope()
        del envelope["files"]["broker.token"]
        with tempfile.TemporaryDirectory() as temporary:
            environment = {
                "TMPDIR": temporary,
                "STARTUP_IDENTITY_FIXTURE_BUNDLE": base64.b64encode(
                    json.dumps(envelope).encode()
                ).decode(),
                "STARTUP_CONSUMERS_FIXTURE_BUNDLE": base64.b64encode(
                    json.dumps(_consumers_envelope()).encode()
                ).decode(),
            }
            with self.assertRaisesRegex(ValueError, "missing staged file"):
                stage_fixtures.stage(environment)

    def test_tar_gz_bundle_extracts_fixture_and_files(self):
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
            identity = _identity_envelope()["fixture"]
            data = json.dumps(identity).encode()
            info = tarfile.TarInfo("fixture.json")
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
            for name, content in _identity_envelope()["files"].items():
                payload = content if isinstance(content, bytes) else content.encode()
                member = tarfile.TarInfo(name)
                member.size = len(payload)
                archive.addfile(member, io.BytesIO(payload))
        identity_b64 = base64.b64encode(buffer.getvalue()).decode()
        with tempfile.TemporaryDirectory() as temporary:
            environment = {
                "TMPDIR": temporary,
                "STARTUP_IDENTITY_FIXTURE_BUNDLE": identity_b64,
                "STARTUP_CONSUMERS_FIXTURE_BUNDLE": base64.b64encode(
                    json.dumps(_consumers_envelope()).encode()
                ).decode(),
            }
            root = stage_fixtures.stage(environment)
            self.assertTrue((root / "identity" / "mapping.json").is_file())

    def test_refuses_missing_bundles(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaisesRegex(ValueError, "STARTUP_IDENTITY_FIXTURE_BUNDLE"):
                stage_fixtures.stage({"TMPDIR": temporary})

    def test_conflicting_relative_files_stay_isolated_per_bundle(self):
        identity = _identity_envelope()
        identity["files"]["broker.token"] = "identity-broker"
        identity["files"]["mapping.json"] = json.dumps({"suite": "identity"})
        consumers = _consumers_envelope()
        consumers["files"]["broker.token"] = "consumer-broker"
        consumers["files"]["mapping.json"] = json.dumps({"suite": "consumers"})
        with tempfile.TemporaryDirectory() as temporary:
            environment = {
                "TMPDIR": temporary,
                "STARTUP_IDENTITY_FIXTURE_BUNDLE": base64.b64encode(
                    json.dumps(identity).encode()
                ).decode(),
                "STARTUP_CONSUMERS_FIXTURE_BUNDLE": base64.b64encode(
                    json.dumps(consumers).encode()
                ).decode(),
            }
            root = stage_fixtures.stage(environment)
            self.assertEqual(
                (root / "identity" / "broker.token").read_text(),
                "identity-broker",
            )
            self.assertEqual(
                (root / "consumers" / "broker.token").read_text(),
                "consumer-broker",
            )
            fixture = json.loads((root / "fixture.json").read_text())
            consumer_doc = json.loads((root / "consumers.json").read_text())
            self.assertEqual(Path(fixture["broker_token_file"]).read_text(), "identity-broker")
            self.assertEqual(
                Path(consumer_doc["broker_token_file"]).read_text(),
                "consumer-broker",
            )
            self.assertEqual(
                json.loads(Path(fixture["environment"]["STARTUP_IDENTITY_CONFIG_FILE"]).read_text()),
                {"suite": "identity"},
            )
            self.assertEqual(
                json.loads(
                    Path(consumer_doc["environment"]["STARTUP_IDENTITY_CONFIG_FILE"]).read_text()
                ),
                {"suite": "consumers"},
            )

    def test_written_manifest_paths_are_absolute_from_any_cwd(self):
        with tempfile.TemporaryDirectory() as temporary:
            environment = {
                "TMPDIR": temporary,
                "STARTUP_IDENTITY_FIXTURE_BUNDLE": base64.b64encode(
                    json.dumps(_identity_envelope()).encode()
                ).decode(),
                "STARTUP_CONSUMERS_FIXTURE_BUNDLE": base64.b64encode(
                    json.dumps(_consumers_envelope()).encode()
                ).decode(),
            }
            root = stage_fixtures.stage(environment)
            previous = os.getcwd()
            try:
                os.chdir("/")
                for name in ("fixture.json", "consumers.json"):
                    document = json.loads((root / name).read_text())
                    for path in stage_fixtures.collect_manifest_paths(document):
                        selected = Path(path)
                        self.assertTrue(selected.is_absolute(), path)
                        self.assertTrue(selected.exists(), path)
                        self.assertIn(root.resolve(), selected.resolve().parents)
            finally:
                os.chdir(previous)
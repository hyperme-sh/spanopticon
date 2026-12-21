"""Startup nightly fixture staging contract."""
import base64
import json
import tempfile
import unittest
from pathlib import Path

from scripts.startup_nightly import stage_fixtures


class StartupFixtureStageTests(unittest.TestCase):
    def test_stage_writes_json_under_tmpdir(self):
        identity = {"owner": {"id": "fixture"}}
        consumers = {"consumers": []}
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
            self.assertEqual(root, Path(temporary) / "startup-owner-fixture")
            self.assertEqual(json.loads((root / "fixture.json").read_text()), identity)
            self.assertEqual(json.loads((root / "consumers.json").read_text()), consumers)

    def test_refuses_missing_bundles(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaisesRegex(ValueError, "STARTUP_IDENTITY_FIXTURE_BUNDLE"):
                stage_fixtures.stage({"TMPDIR": temporary})
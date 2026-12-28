import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.startup_nightly import keycloak_owner_tool as owner


class KeycloakOwnerToolTests(unittest.TestCase):
    def test_dependency_is_local_and_importable_without_site_packages(self):
        real_run = subprocess.run

        def run(command, **kwargs):
            self.assertNotIn("GITHUB_TOKEN", kwargs["env"])
            if command[0] != "git":
                self.assertIn("-S", command)
                return real_run(command, **kwargs)
            self.assertEqual(command[-3:-1], ["v0.16.1", owner.IDENTITY_REPO])
            source = Path(command[-1]) / "src/controlplane_identity"
            source.mkdir(parents=True)
            (source / "__init__.py").touch()
            (source / "startup.py").write_text("def validate(): return True")
            (source / "unused.py").touch()
            return subprocess.CompletedProcess(command, 0)

        with tempfile.TemporaryDirectory() as tmp, patch.object(owner.subprocess, "run", side_effect=run) as calls:
            root = Path(tmp)
            tool = root / "startup_identity.py"
            tool.write_text("from controlplane_identity.startup import validate\nassert validate()\n")
            self.assertEqual(owner.prepare_startup_tool(root), tool.resolve())
            self.assertEqual(calls.call_count, 2)
            self.assertFalse((root / "controlplane_identity/unused.py").exists())

    def test_missing_owner_stops_before_download(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(owner.subprocess, "run") as run:
            with self.assertRaises(ValueError):
                owner.prepare_startup_tool(Path(tmp))
            run.assert_not_called()

    def test_both_jobs_propagate_preparation_failure(self):
        workflow = Path(".github/workflows/startup-nightly.yml").read_text()
        self.assertEqual(workflow.count(" tool=$(python3 -m scripts.startup_nightly.keycloak_owner_tool"), 2)
        self.assertEqual(workflow.count('echo "tool=$tool" >> "$GITHUB_OUTPUT"'), 2)

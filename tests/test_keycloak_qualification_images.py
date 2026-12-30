"""Keep disposable Keycloak qualification on one immutable image."""
from pathlib import Path
import unittest

from scripts.keycloak.disposable import KEYCLOAK_IMAGE


class QualificationImages(unittest.TestCase):
    def test_shell_qualifiers_match_disposable_import(self):
        self.assertRegex(
            KEYCLOAK_IMAGE,
            r"^quay\.io/keycloak/keycloak:\d+\.\d+\.\d+@sha256:[0-9a-f]{64}$",
        )
        root = Path(__file__).resolve().parents[1]
        for script in (
            "profiles/minimum/qualify.sh",
            "scripts/ephemeral_compose_integration.sh",
            "scripts/ephemeral_enterprise_helm_smoke.sh",
            "verification/qualify-helm.sh",
        ):
            with self.subTest(script=script):
                words = (root / script).read_text(encoding="utf-8").split()
                images = [word for word in words if word.startswith("quay.io/keycloak/keycloak:")]
                self.assertEqual(images, [KEYCLOAK_IMAGE])

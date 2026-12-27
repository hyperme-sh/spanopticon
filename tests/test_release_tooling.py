import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.keycloak import fetch_tooling
from scripts.test_vm_nightly import suites


class ReleaseToolingTests(unittest.TestCase):
    def test_refuse_unversioned_plane(self):
        for value in ("latest", "a" * 40, "v1.0.1-rc", "v1.2.3/other"):
            with self.assertRaises(ValueError):
                suites._checkout_plane(Path("."), value)

    @patch.object(fetch_tooling, "urlopen")
    @patch.object(fetch_tooling.json, "load")
    def test_keycloak_release_must_match_source(self, load, fetch):
        pin = {"tag": "v26.8.12", "revision": "a" * 40}
        load.side_effect = [{"token": "example"}, {"config": {"digest": "sha256:" + "1" * 64}},
                            {"config": {"Labels": {"org.opencontainers.image.revision": "b" * 40}}}]
        with self.assertRaisesRegex(ValueError, "source mismatch"):
            fetch_tooling.release_revision(pin)
        self.assertTrue(fetch.call_args_list[1].args[0].full_url.endswith("/manifests/" + pin["tag"]))

import copy
import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from release.accepted import verify_owner_runtime
from scripts.owner_runtime_patch import baseline_image, compare, main, openapi, previous_release, PolicyError


class OwnerRuntimePatchTests(unittest.TestCase):
    def test_latest_same_line_immutable_baseline(self):
        stable = {"tag_name": "v0.1.4", "immutable": True, "prerelease": False, "draft": False}
        other = {**stable, "tag_name": "v0.2.0"}
        older = {**stable, "tag_name": "v0.1.0"}
        test = {**stable, "tag_name": "v0.1.9", "prerelease": True}

        def fetch(path):
            self.assertIn("/releases?", path)
            return [older, test, other, stable]

        self.assertEqual(previous_release("hyperme-sh/user-service", "v0.1.5", fetch), stable)
        with self.assertRaisesRegex(PolicyError, "older"):
            previous_release("hyperme-sh/user-service", "v0.1.3", fetch)
        with self.assertRaisesRegex(PolicyError, "immutable"):
            previous_release("hyperme-sh/user-service", "v0.1.5",
                             lambda _: [{**stable, "immutable": False}])

    def test_baseline_resolves_only_the_prior_stable_version_and_source(self):
        repository = 'hyperme-sh/auth-service'
        release = {"tag_name": "v0.1.4", "immutable": True, "prerelease": False, "draft": False}
        fetch = Mock(side_effect=[
            [{**release, "assets": [{"name": "runtime.json", "digest": "not a selector"}]}],
            {"sha": "a" * 40},
        ])
        self.assertEqual(baseline_image(repository, "v0.1.5", fetch=fetch),
                         (f"ghcr.io/{repository}/runtime:v0.1.4", "a" * 40))
        self.assertEqual([call.args[0] for call in fetch.call_args_list], [
            f"repos/{repository}/releases?per_page=100&page=1",
            f"repos/{repository}/commits/v0.1.4",
        ])

    def test_verify_candidate_pulls_tag_then_checks_digest_and_source(self):
        repository = 'hyperme-sh/auth-service'
        image = f"ghcr.io/{repository}/runtime:v0.1.5"
        digest = "sha256:" + "c" * 64
        revision = "a" * 40
        labels = {"org.opencontainers.image.source": f"https://github.com/{repository}",
                  "org.opencontainers.image.revision": revision}
        pull = SimpleNamespace(stdout=f"Pulling image\nDigest: {digest}\n")
        inspect = SimpleNamespace(stdout=json.dumps(labels))
        result = SimpleNamespace(stdout=b'{"openapi":"3.1.0"}')
        run = Mock(side_effect=[pull, inspect, result])
        self.assertEqual(openapi(image, repository, revision, expected_digest=digest, run=run), {"openapi": "3.1.0"})
        commands = [item.args[0] for item in run.call_args_list]
        self.assertEqual(commands[0], ["docker", "pull", image])
        self.assertEqual(commands[1][-1], image)
        self.assertIn("--pull=never", commands[2])
        self.assertIn(image, commands[2])
        self.assertTrue(all(digest not in command for command in commands))

        with self.assertRaisesRegex(PolicyError, "differs from the verified OCI digest"):
            verify_owner_runtime(image, repository, revision, "sha256:" + "d" * 64,
                                 run=Mock(return_value=pull))
        with self.assertRaisesRegex(PolicyError, "no unique OCI digest"):
            verify_owner_runtime(image, repository, revision, digest,
                                 run=Mock(return_value=SimpleNamespace(stdout="no digest")))
        for bad_labels in ({}, {**labels, "org.opencontainers.image.revision": "b" * 40},
                           {**labels, "org.opencontainers.image.source": "https://github.com/example/other"}):
            with self.subTest(labels=bad_labels), self.assertRaisesRegex(PolicyError, "expected source revision"):
                verify_owner_runtime(image, repository, revision, digest,
                                     run=Mock(side_effect=[pull, SimpleNamespace(stdout=json.dumps(bad_labels))]))

    def test_retained_user_image_may_omit_source_url_but_still_needs_digest_and_revision(self):
        repository = 'hyperme-sh/user-service'
        image = f"ghcr.io/{repository}/runtime:v0.1.4"
        revision = "a" * 40
        digest = "sha256:" + "c" * 64
        pull = SimpleNamespace(stdout=f"Digest: {digest}\n")
        labels = SimpleNamespace(stdout=json.dumps({"org.opencontainers.image.revision": revision}))
        for expected in (None, "invalid"):
            run = Mock()
            with self.subTest(expected=expected), self.assertRaisesRegex(PolicyError, "Invalid expected"):
                verify_owner_runtime(image, repository, revision, expected, run=run)
            run.assert_not_called()
        self.assertEqual(verify_owner_runtime(image, repository, revision, digest,
                                              run=Mock(side_effect=[pull, labels])), digest)
        with self.assertRaisesRegex(PolicyError, "expected source revision"):
            verify_owner_runtime(image, repository, "b" * 40, digest, run=Mock(side_effect=[pull, labels]))

    def test_main_uses_version_tags_for_candidate_and_baseline(self):
        repository = 'hyperme-sh/auth-service'
        revision = "a" * 40
        prior_revision = "b" * 40
        prior_digest = "sha256:" + "e" * 64
        digest = "sha256:" + "c" * 64
        release = {"tag_name": "v0.1.4", "immutable": True, "prerelease": False, "draft": False}
        document = {"openapi": "3.1.0", "info": {"title": "Owner"}, "paths": {"/devices": {"get": {}}}}
        with patch("scripts.owner_runtime_patch.github",
                   side_effect=[{"sha": revision}, [release], {"sha": prior_revision}]), \
             patch("scripts.owner_runtime_patch.openapi",
                   side_effect=[copy.deepcopy(document), copy.deepcopy(document)]) as export:
            main(repository, "v0.1.5", revision, digest, baseline_tag="v0.1.4",
                 baseline_revision=prior_revision, baseline_digest=prior_digest)
        self.assertEqual(export.call_args_list[0].args,
                         (f"ghcr.io/{repository}/runtime:v0.1.4", repository, prior_revision))
        self.assertEqual(export.call_args_list[0].kwargs, {"expected_digest": prior_digest})
        self.assertEqual(export.call_args_list[1].args,
                         (f"ghcr.io/{repository}/runtime:v0.1.5", repository, revision))
        self.assertEqual(export.call_args_list[1].kwargs, {"expected_digest": digest})

    def test_no_openapi_read_without_an_independently_approved_exact_baseline(self):
        repository = 'hyperme-sh/auth-service'
        revision = "a" * 40
        prior_revision = "b" * 40
        digest = "sha256:" + "c" * 64
        prior = {"tag_name": "v0.1.4", "immutable": True, "prerelease": False, "draft": False}
        approved = {"baseline_tag": "v0.1.4", "baseline_revision": prior_revision,
                    "baseline_digest": "sha256:" + "d" * 64}
        for patch_values, reason in (
            ({"baseline_digest": None}, "Approved prior"),
            ({"baseline_digest": "invalid"}, "Approved prior"),
            ({"baseline_tag": "v0.1.3"}, "differs from the latest immutable"),
            ({"baseline_revision": "e" * 40}, "differs from the latest immutable"),
        ):
            with self.subTest(patch_values=patch_values), \
                 patch("scripts.owner_runtime_patch.github",
                       side_effect=[{"sha": revision}, [prior], {"sha": prior_revision}]), \
                 patch("scripts.owner_runtime_patch.openapi") as export, \
                 self.assertRaisesRegex(PolicyError, reason):
                main(repository, "v0.1.5", revision, digest, **{**approved, **patch_values})
            export.assert_not_called()

    def test_preserves_existing_api_and_accepts_qualified_internal_additions(self):
        prior = {
            "openapi": "3.1.0",
            "info": {"title": "owner", "version": "0.1.0"},
            "paths": {"/api/v1/devices/{device}": {"get": {"description": "Read a device"}}},
        }
        patch = copy.deepcopy(prior)
        patch["info"]["version"] = "0.1.1"
        patch["paths"]["/api/v1/internal/identity"] = {"post": {"description": "Resolve owner"}}
        compare(copy.deepcopy(prior), copy.deepcopy(patch))
        changed = copy.deepcopy(patch)
        changed["paths"]["/api/v1/devices/{device}"]["get"]["security"] = []
        with self.assertRaisesRegex(PolicyError, "changes an existing"):
            compare(copy.deepcopy(prior), changed)
        changed = copy.deepcopy(patch)
        changed["paths"]["/api/v1/retire"] = {"post": {}}
        with self.assertRaisesRegex(PolicyError, "adds a public"):
            compare(copy.deepcopy(prior), changed)

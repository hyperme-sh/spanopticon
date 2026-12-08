import copy
import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from release.accepted import verify_owner_runtime
from scripts.owner_runtime_patch import cli, compare, main, openapi, previous_release, PolicyError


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

    def test_openapi_runs_only_the_local_image_from_the_tag_selected_pull(self):
        repository = 'hyperme-sh/auth-service'
        image = f"ghcr.io/{repository}/runtime:v0.1.5"
        digest = "sha256:" + "c" * 64
        image_id = "sha256:" + "a" * 64
        pull = SimpleNamespace(stdout=f"Pulling image\nDigest: {digest}\n")
        inspection = {"Id": image_id, "RepoDigests": [f"ghcr.io/{repository}/runtime@{digest}"]}
        result = SimpleNamespace(stdout=b'{"openapi":"3.1.0"}')
        run = Mock(side_effect=[pull, SimpleNamespace(stdout=json.dumps(inspection)), result])
        self.assertEqual(openapi(image, repository, run=run), {"openapi": "3.1.0"})
        commands = [item.args[0] for item in run.call_args_list]
        self.assertEqual(commands[0], ["docker", "pull", image])
        self.assertEqual(commands[1][-1], image)
        self.assertIn("--pull=never", commands[2])
        self.assertIn(image_id, commands[2])
        self.assertNotIn(image, commands[2])
        self.assertTrue(all(digest not in command for command in commands))

        with self.assertRaisesRegex(PolicyError, "no unique OCI digest"):
            verify_owner_runtime(image, repository,
                                 run=Mock(return_value=SimpleNamespace(stdout="no digest")))
        for bad, reason in (({"RepoDigests": []}, "differs from the selected pull"),
                            ({"Id": None}, "has no local image ID")):
            run = Mock(side_effect=[pull, SimpleNamespace(stdout=json.dumps({**inspection, **bad}))])
            with self.subTest(bad=bad), self.assertRaisesRegex(PolicyError, reason):
                openapi(image, repository, run=run)
            self.assertEqual(run.call_count, 2)

    def test_cli_admits_only_exact_immutable_tags_for_candidate_and_baseline(self):
        repository = 'hyperme-sh/auth-service'
        prior = {"tag_name": "v0.1.4", "immutable": True, "prerelease": False, "draft": False,
                 "assets": [{"name": "runtime.json", "digest": "not a selector"}]}
        candidate = {**prior, "tag_name": "v0.1.5"}
        ref = lambda tag: {"ref": f"refs/tags/{tag}", "object": {"type": "commit", "sha": "a" * 40}}
        document = {"openapi": "3.1.0", "info": {"title": "Owner"}, "paths": {"/devices": {"get": {}}}}
        with patch("scripts.owner_runtime_patch.github",
                   side_effect=[[prior], prior, ref("v0.1.4"), candidate, ref("v0.1.5")]) as fetch,              patch("scripts.owner_runtime_patch.openapi",
                   side_effect=[copy.deepcopy(document), copy.deepcopy(document)]) as export:
            cli([repository, "v0.1.5", "--baseline-tag", "v0.1.4"])
        self.assertEqual([call.args for call in export.call_args_list],
                         [(f"ghcr.io/{repository}/runtime:v0.1.4", repository),
                          (f"ghcr.io/{repository}/runtime:v0.1.5", repository)])
        self.assertEqual([call.args[0] for call in fetch.call_args_list],
                         [f"repos/{repository}/{suffix}" for suffix in (
                             "releases?per_page=100&page=1", "releases/tags/v0.1.4", "git/ref/tags/v0.1.4",
                             "releases/tags/v0.1.5", "git/ref/tags/v0.1.5")])
        with self.assertRaises(SystemExit):
            cli([repository, "v0.1.5", "--baseline-tag", "v0.1.4", "--baseline-digest", "ignored"])

    def test_no_openapi_read_for_unapproved_baseline_or_candidate(self):
        repository = 'hyperme-sh/auth-service'
        prior = {"tag_name": "v0.1.4", "immutable": True, "prerelease": False, "draft": False}
        candidate = {**prior, "tag_name": "v0.1.5", "draft": True}
        ref = {"ref": "refs/tags/v0.1.4", "object": {"type": "commit", "sha": "a" * 40}}
        for tag, reason, replies in (
            ("v0.1.3", "differs from the latest immutable", [[prior]]),
            ("v0.1.4", "published stable", [[prior], prior, ref, candidate]),
            ("v0.1.4", "tag mismatch", [[prior], prior, ref, prior]),
        ):
            with self.subTest(tag=tag, reason=reason),                  patch("scripts.owner_runtime_patch.github", side_effect=replies),                  patch("scripts.owner_runtime_patch.openapi") as export,                  self.assertRaisesRegex(PolicyError, reason):
                main(repository, "v0.1.5", baseline_tag=tag)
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

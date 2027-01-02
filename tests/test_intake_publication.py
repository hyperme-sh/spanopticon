# Exercise registry version creation without any registry or Azure access.

from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = (ROOT / '.github/workflows/publish-intake.yml').read_text()


class AzureRuntimeContract(unittest.TestCase):
    def test_publication_runs_only_for_main_push_and_mirrors_to_acr(self):
        trigger = WORKFLOW.split("permissions:", 1)[0]
        self.assertIn("branches: [main]", trigger)
        self.assertNotIn("tags:", trigger)
        self.assertNotIn("workflow_dispatch:", trigger)
        self.assertNotIn("workflow_run:", trigger)
        self.assertIn("queue: max", WORKFLOW)
        self.assertIn("needs: [tag, image]", WORKFLOW)
        self.assertIn("docker build -f intake/Dockerfile", WORKFLOW)
        self.assertIn("ghcr.io/hyperme-sh/spanopticon/intake", WORKFLOW)
        self.assertIn("check_intake_mirror_prerequisites.py", WORKFLOW)
        self.assertIn("azure/login@", WORKFLOW)
        self.assertIn("SPANOPTICON_INTAKE_ACR_CLIENT_ID", WORKFLOW)
        self.assertIn("ACR_NAME: ${{ vars.ACR_NAME }}", WORKFLOW)
        self.assertIn('az acr login --name "$ACR_NAME"', WORKFLOW)
        self.assertIn('server="$ACR_NAME.azurecr.io"', WORKFLOW)
        self.assertIn('docker login "$server"', WORKFLOW)
        self.assertIn('ACR_IMAGE="$server/spanopticon-intake" bash scripts/mirror-test-image.sh', WORKFLOW)
        self.assertNotIn("INFRA_TEST_DISPATCH_TOKEN", WORKFLOW)
        self.assertNotIn("repository_dispatch", WORKFLOW)
        self.assertNotIn("FyberLabs/infra/dispatches", WORKFLOW)

    def test_release_line_numbers_and_retry(self):
        select_tag = runpy.run_path(ROOT / "scripts/allocate-test-tag.py")["select_tag"]
        tags = ["v0.1.2", "v0.1.9", "v0.1.10", "v0.1.11-rc.1", "v0.2.20", "v0.1.099"]
        self.assertEqual(select_tag("0.1", tags, []), ("v0.1.11", True))
        self.assertEqual(select_tag("0.1", tags, ["v0.1.9"]), ("v0.1.9", False))
        self.assertEqual(select_tag("0.3", tags, []), ("v0.3.0", True))
        with self.assertRaises(ValueError):
            select_tag("0.1.5", tags, [])
        with self.assertRaises(ValueError):
            select_tag("0.1", tags, ["v0.1.2", "v0.1.9"])

    def test_version_copy_distinguishes_missing_drift_and_provider_failure(self):
        script = (ROOT / "scripts/mirror-test-image.sh").read_text()
        definitions = script[script.index("inspect_tag()"):script.index('inspect_tag "$source_ref:$version"')]
        mock = r'''
skopeo() {
  [[ "$4" == "oci-archive:$RUNNER_TEMP/checked-runtime.tar" ]] || return 8
  [[ "$5" == "docker://fixture.azurecr.io/test:v1.2.3" ]] || return 8
  echo "$*" > "$CALLS"
}
docker() {
  case "$1 $2 $3" in
    'buildx imagetools inspect')
      [[ "$5" == --raw ]] || return 8
      if [[ -f "$CALLS" ]]; then printf '%s\n' "$DIGEST"; return; fi
      case "$STATUS" in
        exact) printf '%s\n' "$DIGEST";;
        drift) printf 'sha256:%064d\n' 2;;
        missing) printf 'ERROR: %s: not found\n' "$4" >&2; return 1;;
        unauthorized) printf 'ERROR: authentication required\n' >&2; return 1;;
      esac ;;
    *) return 9;;
  esac
}
'''
        with tempfile.TemporaryDirectory() as temp:
            for status, success, copy in (
                    ('exact', True, False), ('drift', True, False),
                    ('missing', True, True), ('unauthorized', False, False)):
                with self.subTest(status=status):
                    calls = Path(temp) / status
                    result = subprocess.run(
                        ['bash', '-euo', 'pipefail', '-c',
                         mock + definitions + '\nensure_version "fixture.azurecr.io/test:v1.2.3"'],
                        env={'STATUS': status, 'DIGEST': 'sha256:' + 'a' * 64,
                             'RUNNER_TEMP': temp, 'DOCKER_CONFIG': temp, 'version': 'v1.2.3',
                             'source_ref': 'fixture.example.org/image', 'CALLS': str(calls)},
                        capture_output=True, text=True, check=False,
                    )
                    self.assertEqual(result.returncode == 0, success, result.stderr)
                    self.assertEqual(calls.exists(), copy)


class GenesisPublication(unittest.TestCase):
    def test_genesis_shares_the_tag_but_has_its_own_archive_and_identity(self):
        build, mirror = WORKFLOW.split("  genesis-image:\n")[1].split("  genesis-mirror:\n")
        self.assertIn("needs: tag", build)
        self.assertIn("needs: [tag, genesis-image]", mirror)
        fixture = (ROOT / ".github/workflows/ephemeral-compose-integration.yml").read_text()
        checkout = fixture.split("repository: s3r-ch/SociACL", 1)[1].split("persist-credentials:", 1)[0]
        self.assertIn("repository: s3r-ch/SociACL" + checkout, build)
        self.assertIn('profiles/enterprise/genesis/build.sh candidates/genesis/typescript/ids "$RUNNER_TEMP/app"', build)
        self.assertIn('spanopticon-genesis:ci "$RUNNER_TEMP/app"', build)
        for job in (build, mirror):
            self.assertIn("ghcr.io/hyperme-sh/spanopticon/genesis", job)
            self.assertIn("name: genesis-runtime", job)
            self.assertIn("needs.tag.outputs.version", job)
            self.assertNotIn("SPANOPTICON_INTAKE_ACR_CLIENT_ID", job)
        self.assertIn("SPANOPTICON_GENESIS_ACR_CLIENT_ID", mirror)
        self.assertIn('ACR_IMAGE="$server/spanopticon-genesis" bash scripts/mirror-test-image.sh', mirror)


if __name__ == '__main__':
    unittest.main()

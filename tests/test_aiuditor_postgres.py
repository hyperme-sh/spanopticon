"""Contract checks only. PostgreSQL runs in the hourly integration job."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import yaml

from scripts.spanopticon_integration.aiuditor_results import verify


COMMIT = "test_rules_only_owner_transaction[False]"
ROLLBACK = "test_rules_only_owner_transaction[True]"
REPLAY = "test_refusal_batch_persists_and_restart"


def case(name, child="", module="test_content_review_outbox_postgres"):
    return f'<testcase classname="integration.{module}" name="{name}">{child}</testcase>'


class AIuditorPostgresTests(unittest.TestCase):
    def check_report(self, cases):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "results.xml"
            path.write_text(f"<testsuites><testsuite>{cases}</testsuite></testsuites>")
            with redirect_stdout(StringIO()) as summary:
                verify(path)
            return summary.getvalue()

    def test_summary_names_commit_rollback_and_refusal_replay(self):
        summary = self.check_report(case(REPLAY) + case(COMMIT) + case(ROLLBACK) + case("other"))
        self.assertIn("AIuditor PostgreSQL: 4 passed", summary)
        for name, label in ((COMMIT, "commit"), (ROLLBACK, "rollback"), (REPLAY, "refusal replay")):
            self.assertIn(f"test_content_review_outbox_postgres::{name} ({label}): passed", summary)

    def test_each_required_case_must_pass_exactly_once_in_its_module(self):
        required = (COMMIT, ROLLBACK, REPLAY)
        for name in required:
            others = "".join(case(other) for other in required if other != name)
            for replacement in (
                "", case(name) * 2, case(name, module="another_suite"),
                case(name, "<skipped/>"), case(name, "<failure/>"), case(name, "<error/>"),
            ):
                with self.subTest(name=name, replacement=replacement), self.assertRaises(ValueError):
                    self.check_report(others + replacement)

    def test_incomplete_suite_fails(self):
        complete = case(COMMIT) + case(ROLLBACK) + case(REPLAY)
        with self.assertRaises(ValueError):
            self.check_report("")
        for tag in ("skipped", "failure", "error"):
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                self.check_report(complete + case("other", f"<{tag}/>"))

    def test_hourly_job_is_independent_of_shared_test(self):
        path = Path(__file__).resolve().parents[1] / ".github/workflows/spanopticon-integration.yml"
        job = yaml.safe_load(path.read_text())["jobs"]["aiuditor-postgres"]
        self.assertEqual(job["needs"], "authorize")
        self.assertEqual(job["runs-on"], "ubuntu-24.04")
        self.assertNotIn("environment", job)
        self.assertNotIn("secrets.", str(job))
        self.assertEqual(job["permissions"], {"contents": "read"})
        steps = job["steps"]
        self.assertEqual(steps[1]["run"], "python3 -m scripts.ci_scheduler.authorize")
        for step in steps:
            if step.get("uses", "").startswith("actions/checkout@"):
                self.assertIs(step["with"]["persist-credentials"], False)
        suite = next(step for step in steps if step.get("id") == "suite")
        self.assertIn("openssl rand", suite["run"])
        self.assertIn("127.0.0.1::5432", suite["run"])
        self.assertIn('docker rm -f "$db"', suite["run"])
        self.assertIn("-p conftest -p machine_postgres integration", suite["run"])
        self.assertIn("scripts.spanopticon_integration.aiuditor_results", steps[-1]["run"])
        self.assertIn('tee -a "$GITHUB_STEP_SUMMARY"', steps[-1]["run"])
        self.assertEqual(steps[-1]["shell"], "bash")

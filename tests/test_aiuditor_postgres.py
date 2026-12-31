"""Contract checks only. PostgreSQL runs in the hourly integration job."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import yaml

from scripts.spanopticon_integration.aiuditor_results import verify


def case(parameter, child="", module="test_content_review_outbox_postgres"):
    return (
        f'<testcase classname="integration.{module}" '
        f'name="test_rules_only_owner_transaction[{parameter}]">{child}</testcase>'
    )


class AIuditorPostgresTests(unittest.TestCase):
    def check_report(self, cases):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "results.xml"
            path.write_text(f"<testsuites><testsuite>{cases}</testsuite></testsuites>")
            verify(path)

    def test_both_outcomes(self):
        self.check_report(case(False) + case(True))

    def test_incomplete_results_fail(self):
        both = case(False) + case(True)
        for report in (
            "", case(False), case(True), both + case(True),
            case(False) + case(True, module="another_suite"),
            case(False, "<skipped/>") + case(True),
            case(False) + case(True, "<failure/>"),
            both + '<testcase name="other"><error/></testcase>',
            both + '<testcase name="other"><skipped/></testcase>',
        ):
            with self.subTest(report=report), self.assertRaises(ValueError):
                self.check_report(report)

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
        self.assertEqual(steps[-1]["shell"], "bash")

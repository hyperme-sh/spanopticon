"""Nightly failure issue reporter contract."""
import unittest
from unittest import mock

from scripts.ci_scheduler import report_failure


class ReportFailureTests(unittest.TestCase):
    def test_lane_marker_round_trip(self):
        env = {
            "GITHUB_REPOSITORY": "hyperme-sh/spanopticon",
            "GITHUB_SERVER_URL": "https://github.com",
            "GITHUB_RUN_ID": "1",
            "GITHUB_WORKFLOW": "wf",
            "GITHUB_JOB": "job",
        }
        body = report_failure.issue_body("spanopticon-nightly", env, None)
        match = report_failure._MARKER.search(body)
        self.assertIsNotNone(match)
        self.assertEqual(match.group("lane"), "spanopticon-nightly")

    def test_creates_issue_when_none_open(self):
        env = {
            "GITHUB_REPOSITORY": "hyperme-sh/spanopticon",
            "CI_SCHEDULER_LANE": "spanopticon-nightly",
            "GITHUB_TOKEN": "token",
            "GITHUB_SERVER_URL": "https://github.com",
            "GITHUB_RUN_ID": "99",
            "GITHUB_WORKFLOW": "TEST VM nightly",
            "GITHUB_JOB": "nightly",
        }
        calls = []

        def fake_api(method, url, token, payload=None):
            calls.append((method, url, payload))
            if method == "GET" and "search/issues" in url and "is%3Aopen" in url:
                return {"items": []}
            if method == "GET" and "search/issues" in url and "is%3Aclosed" in url:
                return {
                    "items": [
                        {
                            "number": 12,
                            "html_url": "https://github.com/hyperme-sh/spanopticon/issues/12",
                            "body": report_failure.lane_marker("spanopticon-nightly"),
                        }
                    ]
                }
            if method == "POST" and url.endswith("/issues"):
                return {"number": 44}
            raise AssertionError((method, url))

        with mock.patch.object(report_failure, "_api_request", side_effect=fake_api):
            self.assertEqual(report_failure.report(env), 0)
        create = [c for c in calls if c[0] == "POST" and c[1].endswith("/issues")][0]
        self.assertIn("Previously closed", create[2]["body"])
        self.assertIn("https://github.com/hyperme-sh/spanopticon/actions/runs/99", create[2]["body"])

    def test_comments_on_existing_open_issue(self):
        env = {
            "GITHUB_REPOSITORY": "hyperme-sh/spanopticon",
            "CI_SCHEDULER_LANE": "spanopticon-startup-nightly",
            "GITHUB_TOKEN": "token",
            "GITHUB_SERVER_URL": "https://github.com",
            "GITHUB_RUN_ID": "100",
            "GITHUB_WORKFLOW": "Startup nightly",
            "GITHUB_JOB": "startup-identity",
        }

        def fake_api(method, url, token, payload=None):
            if method == "GET" and "is%3Aopen" in url:
                return {
                    "items": [
                        {
                            "number": 7,
                            "body": report_failure.lane_marker("spanopticon-startup-nightly"),
                        }
                    ]
                }
            if method == "POST" and "/issues/7/comments" in url:
                self.assertIn("actions/runs/100", payload["body"])
                return {}
            raise AssertionError((method, url))

        with mock.patch.object(report_failure, "_api_request", side_effect=fake_api):
            self.assertEqual(report_failure.report(env), 0)

    def test_skips_outside_spanopticon(self):
        self.assertEqual(report_failure.report({"GITHUB_REPOSITORY": "other/repo"}), 0)
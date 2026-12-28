"""Contracts for the scheduler-only Portal browser case. No browser or network."""
import contextlib
import io
import json
from pathlib import Path
import unittest
from unittest.mock import Mock

import yaml

from scripts.startup_nightly import portal_browser as portal

ROOT = Path(__file__).resolve().parents[1]
SUBJECT = "b76eae99-ae44-45ec-a4fc-abcf86dc737d"


class PortalBrowserTests(unittest.TestCase):
    def test_job_is_independent_and_fixture_is_step_scoped(self):
        path = ROOT / ".github/workflows/startup-nightly.yml"
        job = yaml.safe_load(path.read_text())["jobs"]["portal-keycloak-browser"]
        self.assertEqual(job["needs"], "authorize")
        self.assertEqual(job["environment"], "test")
        self.assertIn("refs/heads/main", job["if"])
        self.assertEqual(job["steps"][1]["run"], "python3 -m scripts.ci_scheduler.authorize")
        self.assertEqual(job["permissions"]["id-token"], "write")
        secret = "STARTUP_TEST_FIXTURES"
        steps = [step for step in job["steps"] if secret in str(step)]
        self.assertEqual(len(steps), 1)
        self.assertIn("scripts.startup_nightly.portal_browser", steps[0]["run"])
        self.assertNotIn("continue-on-error", steps[0])

    def test_fixture_only_accepts_test_operator(self):
        credentials = dict(username="startup-nightly-operator", password="x" * 36, otp_seed="a" * 40)
        doc = dict(version=1, site_origin=portal.PORTAL, auth_origin="https://api.test.hyperme.sh",
                   expected=dict(broker_subject=SUBJECT),
                   login=dict(driver="startup-nightly-oidc-v1", credentials=credentials))
        self.assertEqual(portal.fixture(json.dumps(doc)), (credentials, SUBJECT))
        for key, value in (("site_origin", "https://other.invalid"), ("login", dict(driver="other")),
                           ("expected", dict(broker_subject=""))):
            with self.assertRaises(ValueError):
                portal.fixture(json.dumps({**doc, key: value}))
        for key in credentials:
            with self.assertRaises(ValueError):
                portal.fixture(json.dumps({**doc, "login": {**doc["login"], "credentials": {**credentials, key: ""}}}))

    def test_hidden_broker_preserves_portal_pkce_and_state(self):
        url = (portal.OIDC + "auth?client_id=" + portal.CLIENT + "&redirect_uri=" + portal.CALLBACK
               + "&code_challenge_method=S256&code_challenge=example&state=a%2Bb&nonce=z")
        self.assertEqual(portal.broker_handoff(url), url + "&kc_idp_hint=startup-nightly")
        for invalid in (url + "&kc_idp_hint=other", url + "&code_challenge=second",
                        url.replace("S256", "plain"), url.replace("example", ""),
                        url.replace(portal.CALLBACK, "https://other.invalid/callback"),
                        url.replace(portal.OIDC, "https://other.invalid/"), url + "#fragment"):
            with self.subTest(url=invalid), self.assertRaises(ValueError):
                portal.broker_handoff(invalid)

    def test_only_expected_callback_with_code_counts(self):
        target = portal.CALLBACK
        self.assertTrue(portal.returned(target + "?code=example", target))
        for url in (target, target + "?code=", target + "?code=x&error=denied",
                    target + "/other?code=x", target.replace("https:", "http:") + "?code=x"):
            self.assertFalse(portal.returned(url, target))

    def test_form_checks_method_and_exact_action_before_fill(self):
        page = Mock()
        field = page.locator.return_value
        field.evaluate.return_value = ("post", portal.PASSWORD + "?state=example")
        self.assertIs(portal.form(page, "#password", portal.PASSWORD), field)
        for action in (("get", portal.PASSWORD), ("post", portal.OTP),
                       ("post", "https://other.invalid/login-actions/authenticate")):
            field.evaluate.return_value = action
            with self.assertRaises(ValueError):
                portal.form(page, "#password", portal.PASSWORD)

    def test_signed_in_session_must_match(self):
        session = dict(accountSubject=SUBJECT, accessToken="example")
        portal.verify_session(session, SUBJECT)
        for patch in (dict(accountSubject="other"), dict(accessToken=""), dict(authError="SignInRequired")):
            with self.assertRaises(ValueError):
                portal.verify_session({**session, **patch}, SUBJECT)

    def test_browser_errors_are_bounded(self):
        page = Mock()
        page.locator.return_value.wait_for.side_effect = RuntimeError("private browser details")
        output = io.StringIO()
        with contextlib.redirect_stdout(output), self.assertRaises(SystemExit) as failure:
            with portal.stage("upstream-form"):
                portal.form(page, "#password", portal.PASSWORD)
        self.assertEqual(str(failure.exception), "portal-keycloak-browser failed at upstream-form")
        self.assertNotIn("private", output.getvalue())
        self.assertTrue(failure.exception.__suppress_context__)

    def test_silent_login_must_be_refused_at_portal_callback(self):
        response = Mock(status=302, headers={"location": portal.CALLBACK + "?error=login_required"})
        portal.verify_logout_response(response)
        for url in (portal.CALLBACK + "?code=x", portal.CALLBACK + "?error=login_required&code=x",
                    portal.CALLBACK + "?error=invalid_request", "https://other.invalid/?error=login_required"):
            response.headers["location"] = url
            with self.assertRaises(ValueError):
                portal.verify_logout_response(response)


class CallbackDiagnostics(unittest.TestCase):
    def test_timeout_before_and_after_callback(self):
        page = Mock()
        page.wait_for_url.side_effect = ValueError("private")
        for observed, expected in ((["broker"], "portal-callback"),
                                   (["broker", "portal"], "dashboard-redirect")):
            with self.assertRaises(SystemExit) as failure:
                portal.verify_callback(page, observed)
            self.assertEqual(str(failure.exception), "portal-keycloak-browser failed at " + expected)

"""Offline TEST authorization-code flow and origin isolation."""
import io
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

from scripts.startup_nightly import login


class LoginTests(TestCase):
    account = {"username": "startup-nightly-operator"}

    @patch.object(login, "build_opener")
    def test_two_steps_and_bound_callback(self, build):
        seen = []

        def reply(request, timeout):
            seen.append(request)
            if len(seen) <= 2:
                realm = "startup-nightly" if len(seen) == 1 else "controlplane"
                action = "authenticate" if len(seen) == 1 else "post-broker-login"
                path = f"/realms/{realm}/login-actions/{action}?session_code=one&amp;tab_id=two"
                return io.BytesIO(f'<form action="{path}" method="post"></form>'.encode())
            if len(seen) == 3:
                state, = parse_qs(urlsplit(seen[0].full_url).query)["state"]
                url = login.CALLBACK + "?code=example&state=" + state
                raise HTTPError(request.full_url, 302, "redirect", {"Location": url}, None)
            return io.BytesIO(b'{"access_token":"issued"}')

        build.return_value.open.side_effect = reply
        result = login.login(login.ISSUER, self.account, "example", "12" * 20)
        self.assertEqual(result, "issued")
        self.assertEqual(len(seen), 4)
        self.assertIn("code_challenge_method=S256", seen[0].full_url)
        self.assertIn("tab_id=two", seen[1].full_url)
        self.assertEqual(set(parse_qs(seen[2].data)), {b"otp"})
        self.assertIn(b"code_verifier", parse_qs(seen[3].data))

    @patch.object(login, "build_opener")
    def test_foreign_form_refused_before_submission(self, build):
        build.return_value.open.return_value = io.BytesIO(
            b'<form method="post" action="https://example.invalid/realms/startup-nightly/login-actions/authenticate">')
        with self.assertRaises(ValueError):
            login.login(login.ISSUER, self.account, "example", "12" * 20)
        self.assertEqual(build.return_value.open.call_count, 1)

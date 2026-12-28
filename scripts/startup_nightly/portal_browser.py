"""Scheduled TEST Portal sign-in. Only fixed stage names may enter CI logs."""
import base64
import json
import os
import re
import time
from contextlib import contextmanager
from urllib.parse import parse_qs, urlencode, urlsplit

from startup.contract import TEST_ISSUER, TEST_UPSTREAM, identifier

PORTAL = "https://portal.test.hyperme.sh"
CALLBACK = PORTAL + "/api/auth/callback/keycloak"
BROKER = TEST_ISSUER + "/broker/startup-nightly"
PASSWORD = TEST_UPSTREAM + "/login-actions/authenticate"
OTP = TEST_ISSUER + "/login-actions/post-broker-login"
OIDC = TEST_ISSUER + "/protocol/openid-connect/"
CLIENT = "controlplane-frontend"


def require(ok):
    if not ok:
        raise ValueError("Portal contract mismatch")


@contextmanager
def stage(name):
    print(f"portal-keycloak-browser: {name}", flush=True)
    try:
        yield
    except Exception:
        # Browser exceptions can contain codes, form values and complete URLs.
        raise SystemExit(f"portal-keycloak-browser failed at {name}") from None


def fixture(raw):
    doc = json.loads(raw)
    require(doc["version"] == 1 and doc["site_origin"] == PORTAL
            and doc["auth_origin"] == "https://api.test.hyperme.sh")
    require(doc["login"]["driver"] == "startup-nightly-oidc-v1")
    account = doc["login"]["credentials"]
    require(account["username"] == "startup-nightly-operator")
    require(re.fullmatch(r"[A-Za-z0-9_-]{32,128}", account["password"]))
    require(re.fullmatch(r"[0-9a-f]{40}", account["otp_seed"]))
    subject = doc["expected"]["broker_subject"]
    identifier(subject)
    return account, subject


def operator(env):
    from scripts.startup_nightly.stage_fixtures import VAULT, read_secret

    declared = json.loads(env["STARTUP_TEST_FIXTURES"])
    require(env["STARTUP_KEY_VAULT"] == VAULT and declared["environment"] == "test" and declared["version"] == 1)
    owner = declared["identities"][0]
    require(owner["key"] == "owner" and owner["username"] == "startup-nightly-operator")
    require(owner["password_secret"] == "test-fixture-startup-owner-password")
    require(owner["otp_secret"] == "test-fixture-startup-owner-otp")
    return fixture(json.dumps({
        "version": 1, "site_origin": PORTAL, "auth_origin": declared["origins"]["auth"],
        "expected": {"broker_subject": owner["broker_subject"]},
        "login": {"driver": "startup-nightly-oidc-v1", "credentials": {
            "username": owner["username"], "password": read_secret(owner["password_secret"]),
            "otp_seed": read_secret(owner["otp_secret"]),
        }},
    }))


def endpoint(url):
    return urlsplit(url)._replace(query="", fragment="").geturl()


def returned(url, target):
    params = parse_qs(urlsplit(url).query, keep_blank_values=True)
    return endpoint(url) == target and bool(params.get("code", [""])[0]) and "error" not in params


def form(page, selector, target):
    field = page.locator(selector)
    field.wait_for()
    method, action = field.evaluate("el => [el.form.method, el.form.action]")
    require(method == "post" and endpoint(action) == target)
    return field


def broker_handoff(url):
    """Preserve Portal's authorization request and select the hidden TEST provider."""
    parts = urlsplit(url)
    require(endpoint(url) == OIDC + "auth" and not parts.fragment)
    query = parse_qs(parts.query, keep_blank_values=True)
    require(query.get("client_id") == [CLIENT] and query.get("redirect_uri") == [CALLBACK])
    require(query.get("code_challenge_method") == ["S256"])
    require(len(query.get("code_challenge", [])) == 1 and query["code_challenge"][0])
    require("kc_idp_hint" not in query)
    return OIDC + "auth?" + parts.query + "&kc_idp_hint=startup-nightly"


def login(page, account):
    import pyotp

    observed = []

    def record(request):
        if not request.is_navigation_request():
            return
        for name, target in (("broker", BROKER + "/endpoint"), ("portal", CALLBACK)):
            if returned(request.url, target):
                observed.append(name)

    page.on("request", record)
    with stage("portal-handoff"):
        page.goto(PORTAL + "/login?callbackUrl=%2Fdashboard", wait_until="domcontentloaded")
        handoff = broker_handoff(page.url)
    with stage("upstream-redirect"):
        page.goto(handoff, wait_until="domcontentloaded")
        page.wait_for_url(lambda url: endpoint(url) in (TEST_UPSTREAM + "/protocol/openid-connect/auth", PASSWORD))
    with stage("upstream-form"):
        username = form(page, "#username", PASSWORD)
        password = form(page, "#password", PASSWORD)
        username.fill(account["username"])
        password.fill(account["password"])
    with stage("upstream-submit"):
        with page.expect_request(lambda req: req.method == "POST" and endpoint(req.url) == PASSWORD):
            page.locator("#kc-login").click()
    with stage("broker-return"):
        page.wait_for_url(lambda url: endpoint(url) in (BROKER + "/endpoint", OTP))
        require(observed == ["broker"])
    with stage("broker-otp"):
        otp = form(page, "#otp", OTP)
        remaining = 30 - time.time() % 30
        if remaining < 3:
            time.sleep(remaining + 0.25)
        seed = base64.b32encode(bytes.fromhex(account["otp_seed"])).decode("ascii")
        otp.fill(pyotp.TOTP(seed).now())
        page.locator("#kc-login").click()
    verify_callback(page, observed)


def verify_callback(page, observed):
    with stage("portal-callback"):
        try:
            page.wait_for_url(lambda url: endpoint(url) == PORTAL + "/dashboard")
        except Exception:
            if "portal" in observed:
                raise SystemExit("portal-keycloak-browser failed at dashboard-redirect") from None
            raise
    with stage("portal-callback-order"):
        require(observed == ["broker", "portal"])


def session(request):
    response = request.get(PORTAL + "/api/auth/session", max_redirects=0)
    require(response.status == 200)
    return response.json()


def logout(page, request):
    with stage("portal-logout"):
        with page.expect_request(lambda req: endpoint(req.url) == OIDC + "logout") as logout_request:
            page.goto(PORTAL + "/signout", wait_until="domcontentloaded")
        query = parse_qs(urlsplit(logout_request.value.url).query)
        require(query.get("id_token_hint") and query.get("post_logout_redirect_uri") == [PORTAL + "/signed-out"])
        page.wait_for_url(PORTAL + "/signed-out")
        require(session(request) in (None, {}))
    with stage("issuer-logout"):
        query = urlencode(dict(client_id=CLIENT, redirect_uri=CALLBACK, response_type="code",
                               scope="openid", prompt="none", code_challenge="a" * 43,
                               code_challenge_method="S256"))
        verify_logout_response(request.get(OIDC + "auth?" + query, max_redirects=0))


def verify_logout_response(response):
    location = response.headers["location"]
    params = parse_qs(urlsplit(location).query, keep_blank_values=True)
    require(response.status == 302 and endpoint(location) == CALLBACK
            and params.get("error") == ["login_required"] and "code" not in params)


def verify_session(data, expected):
    require(data["accountSubject"] == expected and not data.get("authError")
            and isinstance(data["accessToken"], str) and data["accessToken"])


def run():
    from scripts.ci_scheduler.authorize import authorize

    with stage("fixture"):
        authorize()
        require(os.environ["CI_SCHEDULER_LANE"] == "spanopticon-startup-nightly")
        require(os.environ["GITHUB_JOB"] == "portal-keycloak-browser")
        account, expected = operator(os.environ)
    with stage("browser"):
        from playwright.sync_api import sync_playwright

        driver = sync_playwright().start()
    try:
        with stage("browser"):
            browser = driver.chromium.launch(headless=True)
            context = browser.new_context(service_workers="block")
            context.set_default_timeout(20000)
            page = context.new_page()
        try:
            login(page, account)
            with stage("portal-session"):
                verify_session(session(context.request), expected)
            logout(page, context.request)
        finally:
            browser.close()
    finally:
        driver.stop()


if __name__ == "__main__":
    try:
        run()
    except Exception:
        raise SystemExit("portal-keycloak-browser failed during cleanup") from None
    print("portal-keycloak-browser passed")

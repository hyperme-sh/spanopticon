"""Authorization-code login for the two disposable TEST broker accounts."""
import base64
import hashlib
import hmac
from html.parser import HTMLParser
from http.cookiejar import CookieJar
import json
import secrets
import time
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener

from startup.command import NoRedirect

ISSUER = "https://auth.test.hyperme.sh"
CALLBACK = "https://portal.test.hyperme.sh/api/auth/callback/keycloak"
CLIENT = "controlplane-frontend"


class LoginForm(HTMLParser):
    def __init__(self):
        super().__init__()
        self.actions = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "form" and values.get("method", "").lower() == "post":
            self.actions.append(values["action"])


def checked_url(url):
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or parsed.netloc != "auth.test.hyperme.sh"
            or not parsed.path.startswith(("/realms/controlplane/", "/realms/startup-nightly/"))):
        raise ValueError("Unexpected TEST login destination")
    return url


def otp(seed):
    # Match the TEST realm's six digit, 30 second TOTP credential.
    counter = int(time.time() // 30).to_bytes(8, "big")
    digest = hmac.digest(bytes.fromhex(seed), counter, "sha1")
    offset = digest[-1] & 15
    value = int.from_bytes(digest[offset:offset + 4], "big") & 0x7fffffff
    return f"{value % 1000000:06d}"


def login(issuer, account, password, seed):
    if issuer != ISSUER or account["username"] not in {"startup-nightly-operator", "startup-nightly-same-email"}:
        raise ValueError("Isolated TEST broker required")
    opener = build_opener(ProxyHandler({}), NoRedirect(), HTTPCookieProcessor(CookieJar()))
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    state = secrets.token_urlsafe(32)
    base = issuer + "/realms/controlplane/protocol/openid-connect/"
    url = base + "auth?" + urlencode(dict(client_id=CLIENT, redirect_uri=CALLBACK, response_type="code",
        scope="openid profile email", state=state, code_challenge=challenge, code_challenge_method="S256",
        kc_idp_hint="startup-nightly"))
    body = None
    step = 0
    for _ in range(14):
        try:
            with opener.open(Request(checked_url(url), data=body), timeout=15) as response:
                form = LoginForm()
                form.feed(response.read(262144).decode())
        except HTTPError as redirect:
            if redirect.code not in (302, 303):
                raise
            url = urljoin(url, redirect.headers["Location"])
            body = None
            if url.startswith(CALLBACK + "?"):
                params = parse_qs(urlsplit(url).query)
                if step != 2 or params.get("state") != [state] or len(params.get("code", [])) != 1:
                    raise ValueError("Invalid TEST authorization response")
                exchange = urlencode(dict(grant_type="authorization_code", code=params["code"][0],
                    redirect_uri=CALLBACK, client_id=CLIENT, code_verifier=verifier)).encode()
                with opener.open(Request(base + "token", data=exchange), timeout=15) as token:
                    return json.loads(token.read(65536))["access_token"]
            continue
        action, = form.actions
        url = checked_url(urljoin(url, action))
        path = urlsplit(url).path
        if step == 0 and path == "/realms/startup-nightly/login-actions/authenticate":
            body = urlencode(dict(username=account["username"], password=password)).encode()
        elif step == 1 and path == "/realms/controlplane/login-actions/post-broker-login":
            body = urlencode(dict(otp=otp(seed))).encode()
        else:
            raise ValueError("Unexpected TEST login step")
        step += 1
    raise ValueError("Incomplete TEST broker login")

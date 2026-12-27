import { test } from "node:test";
import assert from "node:assert/strict";
import { testChallenge, testIssuer } from "./siwe-test-wallet.mjs";

const issuer = "https://auth.test.hyperme.sh/realms/controlplane";
const address = "0x0000000000000000000000000000000000000001";
const now = Date.parse("2030-01-01T00:00:00Z");
const challenge = `auth.test.hyperme.sh wants you to sign in with your Ethereum account:
${address}

Sign in to s3r.ch.

URI: ${issuer}
Version: 1
Chain ID: 1
Nonce: abcdef123456
Issued At: 2030-01-01T00:00:00Z
Expiration Time: 2030-01-01T00:02:00Z`;

test("the disposable wallet only serves the TEST issuer login pages", () => {
  assert.ok(testIssuer(issuer + "/protocol/openid-connect/auth?client_id=s3rch-web"));
  assert.ok(testIssuer(issuer + "/login-actions/authenticate?execution=1"));
  for (const url of [issuer + "/account", "https://test.s3r.ch/forum",
    "https://auth.hyperme.sh/realms/controlplane/login-actions/authenticate"]) {
    assert.equal(testIssuer(url), false);
  }
});

test("the disposable wallet signs only the expected, live SIWE challenge", () => {
  assert.ok(testChallenge(challenge, address, now));
  for (const invalid of [challenge + "\nextra", challenge.replace("auth.test.", "auth."),
    challenge.replace("Chain ID: 1", "Chain ID: 2"), challenge.replace(issuer, issuer + "/other"),
    challenge.replace(address, "other"), challenge.replace("abcdef123456", "short"),
    challenge.replace("00:02:", "00:03:"), challenge.replace("Issued At:", "Changed:")]) {
    assert.equal(testChallenge(invalid, address, now), false);
  }
  assert.equal(testChallenge(challenge, address, now + 120000), false);
  assert.equal(testChallenge(challenge, address, now - 6000), false);
});

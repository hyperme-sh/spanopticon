import assert from "node:assert/strict";
import test from "node:test";
import { authorized, targets, validateActors } from "./production-sea.mjs";

test("exact production PKCE targets and independent actors", () => {
  assert.equal(new Set(targets).size, 4);
  for (const target of targets) {
    const url = new URL("https://auth.hyperme.sh/realms/controlplane/protocol/openid-connect/auth");
    url.search = new URLSearchParams({client_id: "s3rch-web", response_type: "code", redirect_uri: target,
      code_challenge_method: "S256", code_challenge: "challenge", state: "state", nonce: "nonce"});
    assert.ok(authorized(url, target));
    assert.ok(!authorized(url, target + "/"));
    url.searchParams.append("redirect_uri", target);
    assert.ok(!authorized(url, target));
  }
  const actors = targets.map((_, i) => ({username: "sea-canary-" + String(i).repeat(32) + "@example.invalid",
    password: "x".repeat(32)}));
  validateActors(actors);
  assert.throws(() => validateActors(actors.fill(actors[0])));
});

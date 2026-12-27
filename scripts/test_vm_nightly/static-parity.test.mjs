import { test } from "node:test";
import assert from "node:assert/strict";
import { authorization, progress, staticParity } from "./static-parity.mjs";

test("the disposable actor driver requires the exact TEST browser authorization", () => {
  const url = new URL("https://auth.test.hyperme.sh/realms/controlplane/protocol/openid-connect/auth");
  url.search = new URLSearchParams({ client_id: "s3rch-web", redirect_uri: "https://test.s3r.ch/forum",
    response_type: "code", code_challenge_method: "S256", code_challenge: "x", nonce: "y", state: "z" });
  assert.ok(authorization(url));
  url.searchParams.set("redirect_uri", "https://s3r.ch/forum");
  assert.equal(authorization(url), false);
});

test("identical actors are refused before browser startup", async () => {
  const actor = { username: "fixture" };
  await assert.rejects(staticParity(null, [actor, actor]), /TEST contract refused/);
});

test("progress only reports fixed TEST operations and status", t => {
  const log = t.mock.method(console, "error", () => {});
  const api = "https://api.test.hyperme.sh/api/v1/events/social/post";
  for (const url of [api + "?private", api + "/private", "https://other.invalid/", api]) {
    progress({ url: () => url, request: () => ({ method: () => "POST" }), status: () => 403 });
  }
  assert.deepEqual(log.mock.calls.map(call => call.arguments), [["TEST", "events/social/post", 403]]);
});

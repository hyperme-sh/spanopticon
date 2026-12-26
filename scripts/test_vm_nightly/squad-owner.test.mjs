import assert from "node:assert/strict";
import { EventEmitter } from "node:events";
import test from "node:test";
import { validAuthorization, enrollmentProgress } from "./squad-owner.mjs";

test("only the TEST issuer and exact Squad callback can receive a fresh login", () => {
  const url = new URL("https://auth.test.hyperme.sh/realms/controlplane/protocol/openid-connect/auth");
  url.search = new URLSearchParams({
    client_id: "s3rch-web", redirect_uri: "https://test.s3r.ch/feed/squad",
    response_type: "code", code_challenge_method: "S256", code_challenge: "test",
    state: "test", nonce: "test",
  });
  assert.ok(validAuthorization(url));
  for (const key of url.searchParams.keys()) {
    const altered = new URL(url);
    altered.searchParams.delete(key);
    assert.equal(validAuthorization(altered), false);
  }
  url.hostname = "other.invalid";
  assert.equal(validAuthorization(url), false);
});

test("report only fixed operation names and statuses", () => {
  const page = new EventEmitter();
  const progress = enrollmentProgress(page);
  const request = { method: () => "POST", url: () => "https://api.test.hyperme.sh/auth/sea/challenge" };
  page.emit("request", request);
  page.emit("response", { request: () => request, status: () => 503 });
  page.emit("request", { ...request, url: () => request.url() + "?private" });
  assert.equal(progress(), "token=unseen challenge=503 complete=unseen");
});

import assert from "node:assert/strict";
import { EventEmitter } from "node:events";
import test from "node:test";
import { refusalEvidence, verifyAccountLink, delegationId, assertDelegationChange, refusalStage, validAuthorization, enrollmentProgress, assertOwnerReadback } from "./squad-owner.mjs";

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

test("the fresh owner and both created records must survive a separate roster read", () => {
  const rotation = { seq: 1, principal: "owner", nextSig: "signature" };
  const object = { kind: "object", soul: "forum", record: { owner: "owner", object: "forum" } };
  const creation = { forum: "forum", rows: [{ kind: "owner-rotate", record: rotation }, object] };
  const history = { accounts: [{ principal: "owner", rotations: [rotation] }] };
  const snapshot = { completeThrough: 12, history, rows: [object] };
  const verify = changes => assertOwnerReadback("owner", creation, { evaluatedAt: 12 },
    { fence: "a".repeat(64), snapshot: { ...snapshot, ...changes } });
  verify({});
  assert.throws(() => verify({ completeThrough: 11 }));
  assert.throws(() => verify({ history: { accounts: [] } }));
  assert.throws(() => verify({ rows: [object, object] }));
  assert.throws(() => verify({ rows: [{ ...object, record: { ...object.record, owner: "other" } }] }));
  assert.throws(() => verify({ history: { accounts: [{ principal: "owner", rotations: [{}] }] } }));
});

test("Squad refusals expose only predefined stages", () => {
  assert.equal(refusalStage("Invalid or conflicting token tenant"), "edge-binding");
  assert.equal(refusalStage("Statement source rejected"), "acl-admission");
  assert.equal(refusalStage("Squad browser authority refused"), "plane-browser");
  assert.equal(refusalStage("Active unbanned Squad membership required"), "plane-test-membership");
  assert.equal(refusalStage("Active subject-bound organization membership required"), "plane-membership");
  assert.equal(refusalStage("Self-use membership is blocked by an active ban"), "plane-ban");
  assert.equal(refusalStage("Squad owner differs"), "plane-owner");
  assert.equal(refusalStage("Account-link challenge binding differs"), "plane-challenge");
  assert.equal(refusalStage("Account-link signature differs"), "plane-signature");
  assert.equal(refusalStage("private data"), "unclassified");
  assert.equal(refusalStage(null), "unclassified");
});

test("approval requires the fresh journal and revocation reads back that grant", () => {
  const audience = "https://test.s3r.ch";
  const fence = "a".repeat(64);
  const record = { principal: "owner", sig: "fixture" };
  const grant = { kind: "delegation", record: { ...record, agent: "agent", audience, v: 1,
    scopes: ["forum:read"], nonce: "n", issuedAt: 1, expiresAt: 10 } };
  const revoke = { kind: "revocation", record: { ...record, delegationId: delegationId(grant.record) } };
  const change = (rows, row, prior, expected = fence) => assertDelegationChange("owner", "agent", prior,
    { fence, snapshot: { audience, completeThrough: 1, rows } },
    { evaluatedAt: 1, fence: expected, rows: [row] });
  assert.equal(change([], grant), grant);
  assert.equal(change([grant], revoke, grant), revoke);
  const unrelated = { ...revoke, record: { ...record, delegationId: "b".repeat(64) } };
  assert.throws(() => change([grant], unrelated, grant));
  assert.throws(() => change([], revoke, grant));
  assert.throws(() => change([grant], grant));
  assert.throws(() => change([], grant, undefined, "c".repeat(64)));
  assert.throws(() => change([], { ...grant, record: { ...grant.record, agent: "other" } }));
});

test("account link binds the same owner and challenge without disclosing them", () => {
  const issued = { version: 1, challenge: "private" };
  const sent = { ...issued, sea_pubkey: "owner", signature: "signed" };
  const saved = { version: 1, link_id: "12345678-1234-4123-8123-123456789abc" };
  verifyAccountLink("owner", issued, sent, saved);
  for (const change of [{ challenge: "other" }, { sea_pubkey: "other" }, { signature: "" }, { version: 2 }]) {
    assert.throws(() => verifyAccountLink("owner", issued, { ...sent, ...change }, saved),
      { message: "Squad account link mismatch" });
  }
  assert.throws(() => verifyAccountLink("owner", issued, sent, { ...saved, link_id: "" }));
});

test("403 evidence separates Plane envelopes and unreadable bodies without disclosing values", async () => {
  const inspect = (value, headers = {}) => refusalEvidence({
    headers: () => headers,
    body: async () => Buffer.from(value),
  });
  const stamp = { "x-hypermesh-revision": "private" };
  assert.equal(await inspect('{"detail":"Active unbanned Squad membership required"}', stamp),
    "revision-present detail plane-test-membership");
  assert.equal(await inspect('{"error":"token tenant required"}', stamp),
    "revision-present error plane-token-tenant");
  assert.equal(await inspect('{"detail":"X-Tenant-ID must match token tenant"}'),
    "revision-absent detail tenant-mismatch");
  assert.equal(await inspect('{"error":"private"}'), "revision-absent error unclassified");
  assert.equal(await inspect('{"other":"private"}'), "revision-absent other-json");
  assert.equal(await inspect("private", { "content-type": "text/html" }), "revision-absent html");
  assert.equal(await inspect("private"), "revision-absent non-json");
  assert.equal(await inspect(""), "revision-absent empty");
  assert.equal(await inspect(undefined), "revision-absent body-unavailable");
});

import test from "node:test";
import assert from "node:assert/strict";
import { admit, trackModelOffer, checkQuote, gatewayResponse, waitForLease } from "./hosted-lease.mjs";
import { execute, journeyConfig } from "./hosted.mjs";

test("read the ended renter payment before fetching independent records", async () => {
  const lease = { id: "lease", model: "sample", hostId: "lab", tenantId: "tenant",
    renterId: "buyer", billingId: "bill" };
  const payment = { id: "lease", catalog_id: "sample", device_id: "lab", tenant_id: "tenant",
    renter_user_id: "buyer", billing_record_id: "bill", status: "ended", self_use: false,
    kind: "p2_loaded_model", reserved_hours: 1, payment_currency: "usd", payment_status: "paid" };
  let reads = 0;
  const run = patch => leaseRun({
    plane(method, path) {
      assert.equal(method, "GET");
      assert.equal(path, "/api/v1/hypermesh/leases/lease/payment");
      return { ...payment, ...patch };
    },
    records: (item, reply) => { reads++; return [item, reply]; },
  }).records(lease, "reply");
  assert.deepEqual(await run({}), [lease, "reply"]);
  for (const key of Object.keys(payment)) {
    await assert.rejects(run({ [key]: null }), /contract mismatch/);
  }
  assert.equal(reads, 1);
});

test("require the certified model on the selected placement-eligible lab host", () => {
  const target = { hostId: "lab", model: "llama" };
  const lab = { device_id: "lab", certified: true, online: true, certified_catalog_ids: ["llama"] };
  const catalog = [{ id: "llama", certified: true }];
  for (const sell_state of ["selling", "n/a"]) {
    const host = { ...lab, sell_state };
    assert.equal(admit(catalog, [host], target).model, "llama");
    for (const change of [{ device_id: "other" }, { online: false }, { certified: false },
      { certified_catalog_ids: ["other"] }]) {
      assert.throws(() => admit(catalog, [{ ...host, ...change }], target));
    }
  }
  for (const sell_state of ["paused", "draining", "off", "unknown", undefined]) {
    assert.throws(() => admit(catalog, [{ ...lab, sell_state }], target));
  }
});

test("refuse a live, misbound or incorrectly priced card quote", () => {
  const offer = { status: "offered", billing_record_id: "billing", gross_cents: 18 };
  const quote = { billing_record_id: "billing", currency: "usd", amount_cents: 18,
    total_cents: 103, platform_fee_cents: 83, tax_cents: 2, payment_intent_id: "pi_example",
    client_secret: "pi_example_secret_fixture", publishable_key: "pk_test_fixture" };
  assert.equal(checkQuote(quote, offer), 103);
  for (const change of [{ publishable_key: "pk_live_fixture" }, { billing_record_id: "other" },
    { payment_intent_id: "pi_other" }, { total_cents: 20 }, { platform_fee_cents: undefined },
    { platform_fee_cents: -1, total_cents: 19 }, { platform_fee_cents: 0.5 },
    { platform_fee_cents: "83" }, { total_cents: 104 }, { amount_cents: 19 }]) {
    assert.throws(() => checkQuote({ ...quote, ...change }, offer));
  }
});

test("reject substituted placement and exhausted polling", async () => {
  const lease = { id: "l", hostId: "lab", model: "a" };
  const row = { id: "l", device_id: "lab", catalog_id: "a", status: "starting" };
  assert.equal(await waitForLease(() => row, lease, "active", 1), false);
  await assert.rejects(waitForLease(() => ({ ...row, device_id: "other" }), lease, "active", 1));
});

test("only a model assistant completion with consistent usage reaches accounting", async () => {
  const reply = { object: "chat.completion", id: "request", model: "a",
    choices: [{ message: { role: "assistant", content: "four" } }],
    usage: { prompt_tokens: 1, completion_tokens: 2, total_tokens: 3 } };
  const infer = patch => gatewayResponse(async method => method === "GET"
    ? { data: [{ id: "a" }] } : { ...reply, ...patch }, { model: "a" });
  assert.deepEqual(await infer({}), { requestId: "request", model: "a", text: "four", units: 3 });
  for (const patch of [{ object: "error" }, { model: "b" }, { id: " " },
    { choices: [{ message: { role: "user", content: "echo" } }] },
    { choices: [{ message: { role: "assistant", content: " " } }] },
    { usage: { ...reply.usage, total_tokens: 4 } }]) await assert.rejects(infer(patch));
});

test("unavailable runner owners fail separately without leaking errors", async () => {
  for (const suite of ["lease", "squad"]) {
    const events = [];
    assert.equal(await execute(suite, () => { throw Error("private"); }, e => events.push(e)), false);
    assert.deepEqual(events, [{ suite, step: suite === "lease" ? "prepare" : "desktop",
      status: "failed" }, { suite, status: "failed" }]);
  }
});

import { taskReceipt } from "./hosted-squad.mjs";

test("static Squad receipts must belong to this agent, forum and Visor assignment", () => {
  const result = { version: 1, desired: "running", task_id: "task", tenant_id: "tenant",
    assignment_id: "assignment", bot_id: "bot", session_id: "session",
    forum: { id: "forum", principal: "agent", kind: "local", source_task_id: "source" } };
  const read = (overrides, action, sent) => taskReceipt({ forum: "forum" },
    { agent: "agent", botId: "bot", delegationId: "grant" },
    { tenant: "tenant", id: "assignment", session: "session" },
    { version: 1, assignment_id: "assignment", session_id: "session",
      ...(action ? { action } : { kind: "local", principal: "agent" }),
      delegation_id: "grant", forum_id: "forum", source_task_id: "source", ...sent },
    { ...result, ...overrides }, action);
  assert.equal(read({}).taskId, "task");
  assert.equal(read({ desired: "paused" }, "pause").taskId, "task");
  assert.equal(read({}, "resume").taskId, "task");
  assert.throws(() => read({}, "pause"));
  assert.throws(() => read({}, "resume", { action: "pause" }));
  for (const patch of [{ assignment_id: "other" }, { session_id: "other" }, { delegation_id: "other" },
    { source_task_id: "other" }, { principal: "other" }, { kind: "remote-agent" }]) {
    assert.throws(() => read({}, undefined, patch));
  }
  for (const change of [{ session_id: "other" }, { bot_id: "other" }, { tenant_id: "other" },
    { assignment_id: "other" }, { forum: { ...result.forum, id: "other" } },
    { forum: { ...result.forum, source_task_id: "other" } }]) assert.throws(() => read(change));
});

import { leaseRun } from "./hosted-lease.mjs";

test("admission handoff uses the selected lab and independently observed revision", async () => {
  const target = { model: "m", hostId: "lab", revisionId: "selected" };
  const owner = {
    plane: async (_, path) => path.endsWith("/catalog") ? [{ id: "m", certified: true }] :
      [{ device_id: "lab", online: true, certified: true, sell_state: "selling",
        certified_catalog_ids: ["m"] }],
    enrolledLabHost: async () => true,
    catalogRevision: async () => "selected",
  };
  const run = leaseRun(owner);
  assert.equal((await run.findModel("renter", target)).revisionId, "selected");
  owner.catalogRevision = async () => "different";
  await assert.rejects(run.findModel("renter", target));
  owner.enrolledLabHost = async () => false;
  await assert.rejects(run.findModel("renter", target));
});

import { portalAuthorization } from "./hosted-lease.mjs";

test("fresh Portal credentials stay on the TEST realm and Portal callback", () => {
  const url = new URL("https://auth.test.hyperme.sh/realms/controlplane/protocol/openid-connect/auth");
  url.search = new URLSearchParams({
    client_id: "controlplane-frontend", response_type: "code",
    redirect_uri: "https://portal.test.hyperme.sh/api/auth/callback/keycloak",
    code_challenge_method: "S256", code_challenge: "fixture",
  });
  assert.equal(portalAuthorization(url), true);
  for (const key of url.searchParams.keys()) {
    const changed = new URL(url);
    changed.searchParams.set(key, key === "code_challenge" ? "" : "other");
    assert.equal(portalAuthorization(changed), false);
  }
  url.hostname = "auth.hyperme.sh";
  assert.equal(portalAuthorization(url), false);
});

test("configuration diagnostics name only the missing fields", () => {
  for (const raw of [undefined, "", "  "]) {
    assert.throws(() => journeyConfig("lease", raw), { message: "Missing or empty JOURNEY_CONFIG" });
  }
  assert.throws(() => journeyConfig("squad", "{private-value"), { message: "Invalid JSON in JOURNEY_CONFIG" });
  assert.throws(() => journeyConfig("squad", '{"api":" "}'),
    { message: "Missing or invalid JOURNEY_CONFIG fields: api" });
  const config = { portal: "private-value", plane: "test", payment: "test",
    target: { model: "llama", hostId: "lab" },
    address: { line1: "fixture", state: "OR", city: "", postal_code: " " } };
  assert.throws(() => journeyConfig("lease", JSON.stringify(config)),
    { message: "Missing or invalid JOURNEY_CONFIG fields: address.city, address.postal_code" });
  config.address.city = "Portland";
  config.address.postal_code = "97201";
  assert.deepEqual(journeyConfig("lease", JSON.stringify(config)), config);
  assert.deepEqual(journeyConfig("squad", '{"api":"test"}'), { api: "test" });
});

import { selectModelHost } from "./hosted-lease.mjs";

test("model checkout never substitutes quota or hardware for a USD model", async () => {
  const config = { portal: "https://portal.test.hyperme.sh", plane: "https://api.test.hyperme.sh",
    payment: "https://payment.test.hyperme.sh" };
  const model = { model: "small", hostId: "ab123456-1234-1234-1234-123456789abc" };
  for (const mode of ["card", "quota", "hardware", "mixed"]) {
    let selected = false;
    const option = visible => ({
      or() { return this; }, first() { return this; }, waitFor() {}, isVisible: () => visible,
    });
    const page = {
      goto(url) { this.url = () => url; },
      getByRole: (_, { name }) => option(name === "Review USD lease"
        ? ["card", "mixed"].includes(mode) : mode === "quota"),
      getByText: () => option(["hardware", "mixed"].includes(mode)),
      locator(selector) {
        assert.ok(selector.includes(model.hostId) && selector.includes('data-certified-match="true"'));
        return { check() { selected = true; }, isChecked: () => selected };
      },
    };
    const selection = selectModelHost(page, config, model);
    if (mode === "card") await selection;
    else await assert.rejects(selection, /contract mismatch/);
    assert.equal(selected, mode === "card");
  }
});

test("track the selected offer for cleanup before checking its card terms", async () => {
  const model = { hostId: "lab", model: "sample" };
  const offer = { id: "lease", device_id: "lab", catalog_id: "sample", reserved_hours: 1,
    kind: "p2_loaded_model", self_use: false, billing_record_id: "bill", status: "offered",
    payment_currency: "usd", payment_status: "pending" };
  const seen = [];
  const check = patch => trackModelOffer({ ...offer, ...patch }, model, row => seen.push(row.id));
  await check({});
  assert.deepEqual(seen, ["lease"]);
  for (const patch of [{ kind: "p1_hardware" }, { self_use: true }, { reserved_hours: 2 },
    { billing_record_id: null }, { status: "ended" }, { payment_currency: "usdc" },
    { payment_status: "expired" }]) {
    seen.length = 0;
    await assert.rejects(check(patch));
    assert.deepEqual(seen, ["lease"]);
  }
  seen.length = 0;
  for (const patch of [{ id: "" }, { device_id: "other" }, { catalog_id: "other" }]) {
    await assert.rejects(check(patch));
  }
  assert.deepEqual(seen, []);
});

test("a new provider signup keeps its Portal session and still verifies the renter", async () => {
  const portal = "https://portal.test.hyperme.sh";
  const actor = { accountSubject: "fresh", tenantId: "lab", signupComplete: true };
  let current = portal + "/dashboard/register";
  let checks = 0;
  const owner = {
    config: { portal }, page: { url: () => current },
    createFreshRenter: () => actor,
    verifyRenterSession(value) {
      checks++;
      assert.equal(value, actor);
      return { accountSubject: value.accountSubject, tenantId: value.tenantId };
    },
  };
  const run = leaseRun(owner);
  assert.deepEqual(await run.signInFreshRenter(), { accountSubject: "fresh", tenantId: "lab" });
  current = "https://portal.hyperme.sh/dashboard/register";
  await assert.rejects(run.signInFreshRenter());
  assert.equal(checks, 1);
  current = portal + "/dashboard/register";
  owner.verifyRenterSession = () => { throw Error("subject mismatch"); };
  await assert.rejects(run.signInFreshRenter(), /subject mismatch/);
});

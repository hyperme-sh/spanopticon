import assert from "node:assert/strict";
import test from "node:test";
import { leaseJourney, runJourneys, squadJourney } from "./dogfood.mjs";

async function fixture(overrides = {}) {
  const events = [];
  const run = {
    signInFreshRenter: () => "renter",
    findModel: () => ({ admitted: true, enrolled: true, hostId: "lab", model: "small" }),
    selectModelHost: () => {},
    confirmPaymentIntent: (_, model) => ({ ...model, id: "lease", paymentIntent: "intent", currency: "usd" }),
    active: () => true,
    infer: () => ({ requestId: "request", model: "small", text: "reply", units: 7 }),
    end: () => true,
    records: () => ({
      usage: { leaseId: "lease", requestId: "request", model: "small", units: 7 },
      charge: { leaseId: "lease", paymentIntent: "intent", currency: "usd", amountMinor: 3 },
      expectedMinor: 3,
    }),
    cleanupLease() {}, cleanupRenter() {},
  };
  const mutate = overrides.mutate;
  if (mutate) {
    const records = run.records();
    mutate(records);
    run.records = () => records;
  }
  const passed = await runJourneys({
    lease: step => leaseJourney({ prepare: () => Object.assign(run, overrides) }, step),
    squad: step => step("independent", () => {}),
  }, event => events.push(event));
  assert.equal(events.at(-1).suite, "squad");
  assert.equal(events.at(-1).status, "passed");
  assert.deepEqual(events.filter(e => e.step?.endsWith("-cleanup")).map(e => e.step),
    ["lease-cleanup", "renter-cleanup"]);
  assert.ok(!JSON.stringify(events).includes("confidential"));
  return { passed, failures: events.filter(e => e.step && e.status === "failed").map(e => e.step) };
}

test("reconcile one inference against the same lease and intent", async () => {
  assert.equal((await fixture()).passed, true);
  for (const mutate of [
    r => r.usage.units++, r => r.charge.amountMinor++, r => r.usage.requestId = "other",
    r => r.charge.paymentIntent = "other", r => r.charge.leaseId = "other",
  ]) assert.deepEqual((await fixture({ mutate })).failures, ["accounting"]);
});

test("partial creation and cleanup failures are reported independently", async () => {
  const fail = () => { throw Error("confidential"); };
  assert.deepEqual(await fixture({ selectModelHost: fail, confirmPaymentIntent: fail }),
    { passed: false, failures: ["model-checkout"] });
  assert.deepEqual(await fixture({ confirmPaymentIntent: fail, cleanupLease: fail }),
    { passed: false, failures: ["card-payment", "lease-cleanup"] });
  assert.deepEqual((await fixture({ active: () => false })).failures, ["lease-active"]);
  assert.deepEqual((await fixture({ findModel: () => ({ admitted: false }) })).failures, ["catalog"]);
  assert.deepEqual((await fixture({ infer: fail })).failures, ["gateway-response"]);
});

test("Squad uses the task returned by admission and revokes even after a refused prompt", async () => {
  for (const scenario of ["ok", "denied", "wrong-task", "stale", "failed", "pause-refused"]) {
    const calls = [];
    const activity = "0123456789ab";
    const page = {
      getByRole: () => page,
      click: () => calls.push("read"),
      getByText: text => { assert.equal(text, activity); return page; },
      waitFor() {},
      innerText: () => "Status " + (scenario === "failed" ? "failed" : "queued") +
        " · Requested " + (scenario === "stale" ? "paused" : "running") +
        " · Activity " + (scenario === "wrong-task" ? "aaaaaaaaaaaa" : activity),
    };
    const run = {
      page,
      createAndVerifyRoster: () => ({ owner: "owner", forum: "forum" }),
      linkOwner: () => true,
      enrollVisor: () => ({ agent: "visor", delegationId: "grant", botId: "bot" }),
      delegate: (scope, agent) => ({ ...scope, ...agent, taskId: "task-" + activity,
        sourceTaskId: "source", assignmentId: "assignment" }),
      controlTask(scope, agent, task, action) {
        calls.push(action);
        assert.equal(task.taskId, "task-" + activity);
        if (scenario === "pause-refused") throw Error("refused");
      },
      openOwnerSession() {},
      approveDialog(id) {
        assert.equal(id, activity);
        if (scenario === "denied") throw Error("denied");
      },
      revokeCreatedDelegation: () => calls.push("revoke"),
      close: () => calls.push("close"),
    };
    const passed = await runJourneys({
      squad: step => squadJourney({ prepareDesktop: () => run }, step),
    }, () => {});
    assert.equal(passed, scenario === "ok");
    assert.deepEqual(calls, scenario === "pause-refused" ? ["pause", "revoke", "close"] :
      ["pause", "resume", "read", "revoke", "close"]);
  }
});

test("a matching quote and charge cannot replace independently priced usage", async () => {
  for (const [quote, expected] of [[3, 4], [4, 3]]) {
    const result = await fixture({
      confirmPaymentIntent: (_, model) => ({
        ...model, id: "lease", paymentIntent: "intent", currency: "usd", expectedMinor: quote,
      }),
      mutate(records) { records.expectedMinor = expected; },
    });
    assert.deepEqual(result.failures, ["accounting"]);
  }
});

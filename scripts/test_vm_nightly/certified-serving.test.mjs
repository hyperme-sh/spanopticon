import test from "node:test";
import assert from "node:assert/strict";
import { certifiedServing } from "./certified-serving.mjs";

const selected = Object.freeze({ hostId: "h", model: "m", classId: "c", artifactHash: "a",
  runtimeHash: "b", revisionId: "r", scorecardId: "s" });
const lease = { id: "l", currency: "usd", paymentIntent: "intent" };
const execution = { ...selected, leaseId: "l", requestId: "q", units: 3,
  loaded: true, completed: true, fallback: false, simulated: false };

for (const [phase, change] of [
  ["success", {}], ["card", { current: false }], ["card", { signatureVerified: false }],
  ["admission", { paymentIntent: "other" }], ["execution", { requestId: "old" }],
  ["execution", { fallback: true }], ["execution", { simulated: true }],
  ["execution", { loaded: false }], ["execution", { hostId: "foreign" }],
  ["execution", { runtimeHash: "old" }], ["execution", { artifactHash: "old" }],
  ["usage", { revisionId: "stale" }],
]) {
  test("certified serving " + phase + JSON.stringify(change), async () => {
    const patch = name => name === phase ? change : {};
    const adapter = { prepare: () => ({
      findModel: () => selected,
      selectModelHost: entry => assert.equal(entry, selected),
      currentCertification: () => ({ ...selected, current: true, signatureVerified: true,
        passed: true, ...patch("card") }),
      confirmPaymentIntent: () => lease,
      active: () => true,
      gatewayAdmission: () => ({ ...selected, leaseId: "l", paymentIntent: "intent",
        authorized: true, ...patch("admission") }),
      infer: () => ({ requestId: "q", units: 3 }),
      hostExecution: () => ({ ...execution, ...patch("execution") }),
      records: () => ({ usage: { ...execution, ...patch("usage") } }),
    }) };
    const run = await certifiedServing(adapter, selected, (_, action) => action()).prepare();
    async function execute() {
      const entry = await run.findModel();
      await run.selectModelHost(entry);
      await run.confirmPaymentIntent({}, entry);
      assert.equal(await run.active(lease), true);
      await run.records(lease, await run.infer(lease));
    }
    if (phase === "success") await execute();
    else await assert.rejects(execute, /certified serving/);
  });
}

test("incomplete payment records cannot qualify", async () => {
  for (const paymentIntent of [undefined, null, "", " "]) {
    const adapter = { prepare: () => ({
      confirmPaymentIntent: () => ({ ...lease, paymentIntent }),
    }) };
    const run = await certifiedServing(adapter, selected, (_, action) => action()).prepare();
    await assert.rejects(run.confirmPaymentIntent({}, selected), /certified serving/);
  }
});

import { leaseJourney } from "./dogfood.mjs";

test("the lease driver unwinds stale certification before payment", async () => {
  const cleanup = [];
  const adapter = { prepare: () => ({
    signInFreshRenter: () => "renter",
    findModel: () => selected,
      selectModelHost: entry => assert.equal(entry, selected),
    currentCertification: () => ({ ...selected, current: false }),
    cleanupLease: () => cleanup.push("lease"),
    cleanupRenter: () => cleanup.push("renter"),
  }) };
  const step = (_, action) => action();
  await assert.rejects(leaseJourney(certifiedServing(adapter, selected, step), step),
    /certified serving/);
  assert.deepEqual(cleanup, ["lease", "renter"]);
});

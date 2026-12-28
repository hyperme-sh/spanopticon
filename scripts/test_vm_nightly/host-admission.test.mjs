import test from "node:test";
import assert from "node:assert/strict";
import { withAdmittedHost } from "./host-admission.mjs";

const evidence = {
  ownerId: "owner", fresh: true, hostId: "host", classId: "apple-silicon", marketplace: "test",
  state: "pending", authorized: true, sharedCapacityBound: true, termsAccepted: true,
  enrollmentId: "new", mode: "fresh", authenticated: true, enrolled: true, lab: true,
  model: "model", revisionId: "r", artifactHash: "a", runtimeHash: "b", planId: "p",
  automatic: true, approved: true, active: true, jobId: "job", source: "host-poll",
  scorecardId: "card", passed: true, signatureVerified: true, published: true, leasable: true,
};
for (const [operation, change] of [
  ["success", {}], ["pendingSlot", { state: "active" }], ["enrollPending", { mode: "recover" }],
  ["heartbeat", { enrollmentId: "old" }], ["currentPlan", { automatic: false }],
  ["assignment", { source: "ci" }], ["completedScorecard", { signatureVerified: false }],
  ["completedScorecard", { passed: false }], ["catalog", { revisionId: "other" }],
]) {
  test("admission " + operation + JSON.stringify(change), async () => {
    let cleaned = false, leased = false;
    const run = { cleanupCreatedResources() { cleaned = true; } };
    for (const name of ["signInFreshOwner", "pendingSlot", "enrollPending", "heartbeat",
      "currentPlan", "assignment", "completedScorecard", "catalog"]) {
      run[name] = () => name === operation ? { ...evidence, ...change } : evidence;
    }
    const result = withAdmittedHost(run, (_, action) => action(), selected => {
      assert.equal(selected.scorecardId, "card");
      assert.equal(selected.ownerId, undefined);
      leased = true;
    });
    if (operation === "success") await result;
    else await assert.rejects(result);
    assert.equal(leased, operation === "success");
    assert.ok(cleaned);
  });
}

test("wait for a pending slot without repeating enrollment", async () => {
  let reads = 0, grants = 0;
  const run = {
    signInFreshOwner: () => evidence,
    pendingSlot: () => ++reads === 1 ? null : evidence,
    enrollPending() { grants++; throw Error("refused"); },
    cleanupCreatedResources() {},
  };
  await assert.rejects(withAdmittedHost(run, (_, action) => action(),
    () => assert.fail()), /refused/);
  assert.equal(reads, 2);
  assert.equal(grants, 1);
});

import { execute } from "./hosted.mjs";

test("nightly stops before renter creation when the slot is active", async () => {
  const events = [];
  let cleaned = false;
  const owner = {
    signInFreshOwner: () => evidence,
    pendingSlot: () => ({ ...evidence, state: "active" }),
    cleanupCreatedResources() { cleaned = true; },
  };
  assert.equal(await execute("lease", () => owner, event => events.push(event)), false);
  assert.ok(events.some(event => event.step === "pending-host" && event.status === "failed"));
  assert.ok(cleaned);
});

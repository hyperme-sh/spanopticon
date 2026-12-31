import test from "node:test";
import assert from "node:assert/strict";
import { modelBackedSquad } from "./squad-inference.mjs";

const scope = { owner: "owner", forum: "forum" };
const agent = { delegationId: "grant", botId: "bot", agent: "visor" };
const task = { ...scope, ...agent, taskId: "task", assignmentId: "assignment", sourceTaskId: "source" };

for (const fault of ["none", "echo", "canned", "foreign", "stub", "status", "resume", "revocation"]) {
  test("Squad inference " + fault, async () => {
    let prompt, text, resumed = false, revoked = false;
    const desktop = {
      delegate(owner, visor, input) {
        prompt = input;
        text = input.split(": ")[1].split(", ").reverse().join("");
        return task;
      },
      approveDialog() {},
      conductorExecution: () => ({ ...task, authorized: true, completed: true,
        model: "model", requestId: "request", prompt }),
      modelResult: () => ({ requestId: fault === "foreign" ? "old" : "request",
        model: "model", completed: true, simulated: fault === "stub",
        text: fault === "echo" ? prompt : fault === "canned" ? "ok" : text }),
      resumeOwnerTask() { resumed = true; },
      visibleOwnerResult: () => ({ ...task, state: "completed",
        text: fault === "status" || (resumed && fault === "resume") ? "" : text }),
      revokeCreatedDelegation() { revoked = true; },
      probeRevokedAgent: () => ({ ...agent, reason: "revoked", accepted: fault === "revocation",
        executed: false }),
    };
    const run = await modelBackedSquad({ prepareDesktop: () => desktop },
      (_, action) => action()).prepareDesktop();
    async function execute() {
      try {
        await run.delegate(scope, agent);
        await run.approveDialog("activity");
      } finally {
        await run.revokeCreatedDelegation(scope);
      }
    }
    if (fault === "none") {
      await execute();
      assert.ok(resumed);
    } else await assert.rejects(execute, /inference records/);
    assert.ok(revoked);
  });
}

import { squadJourney } from "./dogfood.mjs";

test("the desktop driver revokes and closes on interrupted delegation", async () => {
  const cleanup = [];
  const desktop = {
    createAndVerifyRoster: () => scope, linkOwner: () => true, enrollVisor: () => agent,
    delegate() { throw Error("interrupted"); },
    revokeCreatedDelegation: () => cleanup.push("revoke"),
    close: () => cleanup.push("close"),
  };
  const step = (_, action) => action();
  await assert.rejects(squadJourney(modelBackedSquad({ prepareDesktop: () => desktop }, step), step),
    /interrupted/);
  assert.deepEqual(cleanup, ["revoke", "close"]);
});

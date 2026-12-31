import { randomBytes } from "node:crypto";
import { squadJourney as runDesktop } from "./dogfood.mjs";

export function squadJourney(adapter, step) {
  return runDesktop(modelBackedSquad(adapter, step), step);
}

function requireResult(value) {
  if (!value) throw Error("Missing Squad inference records");
}

function challenge() {
  const parts = Array.from({ length: 3 }, () => randomBytes(6).toString("hex"));
  return {
    prompt: "Return only these three strings concatenated in reverse order, without spaces: " +
      parts.join(", "),
    answer: parts.reverse().join(""),
  };
}

function valid(value) {
  return typeof value === "string" && value.trim().length > 0;
}

function correlated(row, scope, agent, task) {
  requireResult(row.owner === scope.owner && row.forum === scope.forum &&
    row.delegationId === agent.delegationId && row.botId === agent.botId &&
    row.assignmentId === task.assignmentId && row.taskId === task.taskId &&
    row.sourceTaskId === task.sourceTaskId);
}

async function verifyTask(run, step, scope, agent, task, input) {
  const signal = AbortSignal.timeout(180_000);
  const request = await step("conductor-inference", async () => {
    const trace = await run.conductorExecution(task, signal);
    correlated(trace, scope, agent, task);
    requireResult(trace.agent === agent.agent && valid(trace.requestId) &&
      valid(trace.model) && trace.authorized === true && trace.completed === true &&
      trace.prompt === input.prompt);
    return trace;
  });
  await step("model-result", async () => {
    const reply = await run.modelResult(request.requestId, signal);
    requireResult(reply.requestId === request.requestId && reply.model === request.model &&
      reply.simulated === false && reply.completed === true && reply.text.trim() === input.answer);
  });
  for (const resume of [false, true]) {
    await step(resume ? "owner-resume" : "owner-output", async () => {
      if (resume) await run.resumeOwnerTask(scope, task, signal);
      const panel = await run.visibleOwnerResult(scope, task, signal);
      correlated(panel, scope, agent, task);
      requireResult(panel.state === "completed" && panel.text.trim() === input.answer);
    });
  }
}

// Preserve #318's roster, real approval dialog and finally-based cleanup.
export function modelBackedSquad(adapter, step) {
  return {
    async prepareDesktop() {
      const run = await adapter.prepareDesktop();
      const input = challenge();
      let created;
      return {
        get page() { return run.page; },
        createAndVerifyRoster: () => run.createAndVerifyRoster(),
        linkOwner: scope => run.linkOwner(scope),
        enrollVisor: scope => run.enrollVisor(scope),
        async delegate(scope, agent) {
          const task = await run.delegate(scope, agent, input.prompt);
          created = { scope, agent, task };
          return task;
        },
        controlTask: (...args) => run.controlTask(...args),
        openOwnerSession: (...args) => run.openOwnerSession(...args),
        async approveDialog(activity) {
          await run.approveDialog(activity);
          const { scope, agent, task } = created;
          await verifyTask(run, step, scope, agent, task, input);
        },
        async revokeCreatedDelegation(scope) {
          await run.revokeCreatedDelegation(scope);
          if (!created) return;
          const { agent, task } = created;
          await step("revoked-agent-refusal", async () => {
            const refusal = await run.probeRevokedAgent(scope, agent, task);
            requireResult(refusal.delegationId === agent.delegationId &&
              refusal.reason === "revoked" && refusal.accepted === false &&
              refusal.executed === false);
          });
        },
        close: () => run.close(),
      };
    },
  };
}

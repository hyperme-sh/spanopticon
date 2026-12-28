// The owner adapter holds the grant and sessions. Only fixed stage names reach CI.
import { setTimeout as delay } from "node:timers/promises";

function check(condition) {
  if (!condition) throw Error("Missing host admission evidence");
}

function identifiers(record, fields) {
  check(fields.every(key => typeof record[key] === "string" && record[key].trim()));
}

async function observe(read, deadline) {
  for (;;) {
    deadline.throwIfAborted();
    const value = await read(deadline);
    deadline.throwIfAborted();
    if (value !== null) return value;
    await delay(5000, undefined, { signal: deadline });
  }
}

async function qualify(run, step, signal) {
  const owner = await step("fresh-host-owner", async () => {
    const account = await run.signInFreshOwner(signal);
    identifiers(account, ["ownerId"]);
    check(account.fresh === true);
    return account;
  });
  const slot = await step("pending-host", async () => {
    const pending = await observe(s => run.pendingSlot(owner, s), signal);
    identifiers(pending, ["hostId", "classId", "marketplace"]);
    check(pending.ownerId === owner.ownerId && pending.state === "pending" &&
      pending.authorized === true && pending.sharedCapacityBound === true);
    return Object.freeze({ ...pending });
  });
  const grant = await step("scoped-enrollment", async () => {
    const issued = await run.enrollPending(slot, signal);
    identifiers(issued, ["enrollmentId"]);
    check(issued.hostId === slot.hostId && issued.ownerId === owner.ownerId &&
      issued.termsAccepted === true && issued.mode === "fresh");
    return issued;
  });
  await step("lab-heartbeat", async () => {
    const host = await observe(s => run.heartbeat(slot, grant, s), signal);
    check(host.hostId === slot.hostId && host.classId === slot.classId &&
      host.enrollmentId === grant.enrollmentId && host.fresh === true &&
      host.authenticated === true && host.enrolled === true && host.lab === true);
  });
  const plan = await step("automatic-plan", async () => {
    const current = await observe(s => run.currentPlan(slot, s), signal);
    identifiers(current, ["model", "planId", "revisionId", "artifactHash", "runtimeHash"]);
    check(current.classId === slot.classId && current.marketplace === slot.marketplace &&
      current.active === true && current.automatic === true && current.approved === true);
    return Object.freeze({ ...current });
  });
  const job = await step("host-poll-assignment", async () => {
    const assigned = await observe(s => run.assignment(grant, plan, s), signal);
    identifiers(assigned, ["jobId"]);
    check(assigned.source === "host-poll" && assigned.hostId === slot.hostId &&
      assigned.enrollmentId === grant.enrollmentId && assigned.planId === plan.planId &&
      assigned.revisionId === plan.revisionId);
    return assigned;
  });
  const selection = await step("signed-scorecard", async () => {
    const card = await observe(s => run.completedScorecard(job, s), signal);
    identifiers(card, ["scorecardId"]);
    check(card.jobId === job.jobId && card.passed === true && card.signatureVerified === true &&
      card.published === true && card.hostId === slot.hostId && card.classId === slot.classId &&
      card.revisionId === plan.revisionId && card.artifactHash === plan.artifactHash &&
      card.runtimeHash === plan.runtimeHash && card.model === plan.model);
    return Object.freeze({ hostId: slot.hostId, classId: slot.classId, model: plan.model,
      revisionId: plan.revisionId, artifactHash: plan.artifactHash, runtimeHash: plan.runtimeHash,
      scorecardId: card.scorecardId });
  });
  await step("leasable-model", async () => {
    const entry = await observe(s => run.catalog(selection, s), signal);
    check(entry.leasable === true && entry.marketplace === slot.marketplace &&
      Object.keys(selection).every(key => entry[key] === selection[key]));
  });
  return selection;
}

export async function withAdmittedHost(adapter, step, lease) {
  const run = await step("host-prepare", () => adapter.prepareHost());
  try {
    const selected = await qualify(run, step, AbortSignal.timeout(20 * 60_000));
    await lease(selected, step);
  } finally {
    await step("host-owner-cleanup", () => run.cleanupCreatedResources());
  }
}

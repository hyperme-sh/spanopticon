// Adapters own private browser sessions. Reports contain only fixed step names.
function checkJourney(condition) {
  if (!condition) throw Error("Journey check failed");
}

function matchRecords(lease, reply, records) {
  const { usage, charge } = records;
  checkJourney(usage.leaseId === lease.id && charge.leaseId === lease.id &&
    usage.requestId === reply.requestId && usage.model === lease.model &&
    charge.paymentIntent === lease.paymentIntent && charge.currency === lease.currency &&
    Number.isSafeInteger(usage.units) && usage.units > 0 && usage.units === reply.units &&
    Number.isSafeInteger(charge.amountMinor) && charge.amountMinor > 0 &&
    charge.amountMinor === records.expectedMinor &&
    (lease.expectedMinor === undefined || charge.amountMinor === lease.expectedMinor));
}

export async function leaseJourney(adapter, step) {
  // Allocate a run-scoped cleanup handle before the first remote write.
  const run = await step("prepare", () => adapter.prepare());
  try {
    const renter = await step("portal-sign-in", () => run.signInFreshRenter());
    const model = await step("catalog", async () => {
      const entry = await run.findModel(renter);
      checkJourney(entry.admitted === true && entry.enrolled === true && entry.hostId && entry.model);
      return entry;
    });
    await step("model-checkout", () => run.selectModelHost(model));
    const lease = await step("card-payment", async () => {
      const paid = await run.confirmPaymentIntent(renter, model);
      checkJourney(paid.id && paid.paymentIntent && paid.currency &&
        paid.hostId === model.hostId && paid.model === model.model);
      return paid;
    });
    await step("lease-active", async () => checkJourney(await run.active(lease) === true));
    const reply = await step("gateway-response", async () => {
      const response = await run.infer(lease);
      checkJourney(response.requestId && response.model === model.model &&
        typeof response.text === "string" && response.text.trim());
      return response;
    });
    await step("lease-ended", async () => checkJourney(await run.end(lease) === true));
    await step("accounting", async () => matchRecords(lease, reply, await run.records(lease, reply)));
  } finally {
    // Reconcile partial creation even when confirmation lost its response.
    try {
      await step("lease-cleanup", () => run.cleanupLease());
    } finally {
      await step("renter-cleanup", () => run.cleanupRenter());
    }
  }
}

export async function runJourneys(journeys, report) {
  let passed = true;
  for (const [suite, journey] of Object.entries(journeys)) {
    async function step(name, action) {
      try {
        const result = await action();
        report({ suite, step: name, status: "passed" });
        return result;
      } catch {
        report({ suite, step: name, status: "failed" });
        throw Error("Journey step failed");
      }
    }
    try {
      await journey(step);
      report({ suite, status: "passed" });
    } catch {
      passed = false;
      report({ suite, status: "failed" });
    }
  }
  return passed;
}

// Keep the roster, enrollment and delegation on the original browser page.
export async function squadJourney(adapter, step) {
  const run = await step("desktop", () => adapter.prepareDesktop());
  try {
    const scope = await step("owner-roster", async () => {
      const created = await run.createAndVerifyRoster();
      checkJourney(created.owner && created.forum);
      return created;
    });
    await step("account-link", async () => checkJourney(await run.linkOwner(scope) === true));
    try {
      const agent = await step("agent-enrollment", async () => {
        const enrollment = await run.enrollVisor(scope);
        checkJourney(enrollment.agent && enrollment.delegationId && enrollment.botId);
        return enrollment;
      });
      const task = await step("task-delegation", async () => {
        const admitted = await run.delegate(scope, agent);
        checkJourney(admitted.assignmentId && admitted.taskId && admitted.sourceTaskId &&
          admitted.forum === scope.forum && admitted.delegationId === agent.delegationId &&
          admitted.botId === agent.botId);
        return admitted;
      });
      await step("pause", () => run.controlTask(scope, agent, task, "pause"));
      await step("resume", () => run.controlTask(scope, agent, task, "resume"));
      await step("owner-session", () => run.openOwnerSession(scope, agent, task));
      await step("status", async () => {
        const panel = run.page.getByRole("region", { name: "Delegated task", exact: true });
        const activity = task.taskId.slice(-12);
        checkJourney(/^[a-f0-9]{12}$/.test(activity));
        await panel.getByRole("button", { name: "Check status", exact: true }).click();
        await run.approveDialog(activity);
        const result = panel.getByRole("status");
        await result.getByText(activity, { exact: true }).waitFor();
        const summary = (await result.innerText()).trim();
        checkJourney(["queued", "delivered", "completed"].some(status =>
          summary === "Status " + status + " · Requested running · Activity " + activity));
      });
    } finally {
      await step("agent-revocation", () => run.revokeCreatedDelegation(scope));
    }
  } finally {
    await step("desktop-cleanup", () => run.close());
  }
}

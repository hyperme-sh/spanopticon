// Adapters own private browser sessions. Reports contain only fixed step names.
function requireEvidence(condition) {
  if (!condition) throw Error("Missing journey evidence");
}

function matchRecords(lease, reply, records) {
  const { usage, charge } = records;
  requireEvidence(usage.leaseId === lease.id && charge.leaseId === lease.id &&
    usage.requestId === reply.requestId && usage.model === lease.model &&
    charge.paymentIntent === lease.paymentIntent && charge.currency === lease.currency &&
    Number.isSafeInteger(usage.units) && usage.units > 0 && usage.units === reply.units &&
    Number.isSafeInteger(charge.amountMinor) && charge.amountMinor > 0 &&
    charge.amountMinor === records.expectedMinor);
}

export async function leaseJourney(adapter, step) {
  // Allocate a run-scoped cleanup handle before the first remote write.
  const run = await step("prepare", () => adapter.prepare());
  try {
    const renter = await step("portal-sign-in", () => run.signInFreshRenter());
    const model = await step("catalog", async () => {
      const entry = await run.findModel(renter);
      requireEvidence(entry.admitted === true && entry.enrolled === true && entry.hostId && entry.model);
      return entry;
    });
    const lease = await step("card-payment", async () => {
      const paid = await run.confirmPaymentIntent(renter, model);
      requireEvidence(paid.id && paid.paymentIntent && paid.currency &&
        paid.hostId === model.hostId && paid.model === model.model);
      return paid;
    });
    await step("lease-active", async () => requireEvidence(await run.active(lease) === true));
    const reply = await step("gateway-response", async () => {
      const response = await run.infer(lease);
      requireEvidence(response.requestId && response.model === model.model &&
        typeof response.text === "string" && response.text.trim());
      return response;
    });
    await step("lease-ended", async () => requireEvidence(await run.end(lease) === true));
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

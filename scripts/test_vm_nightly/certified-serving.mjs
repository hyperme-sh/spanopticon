// Decorate the #316 adapter so payment, settlement and cleanup stay in leaseJourney.
const keys = ["hostId", "classId", "model", "revisionId", "artifactHash", "runtimeHash", "scorecardId"];

function requireMatch(ok) {
  if (!ok) throw Error("Missing certified serving records");
}

function matches(selection, row) {
  requireMatch(keys.every(key => row[key] === selection[key]));
}

function identifier(value) {
  return typeof value === "string" && value.trim().length > 0;
}

export function certifiedServing(adapter, selection, step) {
  const expected = Object.freeze(Object.fromEntries(keys.map(key => [key, selection[key]])));
  requireMatch(keys.every(key => identifier(expected[key])));
  return {
    async prepare() {
      const run = await adapter.prepare();
      let leaseId, requestId;
      return {
        signInFreshRenter: () => run.signInFreshRenter(),
        selectModelHost: model => run.selectModelHost(model),
        async findModel(renter) {
          const entry = await run.findModel(renter, expected);
          await step("current-certification", async () => {
            const card = await run.currentCertification(entry);
            matches(expected, card);
            requireMatch(card.current === true && card.signatureVerified === true && card.passed === true);
            requireMatch(entry.model === expected.model && entry.hostId === expected.hostId &&
              entry.revisionId === expected.revisionId);
          });
          return entry;
        },
        async confirmPaymentIntent(renter, entry) {
          const lease = await run.confirmPaymentIntent(renter, entry);
          requireMatch(identifier(lease.id) && identifier(lease.paymentIntent) && lease.currency === "usd");
          leaseId = lease.id;
          return lease;
        },
        async active(lease) {
          if (await run.active(lease) !== true) return false;
          await step("serving-admission", async () => {
            const admission = await run.gatewayAdmission(lease);
            matches(expected, admission);
            requireMatch(admission.leaseId === leaseId && admission.authorized === true &&
              admission.paymentIntent === lease.paymentIntent);
          });
          return true;
        },
        async infer(lease) {
          const reply = await run.infer(lease);
          requestId = reply.requestId;
          await step("host-load-and-inference", async () => {
            requireMatch(identifier(requestId));
            const execution = await run.hostExecution(leaseId, requestId);
            matches(expected, execution);
            requireMatch(execution.leaseId === leaseId && execution.requestId === requestId &&
              execution.loaded === true && execution.completed === true &&
              execution.fallback === false && execution.simulated === false &&
              execution.units === reply.units);
          });
          return reply;
        },
        end: lease => run.end(lease),
        async records(lease, reply) {
          const records = await run.records(lease, reply);
          await step("served-usage", async () => {
            const usage = records.usage;
            requireMatch(usage.leaseId === leaseId && usage.requestId === requestId &&
              usage.revisionId === expected.revisionId && usage.hostId === expected.hostId);
          });
          return records;
        },
        cleanupLease: () => run.cleanupLease(),
        cleanupRenter: () => run.cleanupRenter(),
      };
    },
  };
}

import { checkSandboxConnect } from "./sandbox-connect.mjs";
import { renterSession } from "./renter-session.mjs";
import { withAdmittedHost } from "./host-admission.mjs";
import { certifiedServing } from "./certified-serving.mjs";
import { pathToFileURL } from "node:url";
import { runJourneys, leaseJourney } from "./dogfood.mjs";
import { leaseRun } from "./hosted-lease.mjs";
import { desktop } from "./hosted-squad.mjs";
import { squadJourney } from "./squad-inference.mjs";

const leaseFields = ["portal", "plane", "payment", "target.hostId", "target.model",
  "address.line1", "address.city", "address.state", "address.postal_code"];

export function journeyConfig(suite, raw) {
  if (!raw?.trim()) throw Error("Missing or empty JOURNEY_CONFIG");
  let config;
  try {
    config = JSON.parse(raw);
  } catch {
    throw Error("Invalid JSON in JOURNEY_CONFIG");
  }
  const fields = suite === "lease" ? leaseFields : ["api"];
  const missing = fields.filter(field => {
    const value = field.split(".").reduce((obj, key) => obj?.[key], config);
    return typeof value !== "string" || !value.trim();
  });
  if (missing.length) throw Error("Missing or invalid JOURNEY_CONFIG fields: " + missing.join(", "));
  return config;
}

export async function execute(suite, provision, report) {
  if (!["lease", "squad"].includes(suite)) throw Error();
  const journey = suite === "lease"
    ? async step => {
      const owner = await step("prepare", provision);
      await withAdmittedHost(owner, step, async selection => {
        const adapter = { prepare() {
          if (typeof owner.collectSandboxTransfer !== "function") {
            throw Error("Missing sandbox Connect owner");
          }
          const run = leaseRun(owner, renterSession(owner));
          return { ...run, async records(lease, response) {
            const records = await run.records(lease, response);
            await step("sandbox-usd-connect", async () => {
              checkSandboxConnect(lease, await owner.collectSandboxTransfer(lease));
            });
            return records;
          } };
        } };
        await leaseJourney(certifiedServing(adapter, selection, step), step);
      });
    }
    : step => squadJourney({ prepareDesktop: async () => desktop(await provision()) }, step);
  return runJourneys({ [suite]: journey }, report);
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const suite = process.argv[2];
  // Only the TEST runner owner may supply session lifecycle and credentials.
  const provision = async () => {
    let config;
    try {
      config = journeyConfig(suite, process.env.JOURNEY_CONFIG);
    } catch (error) {
      console.error(error.message);
      throw error;
    }
    const owner = await import("file:///opt/spanopticon/test-journeys/" + suite + ".mjs");
    return owner.open(config);
  };
  const passed = await execute(suite, provision, event => console.log(JSON.stringify(event)))
    .catch(() => false);
  if (!passed) process.exitCode = 1;
}

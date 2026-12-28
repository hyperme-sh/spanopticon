import { pathToFileURL } from "node:url";
import { runJourneys, leaseJourney, squadJourney } from "./dogfood.mjs";
import { withAdmittedHost } from "./host-admission.mjs";
import { leaseRun } from "./hosted-lease.mjs";
import { desktop } from "./hosted-squad.mjs";

export async function execute(suite, provision, report) {
  if (!["lease", "squad"].includes(suite)) throw Error();
  const journey = suite === "lease"
    ? async step => {
      const owner = await step("prepare", provision);
      await withAdmittedHost(owner, step, async selection => {
        const run = leaseRun(owner);
        const find = run.findModel;
        run.findModel = renter => find(renter, selection);
        await leaseJourney({ prepare: () => run }, step);
      });
    }
    : step => squadJourney({ prepareDesktop: async () => desktop(await provision()) }, step);
  return runJourneys({ [suite]: journey }, report);
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const suite = process.argv[2];
  // Only the TEST runner owner may supply session lifecycle and credentials.
  const provision = async () => {
    const owner = await import("file:///opt/spanopticon/test-journeys/" + suite + ".mjs");
    return owner.open(JSON.parse(process.env.JOURNEY_CONFIG));
  };
  const passed = await execute(suite, provision, event => console.log(JSON.stringify(event)))
    .catch(() => false);
  if (!passed) process.exitCode = 1;
}

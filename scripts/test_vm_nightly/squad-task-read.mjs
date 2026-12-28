// The runner supplies independent clients and state probes. Never log task data.
import { isDeepStrictEqual } from "node:util";

function requireCheck(ok, message) {
  if (!ok) throw new Error(message);
}

const counters = ["revision", "tasks", "leases", "charges", "events"];

async function snapshot(probe) {
  const state = await probe();
  for (const name of counters) {
    requireCheck(Number.isSafeInteger(state[name]) && state[name] >= 0, "missing owner counter");
  }
  requireCheck(typeof state.assignment === "string" && state.assignment.length > 0, "missing assignment");
  return structuredClone(state);
}

// read returns the normalized Plane status and body, including for typed denials.
export async function compareOwnerReads({ clients, probe, expected, operationId, request }) {
  const before = await snapshot(probe);
  const summary = [];
  for (const major of [1, 2]) {
    const client = clients[major];
    requireCheck(client?.sdkVersion?.startsWith(major + "."), "wrong SDK generation");
    requireCheck(/^\d{4}-\d{2}-\d{2}$/.test(client.protocol) && client.tools === true,
      "tool negotiation missing");
    for (let attempt = 0; attempt < 2; attempt++) {
      const result = await client.read(operationId, structuredClone(request));
      requireCheck(isDeepStrictEqual(result, expected), "unexpected task status or denial");
      requireCheck(isDeepStrictEqual(await snapshot(probe), before), "owner state changed during read");
    }
    summary.push({ sdkVersion: client.sdkVersion, protocol: client.protocol, tools: true });
  }
  return summary;
}

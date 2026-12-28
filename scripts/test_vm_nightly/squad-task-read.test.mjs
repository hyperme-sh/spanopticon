import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { compareOwnerReads } from "./squad-task-read.mjs";

const fixture = JSON.parse(readFileSync(new URL("./fixtures/squad-task-status.json", import.meta.url)));
function scenario(denied = false) {
  const state = { revision: 7, tasks: 1, assignment: fixture.request.assignment_id, leases: 1, charges: 0, events: 1 };
  const expected = denied ? { status: 403, body: fixture.denied } : { status: 200, body: fixture.success };
  function client(major) {
    return { sdkVersion: major + ".fixture", protocol: "2025-11-25", tools: true, calls: 0,
      async read(name, input) {
        this.calls++;
        assert.equal(name, "readSquadTaskStatus");
        assert.deepEqual(input, fixture.request);
        assert.ok(!Object.hasOwn(input, "action"));
        return structuredClone(expected);
      } };
  }
  return { ...fixture, expected, clients: { 1: client(1), 2: client(2) }, probe: () => state };
}

test("synthetic contract compares two reads per client without exposing results", async () => {
  for (const denied of [false, true]) {
    const input = scenario(denied);
    const summary = await compareOwnerReads(input);
    assert.deepEqual(summary.map(row => row.sdkVersion), ["1.fixture", "2.fixture"]);
    for (const client of Object.values(input.clients)) assert.equal(client.calls, 2);
    assert.ok(!JSON.stringify(summary).includes(fixture.success.task_id));
  }
});

test("detects mutation even if the probe returns the same object", async () => {
  const input = scenario();
  input.clients[2].read = () => { input.probe().revision++; return input.expected; };
  await assert.rejects(compareOwnerReads(input), /owner state changed/);
});

test("rejects both unauthorized success and extra fields on a denial", async () => {
  for (const result of [{ status: 200, body: fixture.success },
    { status: 403, body: { ...fixture.denied, task_id: fixture.success.task_id } }]) {
    const input = scenario(true);
    input.clients[1].read = () => result;
    await assert.rejects(compareOwnerReads(input), /unexpected task/);
    assert.equal(input.clients[2].calls, 0);
  }
});

test("missing negotiated tools or a timeout cannot produce a passing comparison", async () => {
  const input = scenario();
  input.clients[1].tools = false;
  await assert.rejects(compareOwnerReads(input), /negotiation/);
  input.clients[1].tools = true;
  input.clients[1].read = () => { throw new Error("timeout"); };
  await assert.rejects(compareOwnerReads(input), /timeout/);
  assert.equal(input.clients[2].calls, 0);
});

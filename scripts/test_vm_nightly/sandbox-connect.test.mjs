import test from "node:test";
import assert from "node:assert/strict";
import { checkSandboxConnect } from "./sandbox-connect.mjs";

const lease = { id: "lease", tenantId: "tenant", billingId: "bill", paymentIntent: "pi_test",
  expectedMinor: 135, currency: "usd" };
const metadata = { lease_id: "lease", tenant_id: "tenant", billing_record_id: "bill", host_org_id: "org" };
const collection = {
  source: "payment_transfer_owner_collection", schema_version: 1,
  native_charge: { id: "ch_test", object: "charge", livemode: false, payment_intent: "pi_test",
    status: "succeeded", currency: "usd", paid: true, captured: true, amount: 135,
    amount_captured: 135, refunded: false, amount_refunded: 0 },
  connect_transfer: { id: "tr_test", object: "transfer", currency: "usd", livemode: false,
    amount: 100, reversed: false, amount_reversed: 0, source_transaction: "ch_test",
    destination: "acct_host", metadata },
  connect_dispatch: { source_recheck: { ...metadata, charge_id: "ch_test",
    account_id: "acct_host", amount_cents: 100 } },
};

test("sandbox USD Connect reconciles a smaller host share against the original charge", () => {
  checkSandboxConnect(lease, collection);
  for (const field of ["native_charge", "connect_transfer"]) {
    for (const key of Object.keys(collection[field])) {
      const changed = structuredClone(collection);
      changed[field][key] = null;
      assert.throws(() => checkSandboxConnect(lease, changed));
    }
  }
  for (const key of Object.keys(metadata)) {
    const changed = structuredClone(collection);
    changed.connect_transfer.metadata[key] = "other";
    assert.throws(() => checkSandboxConnect(lease, changed));
  }
  for (const field of ["native_charge", "connect_transfer"]) {
    const changed = structuredClone(collection);
    changed[field].livemode = true;
    assert.throws(() => checkSandboxConnect(lease, changed));
  }
});

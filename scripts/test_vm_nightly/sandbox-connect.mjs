// Compare the private Payment owner collection with the renter's paid lease.
// Keep the provider journal and identifiers out of the journey report.
export function checkSandboxConnect(lease, collection) {
  const charge = collection?.native_charge;
  const transfer = collection?.connect_transfer;
  const source = collection?.connect_dispatch?.source_recheck;
  const scope = transfer?.metadata;
  if (!(collection?.source === "payment_transfer_owner_collection" &&
    collection.schema_version === 1 && charge?.object === "charge" &&
    charge.livemode === false && charge.currency === "usd" && lease.currency === "usd" &&
    charge.status === "succeeded" && charge.paid === true && charge.captured === true &&
    charge.refunded === false && charge.amount_refunded === 0 &&
    /^pi_[a-zA-Z0-9]+$/.test(lease.paymentIntent) && charge.payment_intent === lease.paymentIntent &&
    Number.isSafeInteger(lease.expectedMinor) && lease.expectedMinor > 0 &&
    charge.amount === lease.expectedMinor && charge.amount_captured === lease.expectedMinor &&
    transfer?.object === "transfer" && /^tr_[a-zA-Z0-9]+$/.test(transfer.id) &&
    transfer.livemode === false && transfer.currency === "usd" &&
    transfer.reversed === false && transfer.amount_reversed === 0 &&
    /^ch_[a-zA-Z0-9]+$/.test(charge.id) && transfer.source_transaction === charge.id &&
    source?.charge_id === charge.id && /^acct_[a-zA-Z0-9]+$/.test(source.account_id) &&
    transfer.destination === source.account_id && transfer.amount === source.amount_cents &&
    Number.isSafeInteger(transfer.amount) && transfer.amount > 0 && transfer.amount <= charge.amount &&
    scope?.lease_id === lease.id && source.lease_id === lease.id &&
    scope.tenant_id === lease.tenantId && source.tenant_id === lease.tenantId &&
    scope.billing_record_id === lease.billingId && source.billing_record_id === lease.billingId &&
    scope.host_org_id && scope.host_org_id === source.host_org_id)) {
    throw Error("Sandbox USD Connect transfer mismatch");
  }
}

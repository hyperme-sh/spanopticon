# Certified TEST lease

Use the selection from the fresh Host admission spec in the nightly lease callback.

```js
await leaseJourney(certifiedServing(adapter, selection, step), step);
```

The #318 driver owns cleanup, unit and charge reconciliation. The #316 adapter
needs independent current Plane scorecard, scoped Gateway admission, observed
Host execution and metered usage reads. Never populate those observations by
copying selection fields. Join private identifiers inside the trusted runner
and keep them out of the renter UI and reports. Missing joins fail the stage.
PR fixtures exercise refusal paths. Live checks depend on the owner adapters
and the scheduled #317 driver.

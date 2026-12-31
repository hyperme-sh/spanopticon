# Model-backed Squad qualification

In the hosted #317 driver call
`await squadJourney(adapter, step)` from `squad-inference.mjs` using #318's
desktop lifecycle. Keep the disposable session, real Visor dialog and
delegation cleanup. After approval, wait for the Conductor trace and an
independent inference response under the same request. Compare the
run-specific transformation with the visible owner result before and after
resume. Preserve the status panel when resuming. The revoked probe must
exercise the original delegation and report an explicit refusal.

The live adapter must honor the observation deadline and keep prompts,
outputs and identifiers in memory. Only fixed stage names are reported.
The static status view alone cannot satisfy this test. Live task output,
execution records and the scheduler are dependencies of the owner journey.

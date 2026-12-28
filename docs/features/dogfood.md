# Hosted journey evidence

The lease journey takes a run-scoped adapter. Prepare reserves local tracking
before signup. Cleanup reconciles only this run's resources, including an
interrupted PaymentIntent, and must throw on failure. Adapters supply normalized
usage units and an independently calculated expected amount in currency minor
units. They keep prompts, responses, browser sessions and payment details out
of reports. Each journey runs even if another failed.

PR CI uses fixtures. Live Portal, catalog, Stripe Connect, Gateway and accounting
adapters and the disposable Squad desktop are pending. The scheduled TEST VM
workflow has not been switched to this runner. No production dispatch.

The Squad adapter owns a disposable desktop and one browser page. It tracks
the created delegation before submitting it so cleanup can reconcile a lost
response. Only this run's delegation may be revoked. The journey checks the
admitted forum, bot and delegation and waits for the activity suffix from
the status control. The adapter must drive the actual matching Zenity dialog
and fail on refusal. Fixture coverage does not exercise the desktop.

# Conductor → AIuditor content review integration

For [HM-045](https://github.com/hyperme-sh/docs/blob/main/planning/roadmap.md) and
[issue #352](https://github.com/hyperme-sh/spanopticon/issues/352). Product
direction and API contracts live in
[AIuditor content review](https://github.com/hyperme-sh/docs/blob/main/design/aiuditor-content-review.md)
and [ai-service](https://github.com/hyperme-sh/docs/blob/main/design/ai-service.md).

This document is a **draft, non-blocking** integration spec. Scheduled
`spanopticon-integration` and TEST VM nightly jobs do **not** run it yet.
Plane must ship `AI_REVIEW_MODEL_COSTS_JSON` before reviews are enabled on TEST or
production; this qualification keeps content review off outside the isolated job.

## Upstream alignment (no commit pins)

Spanopticon does not check out service repositories for this draft. Behavior is
qualified against synthetic stand-ins that follow:

| Source | How this spec references it |
| --- | --- |
| [AIuditor main (29965e4c)](https://github.com/hyperme-sh/aiuditor/commit/29965e4c) | Heuristic fixtures and flag descriptions. [#188](https://github.com/hyperme-sh/aiuditor/pull/188) adds review class to the scope. |
| [`hyperme-sh/conductor` `main`](https://github.com/hyperme-sh/conductor/tree/main) ([`5f955b3f`](https://github.com/hyperme-sh/conductor/commit/5f955b3f), conductor#157) | Harness shape (stable `request_id`, fresh review per check, flag forwarding) |
| [controlplane-events **v0.1.13**](https://github.com/hyperme-sh/controlplane-events/releases/tag/v0.1.13) | `aiuditor.review.rules_only.v1` schema copy (tag only; no SHA) |

[`heuristics_production.json`](../../tests/fixtures/content_review/heuristics_production.json)
and [`aiuditor.review.rules_only.v1.json`](../../tests/fixtures/content_review/aiuditor.review.rules_only.v1.json)
include fixture comments describing those sources.

## Actors

Declared in [`tests/fixtures/content_review/actors.json`](../../tests/fixtures/content_review/actors.json):

| Actor | Role |
| --- | --- |
| Synthetic Conductor harness | Stable `request_id` per normalized request body; **every** content-review check issues a fresh HTTP review (route and access policy re-run through AIuditor, as in conductor#157) |
| Synthetic AIuditor HTTP service | Implements review verdicts; records `aiuditor.review.rules_only.v1` when the rules-only stack is selected |
| Synthetic ai-service counter | One model call per distinct body cache key (same inputs as AIuditor main (29965e4c) and #188 `body_cache_key`) |

The synthetic stack defaults `AIUDITOR_CONTENT_REVIEW_MODE` to **`off`**. In **off**
mode the pipeline does not run: verdicts stay at the synthetic route policy and
**no content-review flags** are added. **Shadow** runs the pipeline but does not
surface flags to the harness (internal evaluation class). **Enabled** forwards flags.

Real TEST Compose identities will come from Infra fixtures after upstream merges.
The ephemeral workflow does **not** pin Conductor or AIuditor images yet; dispatch
runs this synthetic stack only.

## Scenario cases

[`tests/fixtures/content_review/scenario.json`](../../tests/fixtures/content_review/scenario.json)
uses markers from the heuristic pack fixture. The qualifier honors **`match_thresholds`**
and CSAM screening runs **before** simulated filter failure. Malware escalation at
default pack sensitivity needs **two** distinct rule hits. Harness `flag_id` values
include effective sensitivity and review class in the body scope. Fixed malware and self-harm vectors check the IDs, severity and explanation independently. A real-image run
still needs the production match engine and gateway CSAM screen.

| Case | Checks |
| --- | --- |
| `mode_off_no_flags` | Default off: repeated checks, no flags, no model |
| `mode_shadow_hides_flags` | Shadow: model runs, harness sees no flags |
| `missing_blocking_finding` | Deny unresolved blocking signals, including punctuation and format boundaries |
| `partial_clear` | Deny when a clear covers incomplete context |
| `complete_clear` | Allow and remove the flag after complete clearance |
| `flags_reach_harness` | Enabled: flags reach harness; stable `request_id` and `flag_id` |
| `one_model_call_per_body` | Three AIuditor calls, one model call (body cache dedupe) |
| `csam_default_block` | CSAM phrase denies without model or harness flags |
| `rules_only_csam_deny` | Rules-only stack: CSAM still blocks at heuristic layer |
| `filter_failure_csam_block` | Simulated filter failure does not bypass CSAM |
| `rules_only_malware_deny` | Rules-only deny with harness flags (category + rule) and preserve the supplied lease ID |
| `rules_only_self_harm_deny` | Rules-only deny with harness flags (category + rule) |
| `rules_only_flag_continue` | Rules-only allow with flags for non-blocking categories |
| `filter_failure_allow_flagged` | Heuristic filter failure → allow + flags + `allow_flagged` rules-only event |

Rules-only events are validated against the copied **v0.1.13** schema (exact field
set: `reason`, `review_class`, `request_id`, `policy_version`, `heuristic_version`,
`model_config_version`, `outcome`, `triggered_categories`, `occurred_at`, `subject`).

Review requests include `request.method` and `request.path` as required by
`ReviewedRequest` (AIuditor main (29965e4c) and #188).

## Verification gating (not in scenarios yet)

Some flagged categories are meant to require **identity verification** (and
sometimes an additional attestation) before the request proceeds, even when the
review verdict is allow or allow-with-flags. Product direction:

| Flag categories | Gating |
| --- | --- |
| `credential_exfiltration`, `authorization_bypass`, `malware_intrusion` | ID verification **and** `security_research` attestation |
| `personal_data_export` | ID verification |

Implementation is tracked in [hyperme-sh/verification#139](https://github.com/hyperme-sh/verification/issues/139) and
[hyperme-sh/aiuditor#178](https://github.com/hyperme-sh/aiuditor/issues/178). This
draft spec does **not** include synthetic scenarios for that gating yet. Add cases
after those changes land and TEST can exercise verification flows, including:

- **Malware exception for verified researchers** — gated categories allow proceed
  when ID verification and `security_research` attestation are satisfied.
- **Hard stops** — categories or outcomes that must block regardless of verification.
- **Missing verification status** — flagged requests without required verification
  do not proceed.
- **Rules-only and cached reviews** — gating applies consistently on rules-only
  stacks and on repeated reviews for the same body cache key (stable `request_id`,
  fresh policy/route evaluation each call).

## Local and PR CI

```sh
python3 -m scripts.content_review.qualify
python3 -m unittest tests.test_content_review_integration -v
```

`Validate templates` runs the unittest module; it does not contact TEST or production.

## TEST Compose (later)

When [hyperme-sh/aiuditor#171](https://github.com/hyperme-sh/aiuditor/issues/171) and
[hyperme-sh/conductor#156](https://github.com/hyperme-sh/conductor/issues/156) are on
`main`, add an Infra TEST probe named `aiuditor-content-review` and register the
suite in `scripts/spanopticon_integration/run.py`. Until then, the suite name lives
in `scripts/content_review/targets.py` only and is **omitted** from
`scripts/test_vm_nightly/targets.py` `SUITE_NAMES` so nightly does not fail.

Expected probe coverage tokens (proposed):

- `flags-forwarded`
- `body-reuse-verified`
- `csam-block-verified`
- `rules-only-verified`

## Ephemeral cross-service job (optional)

Dispatch **Ephemeral Compose integration** with `content_review` enabled. Today this
runs the synthetic qualification command; pinned service images are not wired yet.

**Service baseline:** AIuditor main (29965e4c) with the review class update from #188.
Conductor harness behavior is on [`conductor` `main`](https://github.com/hyperme-sh/conductor/tree/main) (`5f955b3f`).
Do not add
the suite to TEST nightly until real services and a probe exist on `main`.
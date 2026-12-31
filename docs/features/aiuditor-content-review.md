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

## Actors

Declared in [`tests/fixtures/content_review/actors.json`](../../tests/fixtures/content_review/actors.json):

| Actor | Role |
| --- | --- |
| Synthetic Conductor harness | One content review per request body digest; forwards `flags` to the harness aggregate |
| Synthetic AIuditor HTTP service | Implements the review verdict contract for qualification |
| Synthetic ai-service counter | Records full-reviewer calls (no prompts stored) |

The TEST Compose renderer will later supply real Conductor and AIuditor service
identities from Infra fixtures. Until upstream issues land, only the synthetic
stack in `scripts/content_review/` exercises the scenario.

## Scenario cases

[`tests/fixtures/content_review/scenario.json`](../../tests/fixtures/content_review/scenario.json)
uses markers from the AIuditor synthetic heuristic pack (aligned with
[hyperme-sh/aiuditor#175](https://github.com/hyperme-sh/aiuditor/pull/175)):

| Case | Checks |
| --- | --- |
| `flags_reach_harness` | `destructive_action` flag on an allow verdict reaches the harness |
| `one_model_call_per_body` | Three content reviews of the same body cause one model call |
| `csam_default_block` | CSAM phrase denies without a model call |
| `rules_only_blocking_category` | Rules-only path denies malware escalation without a model call; emits `aiuditor.review.rules_only.v1` |
| `rules_only_flag_continue` | Rules-only path allows with heuristic flags for non-blocking categories |

Heuristic phrases live in
[`heuristics_synthetic.json`](../../tests/fixtures/content_review/heuristics_synthetic.json).

Shadow mode and default-off rollout (`AIUDITOR_CONTENT_REVIEW_MODE`) stay
operator choices on real deployments. The isolated qualification runs with
`enabled` only inside this script.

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
suite in `scripts/spanopticon_integration/run.py`. Until then, the suite name is
reserved in `scripts/test_vm_nightly/targets.py` only.

Expected probe coverage tokens (proposed):

- `flags-forwarded`
- `body-reuse-verified`
- `csam-block-verified`
- `rules-only-verified`

## Ephemeral cross-service job (optional)

Dispatch **Ephemeral Compose integration** with `content_review` enabled after
pinned Conductor and AIuditor images are available. The workflow uses the same
fixture scenario against the compiled Conductor command when the dependency pull
requests merge.
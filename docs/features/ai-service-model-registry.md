# ai-service model registry (HM-046)

Spanopticon operators enable registry-based AIuditor review selection by configuring
**Plane** model rates and an **ai-service** review policy. USD prices live only on Plane;
ai-service never embeds rates in `AI_REVIEW_POLICY_JSON`.

Design: [ai-service platform design](https://github.com/hyperme-sh/docs/blob/main/design/ai-service.md),
[platform review API](https://github.com/hyperme-sh/ai-service/blob/main/docs/features/platform-review-api.md),
and [Plane AI review journal](https://github.com/hyperme-sh/plane/blob/main/docs/features/ai-review-journal.md).

## Plane: `AI_REVIEW_MODEL_COSTS_JSON`

Declare and supply this in `plane.env`, `plane-secrets`, or the plane accounting ConfigMap.
Do not commit operator prices to git.

The value is a JSON **object**. Each key is a reviewer **model id** (string) or the reserved
key `default`. Each entry is an object with:

| Field | Required | Meaning |
| --- | --- | --- |
| `input_per_million` | yes | Non-negative decimal USD per million input tokens |
| `output_per_million` | yes | Non-negative decimal USD per million output tokens |
| `complete_flat_usd` | no | Non-negative flat USD when an attempt completes (defaults to 0) |

Plane parses this setting when ai-service calls `begin_attempt`, `measured`, or
`POST …/model-rates`. Missing configuration, invalid JSON, or a model without an entry (and
without `default`) returns HTTP 503 naming `AI_REVIEW_MODEL_COSTS_JSON` and, when applicable,
the model id. Explicit zero rates are allowed.

Rules-only review completions that never call `begin_attempt` do not require this setting.
Disable customer review funding with `AI_REVIEW_FUNDING_ENABLED=false` on Plane and
`funding.enabled: false` in policy when operators want rules-only behavior without model calls.

Requirement details: [`plane.yaml`](../profiles/enterprise/service-requirements/plane.yaml).

## ai-service: `AI_REVIEW_POLICY_JSON`

Supply in `ai.env` (Compose) or the ai-service Secret (Helm). The policy lists reviewers
(`model`, `provider`, `base_url`, moderation flags, optional `local_only`, registry metadata)
and may include a top-level `registry` object:

| `registry` field | Meaning |
| --- | --- |
| `aiuditor_capability_floor` | Minimum capability levels for AIuditor review classes |
| `decision_capability_floors` | Per future `decision.*` class floors |
| `estimated_input_tokens` / `estimated_output_tokens` | Token assumptions for ranking (defaults 2200 / 150) |

When `registry` is present, ai-service requests rates from Plane for qualifying models, drops
models Plane cannot rate, and picks the lowest estimated attempt cost (then self-hosted, then
lower `latency_ms`). Policies without `registry` keep first-match reviewer selection.

Requirement details: [`ai.yaml`](../profiles/enterprise/service-requirements/ai.yaml).

Also configure `HYPERMESH_PLANE_URL`, `PLANE_SERVICE_URL`, and `PLANE_AI_TOKEN` on ai-service,
and ensure Plane lists every reviewer `model` id (or a `default` entry) in
`AI_REVIEW_MODEL_COSTS_JSON` before enabling model reviews.

## Local validation

Spanopticon ships offline validators (same shapes Plane and ai-service enforce):

```sh
python3 -m unittest discover -s tests -p 'test_ai_review*.py' -v
python3 -m scripts.model_registry.qualify
```

The qualification harness uses **synthetic** policy and cost fixtures with explicit zero
rates only; it does not contact Plane or ai-service and is not scheduled on TEST nightly yet.

## Related integration specs

- [Conductor → AIuditor content review](aiuditor-content-review.md) (HM-045, draft) notes that
  TEST enablement waits on this Plane setting.
- Cross-service registry behavior against live Plane is tracked under
  [hyperme-sh/spanopticon#367](https://github.com/hyperme-sh/spanopticon/issues/367) and
  [hyperme-sh/plane#236](https://github.com/hyperme-sh/plane/issues/236).
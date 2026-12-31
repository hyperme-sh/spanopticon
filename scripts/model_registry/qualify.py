"""Synthetic qualification for HM-046 model registry settings (no live Plane or ai-service)."""

from __future__ import annotations

import json
from pathlib import Path

from deployment.ai_review_model_costs import parse_ai_review_model_costs
from deployment.ai_review_policy import validate_ai_review_policy_registry

_FIXTURES = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "model_registry"


def _load(name: str) -> str:
    return (_FIXTURES / name).read_text()


def _models_from_policy(policy: dict) -> set[str]:
    models: set[str] = set()
    for entry in policy.get("reviewers") or []:
        if isinstance(entry, dict):
            model = str(entry.get("model") or "").strip()
            if model:
                models.add(model)
    return models


def main() -> int:
    policy = json.loads(_load("policy_registry.json"))
    costs_raw = _load("plane_model_costs.json")
    validate_ai_review_policy_registry(json.dumps(policy))
    rates = parse_ai_review_model_costs(costs_raw)
    models = _models_from_policy(policy)
    if not models:
        raise SystemExit("fixture policy has no reviewer models")
    for model in models:
        if model not in rates and "default" not in rates:
            raise SystemExit(f"fixture costs missing model {model!r} and default")
    local_only = {
        str(entry.get("model"))
        for entry in policy.get("reviewers") or []
        if isinstance(entry, dict) and entry.get("local_only") is True
    }
    if "synthetic-local" not in local_only:
        raise SystemExit("expected synthetic-local reviewer in fixture")
    print("model-registry-qualify-ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
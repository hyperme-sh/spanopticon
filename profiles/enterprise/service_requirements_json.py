"""Load json_validate hooks declared in enterprise service requirement YAML."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

import yaml

from deployment.ai_review_model_costs import validate_ai_review_model_costs
from deployment.ai_review_policy import validate_ai_review_policy_registry

ROOT = Path(__file__).resolve().parent / "service-requirements"

VALIDATORS: dict[str, Callable[[str], None]] = {
    "ai_review_model_costs": validate_ai_review_model_costs,
    "ai_review_policy_registry": validate_ai_review_policy_registry,
}


def iter_json_validated_settings() -> list[tuple[str, str, str]]:
    """Yield (service_stem, setting_name, validator_key) for each declared hook."""
    found: list[tuple[str, str, str]] = []
    for path in sorted(ROOT.glob("*.yaml")):
        doc = yaml.safe_load(path.read_text())
        for item in doc.get("requirements") or []:
            hook = item.get("json_validate")
            if not hook:
                continue
            if hook not in VALIDATORS:
                raise ValueError(f"Unknown json_validate {hook!r} on {item['name']} in {path.name}")
            found.append((path.stem, item["name"], hook))
    return found
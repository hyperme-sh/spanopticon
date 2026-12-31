"""Validate ai-service AI_REVIEW_POLICY_JSON registry block (no reviewer secrets or prices)."""

from __future__ import annotations

import json
from typing import Any

SETTING_NAME = "AI_REVIEW_POLICY_JSON"


class ReviewPolicyValidationError(ValueError):
    """Raised when registry configuration does not match ai-service expectations."""


def _capability_map(raw: Any) -> dict[str, int]:
    if not isinstance(raw, dict):
        return {}
    parsed: dict[str, int] = {}
    for key, value in raw.items():
        try:
            parsed[str(key)] = int(value)
        except (TypeError, ValueError) as exc:
            raise ReviewPolicyValidationError(f"Invalid {SETTING_NAME}") from exc
    return parsed


def validate_ai_review_policy_registry(raw: str) -> None:
    """Validate JSON policy; when ``registry`` is present, check registry fields only."""
    text = raw.strip()
    if not text:
        return
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ReviewPolicyValidationError(f"Invalid {SETTING_NAME}") from exc
    if not isinstance(data, dict):
        raise ReviewPolicyValidationError(f"Invalid {SETTING_NAME}")
    block = data.get("registry")
    if block is None:
        return
    if not isinstance(block, dict):
        raise ReviewPolicyValidationError(f"Invalid {SETTING_NAME}")
    _capability_map(block.get("aiuditor_capability_floor"))
    raw_decision = block.get("decision_capability_floors") or {}
    if not isinstance(raw_decision, dict):
        raise ReviewPolicyValidationError(f"Invalid {SETTING_NAME}")
    for class_name, floor in raw_decision.items():
        if not isinstance(class_name, str) or not class_name:
            raise ReviewPolicyValidationError(f"Invalid {SETTING_NAME}")
        _capability_map(floor)
    try:
        estimated_input = int(block.get("estimated_input_tokens") or 2200)
        estimated_output = int(block.get("estimated_output_tokens") or 150)
    except (TypeError, ValueError) as exc:
        raise ReviewPolicyValidationError(f"Invalid {SETTING_NAME}") from exc
    if estimated_input < 0 or estimated_output < 0:
        raise ReviewPolicyValidationError(f"Invalid {SETTING_NAME}")
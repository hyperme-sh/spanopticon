"""Validate Plane AI_REVIEW_MODEL_COSTS_JSON (shape only; operators supply values)."""

from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
from typing import Any

SETTING_NAME = "AI_REVIEW_MODEL_COSTS_JSON"


class ModelCostsValidationError(ValueError):
    """Raised when operator model cost JSON does not match the Plane contract."""


def _rate_decimal(spec: dict[str, Any], key: str) -> Decimal:
    try:
        value = Decimal(str(spec.get(key, 0)))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ModelCostsValidationError(f"{SETTING_NAME} is invalid") from exc
    if not value.is_finite() or value < 0:
        raise ModelCostsValidationError(f"{SETTING_NAME} is invalid")
    return value


def parse_ai_review_model_costs(raw: str) -> dict[str, dict[str, Decimal]]:
    """Parse and validate JSON object mapping model ids to rate specs."""
    text = raw.strip()
    if not text:
        raise ModelCostsValidationError(f"{SETTING_NAME} is not configured")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ModelCostsValidationError(f"{SETTING_NAME} is invalid") from exc
    if not isinstance(data, dict):
        raise ModelCostsValidationError(f"{SETTING_NAME} is invalid")
    rates: dict[str, dict[str, Decimal]] = {}
    for name, spec in data.items():
        if not isinstance(name, str) or not name:
            raise ModelCostsValidationError(f"{SETTING_NAME} is invalid")
        if not isinstance(spec, dict):
            raise ModelCostsValidationError(f"{SETTING_NAME} is invalid")
        rates[name] = {
            "input_per_million": _rate_decimal(spec, "input_per_million"),
            "output_per_million": _rate_decimal(spec, "output_per_million"),
            "complete_flat_usd": _rate_decimal(spec, "complete_flat_usd"),
        }
    return rates


def validate_ai_review_model_costs(raw: str) -> None:
    """Raise ModelCostsValidationError when raw JSON does not match Plane rules."""
    parse_ai_review_model_costs(raw)
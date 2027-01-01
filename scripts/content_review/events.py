"""Validate aiuditor.review.rules_only.v1 payloads for the integration harness."""
from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from importlib.util import find_spec
from pathlib import Path
from typing import Any

from scripts.content_review.fixtures import FIXTURE_DIR

EVENT_TYPE = "aiuditor.review.rules_only.v1"
SCHEMA_PATH = FIXTURE_DIR / "aiuditor.review.rules_only.v1.json"
_UUID = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)
_REQUIRED_KEYS = frozenset(
    {
        "reason",
        "review_class",
        "request_id",
        "policy_version",
        "heuristic_version",
        "model_config_version",
        "outcome",
        "triggered_categories",
        "occurred_at",
        "subject",
    }
)
_SUBJECT_KEYS = frozenset(
    {"tenant_id", "organization_id", "lease_id", "task_id", "user_id", "local_only"}
)


def validate_rules_only_payload(payload: dict[str, Any]) -> None:
    keys = set(payload)
    if keys != _REQUIRED_KEYS:
        extra = keys - _REQUIRED_KEYS
        missing = _REQUIRED_KEYS - keys
        raise ValueError(f"rules_only payload keys mismatch; extra={extra!r} missing={missing!r}")
    if payload["review_class"] not in ("aiuditor.review", "aiuditor.internal_evaluation"):
        raise ValueError("invalid review_class")
    if payload["outcome"] not in ("deny", "allow_flagged"):
        raise ValueError("invalid outcome")
    if not _UUID.fullmatch(str(payload["request_id"])):
        raise ValueError("invalid request_id")
    subject = payload["subject"]
    if set(subject) != _SUBJECT_KEYS:
        raise ValueError("subject has unexpected fields")
    if not _UUID.fullmatch(str(subject["tenant_id"])):
        raise ValueError("invalid subject.tenant_id")
    if not isinstance(payload["triggered_categories"], list):
        raise ValueError("triggered_categories must be a list")
    if find_spec("jsonschema") is not None:
        validate_with_jsonschema(payload)


def validate_with_jsonschema(payload: dict[str, Any]) -> None:
    import jsonschema

    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator(schema).validate(payload)


def build_rules_only_payload(
    *,
    reason: str,
    review_class: str,
    request_id: str,
    tenant_id: str,
    policy_version: str,
    heuristic_version: str,
    model_config_version: str,
    outcome: str,
    triggered_categories: list[str],
    lease_id: str | None = None,
    local_only: bool = False,
    occurred_at: str | None = None,
) -> dict[str, Any]:
    payload = {
        "reason": reason,
        "review_class": review_class,
        "request_id": request_id,
        "policy_version": policy_version,
        "heuristic_version": heuristic_version,
        "model_config_version": model_config_version,
        "outcome": outcome,
        "triggered_categories": sorted(triggered_categories),
        "occurred_at": occurred_at or datetime.now(UTC).isoformat(),
        "subject": {
            "tenant_id": tenant_id,
            "organization_id": None,
            "lease_id": lease_id,
            "task_id": None,
            "user_id": None,
            "local_only": local_only,
        },
    }
    validate_rules_only_payload(payload)
    return payload
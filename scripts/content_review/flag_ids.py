"""Stable harness flag identifiers (aiuditor_service.content_review.flag_ids)."""
from __future__ import annotations

import uuid


def deterministic_flag_id(*, scope_key: str, category: str, rule_id: str) -> str:
    material = f"aiuditor:content-review-flag:{scope_key}:{category}:{rule_id}"
    return str(uuid.uuid5(uuid.NAMESPACE_URL, material))
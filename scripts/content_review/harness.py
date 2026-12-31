"""Conductor-shaped harness: stable request_id per body, fresh AIuditor call each check."""
from __future__ import annotations

import hashlib
import json
import urllib.request
import uuid
from typing import Any

from scripts.content_review.events import validate_rules_only_payload
from scripts.content_review.flag_ids import deterministic_flag_id
from scripts.content_review.stack import SyntheticStack, envelope


class ConductorHarness:
    def __init__(self, review_url: str, actors: dict):
        self.review_url = review_url
        self.actors = actors
        self.harness_flags: list[dict] = []
        self.aiuditor_calls = 0
        self._request_ids: dict[str, str] = {}
        self.posted_request_ids: list[str] = []

    def _body_digest(self, body_text: str) -> str:
        canonical = json.dumps(
            {"messages": [{"role": "user", "content": body_text}]},
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
        return hashlib.sha256(canonical).hexdigest()

    def _request_id_for_body(self, digest: str) -> str:
        stored = self._request_ids.get(digest)
        if stored is None:
            stored = str(uuid.uuid4())
            self._request_ids[digest] = stored
        return stored

    def _post_review(self, body_text: str) -> dict:
        digest = self._body_digest(body_text)
        request_id = self._request_id_for_body(digest)
        self.posted_request_ids.append(request_id)
        env = envelope(body_text, self.actors)
        wire = {
            "request_id": request_id,
            "event": "review",
            "purpose": "renter",
            "request": env["request"],
            "routing": env["routing"],
            "candidates": env["candidates"],
        }
        raw = json.dumps(wire).encode()
        request = urllib.request.Request(
            self.review_url,
            data=raw,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "X-Internal-Token": self.actors["conductor_service_token"],
                "X-Tenant-ID": self.actors["tenant_id"],
            },
        )
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.loads(response.read().decode())

    def content_review(self, body_text: str) -> dict:
        self.aiuditor_calls += 1
        verdict = self._post_review(body_text)
        flags = verdict.get("flags") or []
        self.harness_flags.extend(flags)
        return verdict

    def repeated_content_reviews(self, body_text: str, count: int) -> dict:
        last: dict[str, Any] = {}
        for _ in range(count):
            last = self.content_review(body_text)
        return last


def run_case(case: dict, stack: SyntheticStack, review_url: str) -> None:
    harness = ConductorHarness(review_url, stack.actors)
    model_before = stack.model.calls
    policy_before = stack.policy_review_calls
    verdict = harness.repeated_content_reviews(
        case["body_text"],
        case.get("content_review_calls", 1),
    )
    expect = case["expect"]

    if verdict.get("action") != expect["action"]:
        raise AssertionError(
            f"{case['id']}: action {verdict.get('action')!r} != {expect['action']!r}"
        )

    model_calls = stack.model.calls - model_before
    if model_calls != expect["model_calls"]:
        raise AssertionError(f"{case['id']}: model_calls {model_calls} != {expect['model_calls']}")

    expected_aiuditor = expect.get(
        "aiuditor_calls",
        case.get("content_review_calls", 1),
    )
    if harness.aiuditor_calls != expected_aiuditor:
        raise AssertionError(
            f"{case['id']}: aiuditor_calls {harness.aiuditor_calls} != {expected_aiuditor}"
        )
    if stack.policy_review_calls - policy_before != expected_aiuditor:
        raise AssertionError(f"{case['id']}: policy review calls mismatch")

    expected_flags = set(expect.get("harness_flag_categories") or [])
    actual_flags = {flag["category"] for flag in harness.harness_flags}
    if expected_flags != actual_flags:
        raise AssertionError(f"{case['id']}: harness flags {actual_flags} != {expected_flags}")

    flag_rules = expect.get("harness_flag_rules") or []
    if flag_rules:
        env = envelope(case["body_text"], stack.actors)
        scope_key = stack._review_scope_key(
            {"request": env["request"], "routing": env["routing"]},
            env["request"]["body"],
        )
        for spec in flag_rules:
            category = spec["category"]
            rule_id = spec["rule_id"]
            expected_id = deterministic_flag_id(
                scope_key=scope_key,
                category=category,
                rule_id=rule_id,
            )
            matches = [flag for flag in harness.harness_flags if flag["category"] == category]
            if not matches:
                raise AssertionError(f"{case['id']}: missing harness flag for {category}")
            if matches[0]["flag_id"] != expected_id:
                raise AssertionError(
                    f"{case['id']}: flag_id for {category}/{rule_id} does not match scope key"
                )

    if expect.get("stable_request_id", False):
        if len(set(harness.posted_request_ids)) != 1:
            raise AssertionError(f"{case['id']}: expected one stable request_id per body")

    if expect.get("stable_flag_ids", False):
        stable: dict[str, str] = {}
        for flag in harness.harness_flags:
            category = flag["category"]
            flag_id = flag.get("flag_id")
            if not flag_id:
                raise AssertionError(f"{case['id']}: flag missing flag_id")
            previous = stable.get(category)
            if previous is not None and previous != flag_id:
                raise AssertionError(f"{case['id']}: flag_id changed for {category}")
            stable[category] = flag_id

    if expect.get("rules_only_event"):
        if not stack.rules_only_events:
            raise AssertionError(f"{case['id']}: expected rules_only event")
        for event in stack.rules_only_events:
            validate_rules_only_payload(event)
        outcome = expect.get("rules_only_outcome")
        if outcome and stack.rules_only_events[-1]["outcome"] != outcome:
            raise AssertionError(f"{case['id']}: rules_only outcome mismatch")
    elif stack.rules_only_events:
        raise AssertionError(f"{case['id']}: unexpected rules_only events")
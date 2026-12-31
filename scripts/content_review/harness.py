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
        self.verdict_flag_sets: list[list[dict]] = []
        self.verdict_actions: list[str] = []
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
        flags = list(verdict.get("flags") or [])
        self.verdict_flag_sets.append(flags)
        action = verdict.get("action")
        if not isinstance(action, str):
            raise AssertionError(f"content review response missing action: {verdict!r}")
        self.verdict_actions.append(action)
        return verdict

    def repeated_content_reviews(self, body_text: str, count: int) -> dict:
        last: dict[str, Any] = {}
        for _ in range(count):
            last = self.content_review(body_text)
        return last


def _assert_actions_on_each_response(
    case_id: str,
    *,
    actions: list[str],
    expected_action: str,
) -> None:
    if not actions:
        raise AssertionError(f"{case_id}: no content review response actions recorded")
    for index, action in enumerate(actions, start=1):
        if action != expected_action:
            raise AssertionError(
                f"{case_id}: response {index} action {action!r} != {expected_action!r}"
            )


def _assert_flags_on_each_response(
    case_id: str,
    *,
    flag_sets: list[list[dict]],
    expected_categories: set[str],
    flag_rules: list[dict],
    scope_key: str | None,
) -> None:
    if not flag_sets:
        raise AssertionError(f"{case_id}: no content review responses recorded")
    for index, flags in enumerate(flag_sets, start=1):
        actual = {flag["category"] for flag in flags}
        if actual != expected_categories:
            raise AssertionError(
                f"{case_id}: response {index} flag categories {actual} != {expected_categories}"
            )
        if not flag_rules or scope_key is None:
            continue
        for spec in flag_rules:
            category = spec["category"]
            rule_id = spec["rule_id"]
            expected_id = deterministic_flag_id(
                scope_key=scope_key,
                category=category,
                rule_id=rule_id,
            )
            matches = [flag for flag in flags if flag["category"] == category]
            if not matches:
                raise AssertionError(f"{case_id}: response {index} missing flag for {category}")
            if matches[0]["flag_id"] != expected_id:
                raise AssertionError(
                    f"{case_id}: response {index} flag_id for {category}/{rule_id} mismatch"
                )


def _assert_rules_only_outcome_on_each_event(
    case_id: str,
    *,
    events: list[dict],
    expected_outcome: str,
) -> None:
    for index, event in enumerate(events, start=1):
        actual = event.get("outcome")
        if actual != expected_outcome:
            raise AssertionError(
                f"{case_id}: rules_only event {index} outcome {actual!r} != {expected_outcome!r}"
            )


def _assert_stable_flag_ids(case_id: str, flag_sets: list[list[dict]]) -> None:
    for index, flags in enumerate(flag_sets, start=1):
        for flag in flags:
            if not flag.get("flag_id"):
                raise AssertionError(f"{case_id}: response {index} flag missing flag_id")
    by_category: dict[str, set[str]] = {}
    for flags in flag_sets:
        for flag in flags:
            by_category.setdefault(flag["category"], set()).add(flag["flag_id"])
    for category, ids in by_category.items():
        if len(ids) > 1:
            raise AssertionError(f"{case_id}: flag_id changed for {category} across responses")


def run_case(case: dict, stack: SyntheticStack, review_url: str) -> None:
    harness = ConductorHarness(review_url, stack.actors)
    model_before = stack.model.calls
    policy_before = stack.policy_review_calls
    call_count = case.get("content_review_calls", 1)
    harness.repeated_content_reviews(case["body_text"], call_count)
    expect = case["expect"]

    _assert_actions_on_each_response(
        case["id"],
        actions=harness.verdict_actions,
        expected_action=expect["action"],
    )

    model_calls = stack.model.calls - model_before
    if model_calls != expect["model_calls"]:
        raise AssertionError(f"{case['id']}: model_calls {model_calls} != {expect['model_calls']}")

    expected_aiuditor = expect.get("aiuditor_calls", call_count)
    if harness.aiuditor_calls != expected_aiuditor:
        raise AssertionError(
            f"{case['id']}: aiuditor_calls {harness.aiuditor_calls} != {expected_aiuditor}"
        )
    if stack.policy_review_calls - policy_before != expected_aiuditor:
        raise AssertionError(f"{case['id']}: policy review calls mismatch")

    expected_categories = set(expect.get("harness_flag_categories") or [])
    flag_rules = expect.get("harness_flag_rules") or []
    scope_key = None
    if flag_rules or expected_categories:
        env = envelope(case["body_text"], stack.actors)
        scope_key = stack._review_scope_key(
            {"request": env["request"], "routing": env["routing"]},
            env["request"]["body"],
        )
    _assert_flags_on_each_response(
        case["id"],
        flag_sets=harness.verdict_flag_sets,
        expected_categories=expected_categories,
        flag_rules=flag_rules,
        scope_key=scope_key,
    )

    if expect.get("stable_request_id", False):
        if len(set(harness.posted_request_ids)) != 1:
            raise AssertionError(f"{case['id']}: expected one stable request_id per body")

    if expect.get("stable_flag_ids", False):
        _assert_stable_flag_ids(case["id"], harness.verdict_flag_sets)

    if expect.get("rules_only_event"):
        if not stack.rules_only_events:
            raise AssertionError(f"{case['id']}: expected rules_only event")
        for event in stack.rules_only_events:
            validate_rules_only_payload(event)
        outcome = expect.get("rules_only_outcome")
        if outcome:
            _assert_rules_only_outcome_on_each_event(
                case["id"],
                events=stack.rules_only_events,
                expected_outcome=outcome,
            )
        if expected_aiuditor > 1 and len(stack.rules_only_events) != expected_aiuditor:
            raise AssertionError(f"{case['id']}: expected rules_only event per review call")
    elif stack.rules_only_events:
        raise AssertionError(f"{case['id']}: unexpected rules_only events")
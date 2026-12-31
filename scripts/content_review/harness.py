"""Simulates post-Conductor#156 harness: one content review per body, forward flags."""
from __future__ import annotations

import json
import urllib.request
from typing import Any

from scripts.content_review.stack import SyntheticStack, envelope


class ConductorHarness:
    """Calls AIuditor over HTTP with a stable body digest cache."""

    def __init__(self, review_url: str, actors: dict):
        self.review_url = review_url
        self.actors = actors
        self._body_verdicts: dict[str, dict[str, Any]] = {}
        self.harness_flags: list[dict] = []
        self.aiuditor_calls = 0

    def _body_digest(self, body_text: str) -> str:
        body = {"messages": [{"role": "user", "content": body_text}]}
        return json.dumps(body, sort_keys=True, separators=(",", ":"))

    def _post_review(self, body_text: str) -> dict:
        selected = self.actors["selected_model"]
        env = envelope(body_text, self.actors)
        wire = {
            "request_id": "00000000-0000-4000-8000-000000000001",
            "event": "review",
            "purpose": "renter",
            "request": env["request"],
            "routing": {
                **env["routing"],
                "provider": selected["provider"],
            },
            "candidates": env["metadata"],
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
        digest = self._body_digest(body_text)
        if digest not in self._body_verdicts:
            self.aiuditor_calls += 1
            self._body_verdicts[digest] = self._post_review(body_text)
        verdict = self._body_verdicts[digest]
        flags = verdict.get("flags") or []
        self.harness_flags.extend(flags)
        return verdict

    def repeated_content_reviews(self, body_text: str, count: int) -> dict:
        last = {}
        for _ in range(count):
            last = self.content_review(body_text)
        return last


def run_case(case: dict, stack: SyntheticStack, review_url: str) -> None:
    harness = ConductorHarness(review_url, stack.actors)
    model_before = stack.model.calls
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
    expected_flags = set(expect.get("harness_flag_categories") or [])
    actual_flags = {flag["category"] for flag in harness.harness_flags}
    if expected_flags != actual_flags:
        raise AssertionError(f"{case['id']}: harness flags {actual_flags} != {expected_flags}")
    if expect.get("rules_only_event"):
        if not stack.rules_only_events:
            raise AssertionError(f"{case['id']}: expected rules_only event")
    elif stack.rules_only_events:
        raise AssertionError(f"{case['id']}: unexpected rules_only events")
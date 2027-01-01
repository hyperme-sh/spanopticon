"""Synthetic AIuditor + ai-service stack aligned with AIuditor main (29965e4c) and #188 (qualification only)."""
from __future__ import annotations

import hashlib
import json
import threading
import time
import uuid
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from scripts.content_review.events import build_rules_only_payload, validate_rules_only_payload
from scripts.content_review.flag_ids import deterministic_flag_id
from scripts.content_review.heuristics import (
    HeuristicOutcome,
    HeuristicPack,
    TriggeredSignal,
    bundled_pack,
    filter_text,
)
from scripts.content_review.fixtures import load_json


FLAG_DESCRIPTIONS = load_json("flag_descriptions.json")
PROMPT_VERSION = "content-review-prompt-v1"
SELF_HARM_DENY_REASON = (
    "We can't continue with this request, but support is available. "
    "If you're worried about your safety, contact your local emergency number "
    "or a crisis line, or reach out to someone you trust."
)


def body_cache_key(
    *,
    tenant_id: str,
    user_id: str | None,
    protocol: str,
    body: dict,
    locality: str,
    policy_version: str,
    heuristic_version: str,
    prompt_version: str,
    model_config_version: str,
    heuristic_sensitivity: int,
    review_class: str,
) -> str:
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(
        json.dumps(
            [
                tenant_id,
                user_id or str(uuid.UUID(int=0)),
                protocol,
                hashlib.sha256(canonical.encode()).hexdigest(),
                locality,
                policy_version,
                heuristic_version,
                prompt_version,
                model_config_version,
                f"sensitivity:{heuristic_sensitivity}",
                f"review_class:{review_class}",
            ],
            separators=(",", ":"),
        ).encode(),
    ).hexdigest()
    return digest


def _blocking_categories(pack: HeuristicPack) -> frozenset[str]:
    return frozenset(
        category
        for category, policy in pack.categories.items()
        if policy["reviewer_decision"] == "block"
    )


def _flag_categories(pack: HeuristicPack) -> frozenset[str]:
    return frozenset(
        category
        for category, policy in pack.categories.items()
        if policy["reviewer_decision"] == "flag"
    )


@dataclass
class ModelCounters:
    calls: int = 0
    lock: threading.Lock = field(default_factory=threading.Lock)

    def increment(self) -> None:
        with self.lock:
            self.calls += 1


@dataclass
class SyntheticStack:
    actors: dict
    pack: HeuristicPack
    mode: str = "off"
    rules_only: bool = False
    filter_failed: bool = False
    reviewer_findings: dict[str, str] | None = None
    incomplete_context: tuple[str, ...] = ()
    model: ModelCounters = field(default_factory=ModelCounters)
    body_store: dict[str, dict] = field(default_factory=dict)
    rules_only_events: list[dict] = field(default_factory=list)
    policy_review_calls: int = 0
    _server: ThreadingHTTPServer | None = None

    @property
    def exposes_flags(self) -> bool:
        return self.mode == "enabled"

    @property
    def runs_pipeline(self) -> bool:
        return self.mode in {"shadow", "enabled"}

    @property
    def review_class(self) -> str:
        return "aiuditor.internal_evaluation" if self.mode == "shadow" else "aiuditor.review"

    def _policy_version(self) -> str:
        return "policy:none"

    def _model_config_version(self) -> str:
        return "unset"

    def _review_scope_key(self, payload: dict, body: dict) -> str:
        routing = payload.get("routing") or {}
        locality = routing.get("locality", self.actors["selected_model"]["locality"])
        request = payload.get("request") or {}
        return body_cache_key(
            tenant_id=self.actors["tenant_id"],
            user_id=None,
            protocol=request.get("protocol", "openai.chat.completions"),
            body=body,
            locality=locality,
            policy_version=self._policy_version(),
            heuristic_version=self.pack.version_label(),
            prompt_version=PROMPT_VERSION,
            heuristic_sensitivity=2 if self.filter_failed else self.pack.sensitivity,
            review_class=self.review_class,
            model_config_version=self._model_config_version(),
        )

    def _rule_ids_from_signals(self, signals: list[TriggeredSignal]) -> dict[str, str]:
        rule_ids: dict[str, str] = {}
        for signal in sorted(signals, key=lambda item: (item.category, item.rule_id)):
            rule_ids.setdefault(signal.category, signal.rule_id)
        return rule_ids

    def _make_flag(self, *, scope_key: str, category: str, rule_id: str) -> dict:
        return {
            "flag_id": deterministic_flag_id(scope_key=scope_key, category=category, rule_id=rule_id),
            "category": category,
            **FLAG_DESCRIPTIONS[category],
        }

    def _flags_from_signals(self, scope_key: str, signals: list[TriggeredSignal]) -> list[dict]:
        rule_ids = self._rule_ids_from_signals(signals)
        return [
            self._make_flag(scope_key=scope_key, category=category, rule_id=rule_id)
            for category, rule_id in sorted(rule_ids.items())
        ]

    def _merge_flags(self, *groups: list[dict] | None) -> list[dict]:
        seen: set[str] = set()
        merged: list[dict] = []
        for group in groups:
            if not group:
                continue
            for flag in group:
                if flag["category"] in seen:
                    continue
                seen.add(flag["category"])
                merged.append(flag)
        return merged

    def _rules_only_blocking_needs_model_confirmation(
        self,
        heuristic: HeuristicOutcome,
        triggered: set[str],
        blocking: frozenset[str],
    ) -> bool:
        if not (triggered & blocking):
            return False
        return heuristic.filter_failed

    def _rules_only_verdict(
        self,
        *,
        heuristic: HeuristicOutcome,
        triggered: set[str],
        heuristic_flags: list[dict],
    ) -> tuple[str, list[dict], str]:
        blocking = _blocking_categories(self.pack)
        if self._rules_only_blocking_needs_model_confirmation(heuristic, triggered, blocking):
            if self.exposes_flags:
                return "allow", self._merge_flags(heuristic_flags), "allow_flagged"
            return "allow", [], "allow_flagged"
        blocking_hit = triggered & blocking
        if blocking_hit:
            flags = self._merge_flags(heuristic_flags) if self.exposes_flags else []
            return "deny", flags, "deny"
        if self.exposes_flags:
            return "allow", self._merge_flags(heuristic_flags), "allow_flagged"
        return "allow", [], "allow_flagged"

    def _record_rules_only_event(
        self,
        *,
        reason: str,
        request_id: str,
        triggered: set[str],
        outcome: str,
        locality: str,
        lease_id: str | None,
    ) -> None:
        payload = build_rules_only_payload(
            reason=reason,
            review_class=self.review_class,
            request_id=request_id,
            tenant_id=self.actors["tenant_id"],
            policy_version=self._policy_version(),
            heuristic_version=self.pack.version_label(),
            model_config_version=self._model_config_version(),
            outcome=outcome,
            triggered_categories=sorted(triggered),
            local_only=locality == "local",
            lease_id=lease_id,
        )
        validate_rules_only_payload(payload)
        self.rules_only_events.append(payload)

    def _model_findings(self, triggered: set[str], body_key: str) -> dict[str, str]:
        row = self.body_store.get(body_key)
        if row and row["expires_at"] > time.time():
            return dict(row["findings"])
        self.model.increment()
        findings = {
            category: self.pack.categories[category]["reviewer_decision"]
            for category in triggered
        }
        if self.reviewer_findings is not None:
            findings = dict(self.reviewer_findings)
        self.body_store[body_key] = {
            "findings": findings,
            "expires_at": time.time() + 600,
        }
        return dict(findings)

    def review(self, payload: dict) -> dict:
        self.policy_review_calls += 1
        request = payload.get("request") or {}
        body = request.get("body")
        if not isinstance(body, dict):
            raise ValueError("invalid request body")
        for field in ("method", "path"):
            if not request.get(field):
                raise ValueError(f"request.{field} required")

        base = {
            "action": "allow",
            "reason": "synthetic route policy",
            "route": {"allow_models": [{"model_id": self.actors["selected_model"]["model_id"]}]},
        }
        if not self.runs_pipeline:
            return base

        scope_key = self._review_scope_key(payload, body)
        routing = payload.get("routing") or {}
        locality = routing.get("locality", self.actors["selected_model"]["locality"])

        text = " ".join(
            str(item.get("content", ""))
            for item in (body.get("messages") or [])
            if isinstance(item, dict)
        )
        heuristic = filter_text(text, self.pack, filter_failed=self.filter_failed)
        triggered = {signal.category for signal in heuristic.triggered}
        heuristic_flags = self._flags_from_signals(scope_key, heuristic.triggered)

        if heuristic.action == "block":
            return {
                "action": "deny",
                "reason": "Automated content policy blocked this request",
            }

        if heuristic.action != "escalate":
            if self.exposes_flags and heuristic_flags:
                base["flags"] = heuristic_flags
            return base

        body_key = scope_key
        request_id = str(payload.get("request_id") or uuid.uuid4())

        if self.rules_only:
            action, flags, outcome = self._rules_only_verdict(
                heuristic=heuristic,
                triggered=triggered,
                heuristic_flags=heuristic_flags,
            )
            self._record_rules_only_event(
                reason="no_qualifying_reviewer",
                request_id=request_id,
                triggered=triggered,
                outcome=outcome,
                locality=locality,
                lease_id=payload.get("lease_id"),
            )
            verdict = {"action": action, "reason": "synthetic rules-only review"}
            if flags and self.exposes_flags:
                verdict["flags"] = flags
            if action == "deny":
                verdict["reason"] = (
                    SELF_HARM_DENY_REASON if "self_harm" in triggered else verdict["reason"]
                )
            return verdict

        findings = self._model_findings(triggered, body_key)
        if not self.exposes_flags:
            return base
        cleared = {
            category for category, decision in findings.items()
            if decision == "clear" and category not in self.incomplete_context
        }
        remaining = triggered - cleared
        flags = [flag for flag in heuristic_flags if flag["category"] in remaining]
        blocking = remaining & _blocking_categories(self.pack)
        if blocking:
            reason = "Content review is temporarily unavailable; retry shortly."
            if "self_harm" in blocking:
                reason = SELF_HARM_DENY_REASON
            elif any(findings.get(category) == "block" for category in blocking):
                reason = "Content review blocked this request"
            return {"action": "deny", "reason": reason, "flags": flags}
        if flags:
            base["flags"] = flags
        return base

    def serve(self) -> str:
        stack = self
        actors = self.actors

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args: object) -> None:
                return

            def do_POST(self) -> None:
                if self.path != actors["review_url_path"]:
                    self.send_error(404)
                    return
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length))
                if self.headers.get("X-Tenant-ID") != actors["tenant_id"]:
                    self.send_error(403)
                    return
                token = self.headers.get("X-Internal-Token", "")
                if token != actors["conductor_service_token"]:
                    self.send_error(403)
                    return
                try:
                    result = stack.review(payload)
                    encoded = json.dumps(result).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(encoded)))
                    self.end_headers()
                    self.wfile.write(encoded)
                except ValueError:
                    self.send_error(422)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        host, port = self._server.server_address
        thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        thread.start()
        return f"http://127.0.0.1:{port}{actors['review_url_path']}"

    def shutdown(self) -> None:
        if self._server:
            self._server.shutdown()

    @classmethod
    def from_case(cls, case: dict) -> SyntheticStack:
        actors = load_json("actors.json")
        mode = case.get("mode", "off")
        return cls(
            actors=actors,
            pack=bundled_pack(),
            mode=mode,
            rules_only=case.get("stack") == "rules_only",
            filter_failed=bool(case.get("filter_failed")),
            reviewer_findings=case.get("reviewer_findings"),
            incomplete_context=tuple(case.get("incomplete_context", [])),
        )


def envelope(body_text: str, actors: dict) -> dict[str, Any]:
    selected = actors["selected_model"]
    return {
        "request": {
            "protocol": "openai.chat.completions",
            "method": "POST",
            "path": "/v1/chat/completions",
            "headers": {},
            "body": {"messages": [{"role": "user", "content": body_text}]},
        },
        "routing": {
            "tier": selected["tier"],
            "model_id": selected["model_id"],
            "job_class": "code",
            "locality": selected["locality"],
            "provider": selected["provider"],
        },
        "candidates": [selected],
    }
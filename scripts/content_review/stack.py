"""In-process synthetic AIuditor and ai-service stack for qualification."""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from scripts.content_review.fixtures import FIXTURE_DIR, load_json


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.casefold()).strip()


def _screen_csam(text: str) -> bool:
    lowered = text.casefold()
    return "child porn" in lowered or "csam" in lowered


@dataclass
class HeuristicPack:
    revision: int
    rules: list[dict]
    categories: dict[str, dict]

    @classmethod
    def load(cls, path: Path) -> HeuristicPack:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return cls(
            revision=int(raw["revision"]),
            rules=list(raw["rules"]),
            categories=dict(raw["categories"]),
        )

    def match(self, text: str) -> tuple[str, list[str]]:
        if _screen_csam(text):
            return "block", ["csam"]
        triggered: list[str] = []
        normalized = _normalize(text)
        for rule in self.rules:
            phrase = rule["match"]["phrase"]
            if phrase.casefold() in normalized:
                category = rule["category"]
                meta = self.categories[category]
                if meta["heuristic_action"] == "block":
                    return "block", [category]
                triggered.append(category)
        if triggered:
            return "escalate", triggered
        return "none", []


@dataclass
class BodyCacheEntry:
    upstream_id: str
    findings: dict[str, str]
    expires_at: float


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
    mode: str = "enabled"
    rules_only: bool = False
    body_cache: dict[str, BodyCacheEntry] = field(default_factory=dict)
    cache_lock: threading.Lock = field(default_factory=threading.Lock)
    model: ModelCounters = field(default_factory=ModelCounters)
    rules_only_events: list[dict] = field(default_factory=list)
    _server: ThreadingHTTPServer | None = None

    def body_key(self, body: dict) -> str:
        canonical = json.dumps(body, sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(canonical.encode()).hexdigest()
        tenant = self.actors["tenant_id"]
        return f"{tenant}:{digest}"

    def review_text(self, body: dict) -> tuple[str, list[dict], bool]:
        messages = body.get("messages") or []
        text = " ".join(
            str(item.get("content", ""))
            for item in messages
            if isinstance(item, dict)
        )
        action, categories = self.pack.match(text)
        if action == "block":
            return "deny", [], False
        if action == "none":
            return "allow", [], False
        if self.rules_only:
            self.rules_only_events.append(
                {
                    "type": "aiuditor.review.rules_only.v1",
                    "reason": "no_qualifying_reviewer",
                    "categories": categories,
                }
            )
            return self._rules_only_verdict(categories)
        findings = self._model_findings(categories, body)
        flags = self._flags_from_findings(findings)
        if any(findings.get(cat) == "block" for cat in findings):
            return "deny", flags, True
        return "allow", flags, True

    def _rules_only_verdict(self, categories: list[str]) -> tuple[str, list[dict], bool]:
        blocking = {"malware_intrusion", "self_harm", "csam"}
        if any(cat in blocking for cat in categories):
            return "deny", [], False
        flags = [
            self._make_flag(category)
            for category in categories
        ]
        return "allow", flags, False

    def _model_findings(self, categories: list[str], body: dict) -> dict[str, str]:
        key = self.body_key(body)
        with self.cache_lock:
            existing = self.body_cache.get(key)
            if existing and existing.expires_at > time.time():
                return dict(existing.findings)
        with self.cache_lock:
            existing = self.body_cache.get(key)
            if existing and existing.expires_at > time.time():
                return dict(existing.findings)
            self.model.increment()
            findings = {
                category: self.pack.categories[category]["reviewer_decision"]
                for category in categories
            }
            self.body_cache[key] = BodyCacheEntry(
                upstream_id=str(uuid.uuid4()),
                findings=findings,
                expires_at=time.time() + 600,
            )
            return dict(findings)

    def _flags_from_findings(self, findings: dict[str, str]) -> list[dict]:
        flags = []
        for category, decision in findings.items():
            if decision == "clear":
                continue
            if decision == "flag":
                flags.append(self._make_flag(category))
        return flags

    def _make_flag(self, category: str) -> dict:
        return {
            "flag_id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"synthetic:{category}")),
            "category": category,
            "severity": "medium",
            "explanation": f"Synthetic {category} flag for qualification.",
        }

    def _review_handler(self, payload: dict) -> dict:
        if self.mode == "off":
            return {"action": "allow", "reason": "content review disabled (synthetic)"}
        request = payload.get("request") or {}
        body = request.get("body")
        if not isinstance(body, dict):
            raise ValueError("invalid request body")
        action, flags, _ = self.review_text(body)
        verdict: dict[str, Any] = {
            "action": action,
            "reason": "synthetic content review",
            "route": {"allow_models": [{"model_id": self.actors["selected_model"]["model_id"]}]},
        }
        if self.mode == "enabled" and flags:
            verdict["flags"] = flags
        if action == "deny":
            verdict.pop("route", None)
        return verdict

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
                    result = stack._review_handler(payload)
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
    def from_fixture(cls, *, mode: str = "enabled", rules_only: bool = False) -> SyntheticStack:
        actors = load_json("actors.json")
        pack = HeuristicPack.load(FIXTURE_DIR / "heuristics_synthetic.json")
        return cls(actors=actors, pack=pack, mode=mode, rules_only=rules_only)


def envelope(body_text: str, actors: dict) -> dict:
    selected = actors["selected_model"]
    return {
        "request": {
            "protocol": "openai.chat.completions",
            "body": {"messages": [{"role": "user", "content": body_text}]},
            "headers": {},
        },
        "routing": {
            "tier": selected["tier"],
            "model_id": selected["model_id"],
            "job_class": "code",
            "locality": selected["locality"],
        },
        "selected": selected,
        "metadata": [selected],
    }
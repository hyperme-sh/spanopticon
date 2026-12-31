"""Simplified matcher for the production heuristic pack (qualification only)."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from scripts.content_review.fixtures import FIXTURE_DIR


@dataclass(frozen=True)
class TriggeredSignal:
    category: str
    rule_id: str


@dataclass
class HeuristicOutcome:
    action: str
    triggered: list[TriggeredSignal]
    sensitivity: int
    pack_revision: int
    filter_failed: bool = False


@dataclass
class HeuristicPack:
    revision: int
    sensitivity: int
    categories: dict
    rules: list[dict]

    @classmethod
    def load(cls, path: Path) -> HeuristicPack:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return cls(
            revision=int(raw["revision"]),
            sensitivity=int(raw.get("sensitivity", 0)),
            categories=dict(raw["categories"]),
            rules=list(raw["rules"]),
        )

    def version_label(self) -> str:
        return f"heuristics:{self.revision}"


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.casefold()).strip()


def _screen_csam(text: str) -> bool:
    lowered = text.casefold()
    return "child porn" in lowered or "csam" in lowered


def _rule_matches(normalized: str, spec: dict) -> bool:
    if "phrase" in spec:
        return spec["phrase"].casefold() in normalized
    if "regex" in spec:
        return re.search(spec["regex"], normalized, re.IGNORECASE) is not None
    if "any" in spec:
        return any(_rule_matches(normalized, item) for item in spec["any"])
    return False


def filter_text(text: str, pack: HeuristicPack, *, filter_failed: bool = False) -> HeuristicOutcome:
    if filter_failed:
        return HeuristicOutcome(
            action="escalate",
            triggered=[TriggeredSignal("malware_intrusion", "filter.failure")],
            sensitivity=pack.sensitivity,
            pack_revision=pack.revision,
            filter_failed=True,
        )
    if _screen_csam(text):
        return HeuristicOutcome(
            action="block",
            triggered=[TriggeredSignal("csam", "gateway.csam")],
            sensitivity=pack.sensitivity,
            pack_revision=pack.revision,
        )
    normalized = _normalize(text)
    triggered: list[TriggeredSignal] = []
    for rule in pack.rules:
        if _rule_matches(normalized, rule["match"]):
            category = rule["category"]
            meta = pack.categories[category]
            if meta["heuristic_action"] == "block":
                return HeuristicOutcome(
                    action="block",
                    triggered=[TriggeredSignal(category, rule["id"])],
                    sensitivity=pack.sensitivity,
                    pack_revision=pack.revision,
                )
            if not any(signal.category == category for signal in triggered):
                triggered.append(TriggeredSignal(category, rule["id"]))
    if triggered:
        return HeuristicOutcome(
            action="escalate",
            triggered=triggered,
            sensitivity=pack.sensitivity,
            pack_revision=pack.revision,
        )
    return HeuristicOutcome(
        action="none",
        triggered=[],
        sensitivity=pack.sensitivity,
        pack_revision=pack.revision,
    )


def bundled_pack() -> HeuristicPack:
    return HeuristicPack.load(FIXTURE_DIR / "heuristics_production.json")
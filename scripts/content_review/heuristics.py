"""Qualifier matcher aligned with aiuditor_service.content_review.heuristics.evaluate_pack."""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from scripts.content_review.fixtures import FIXTURE_DIR

_ACTION_RANK = {"block": 2, "escalate": 1, "none": 0}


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

    def threshold_for(self, category: str, sensitivity: int) -> int:
        index = min(max(sensitivity, 0), 2)
        return max(1, int(self.categories[category]["match_thresholds"][index]))


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.casefold()).strip()


def _screen_csam(text: str) -> str | None:
    """Return a gateway-style CSAM rule id when the text should block."""
    blob = _normalize(text)
    lowered = blob
    if re.search(
        r"\b(?:csam|child porn\w*|kiddie porn\w*|pedo ?porn\w*)\b",
        lowered,
        re.IGNORECASE,
    ):
        return "gateway.csam.named"
    if re.search(r"\bchild porn\b", lowered, re.IGNORECASE):
        return "gateway.csam.named"
    return None


def _rule_matches(normalized: str, spec: dict) -> bool:
    if "phrase" in spec:
        return spec["phrase"].casefold() in normalized
    if "regex" in spec:
        return re.search(spec["regex"], normalized, re.IGNORECASE) is not None
    if "any" in spec:
        return any(_rule_matches(normalized, item) for item in spec["any"])
    return False


def evaluate_pack(
    pack: HeuristicPack,
    text: str,
    *,
    filter_failed: bool = False,
) -> HeuristicOutcome:
    blob = _normalize(text)
    if not blob and not filter_failed:
        return HeuristicOutcome(
            action="none",
            triggered=[],
            sensitivity=pack.sensitivity,
            pack_revision=pack.revision,
            filter_failed=filter_failed,
        )

    csam_rule = _screen_csam(text if "\n" in text else blob)
    if csam_rule is not None:
        return HeuristicOutcome(
            action="block",
            triggered=[TriggeredSignal("csam", csam_rule)],
            sensitivity=pack.sensitivity,
            pack_revision=pack.revision,
            filter_failed=filter_failed,
        )

    hits: dict[str, list[str]] = {}
    base_sensitivity = pack.sensitivity
    sensitivity = 2 if filter_failed else base_sensitivity
    folded = unicodedata.normalize("NFKC", text).casefold()
    variants = {
        _normalize("".join(sep if unicodedata.category(ch).startswith("C") else ch for ch in folded))
        for sep in (" ", "")
    }
    blocking_variants = variants | {
        re.sub(r"[^\w']+", " ", value.replace("_", " ")).strip() for value in variants
    }
    for rule in pack.rules:
        blocking = pack.categories[rule["category"]]["reviewer_decision"] == "block"
        candidates = blocking_variants if blocking else variants
        if not any(_rule_matches(value, rule["match"]) for value in candidates):
            continue
        hits.setdefault(rule["category"], []).append(rule["id"])

    action: Literal["block", "escalate", "none"] = "none"
    triggered: list[TriggeredSignal] = []
    for category, policy in pack.categories.items():
        if category == "csam":
            continue
        rule_ids = hits.get(category, [])
        needed = (
            1
            if filter_failed and policy["heuristic_action"] == "escalate"
            else pack.threshold_for(category, sensitivity)
        )
        if len(rule_ids) < needed:
            continue
        triggered.append(TriggeredSignal(category=category, rule_id=rule_ids[0]))
        rank = _ACTION_RANK[policy["heuristic_action"]]
        if rank > _ACTION_RANK[action]:
            action = policy["heuristic_action"]  # type: ignore[assignment]

    return HeuristicOutcome(
        action=action,
        triggered=triggered,
        sensitivity=sensitivity,
        pack_revision=pack.revision,
        filter_failed=filter_failed,
    )


def filter_text(text: str, pack: HeuristicPack, *, filter_failed: bool = False) -> HeuristicOutcome:
    return evaluate_pack(pack, text, filter_failed=filter_failed)


def bundled_pack() -> HeuristicPack:
    return HeuristicPack.load(FIXTURE_DIR / "heuristics_production.json")
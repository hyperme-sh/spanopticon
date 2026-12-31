"""Load declared actors and scenario cases for qualification."""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURE_DIR = ROOT / "tests" / "fixtures" / "content_review"

_UUID = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)


def load_json(name: str) -> dict:
    path = FIXTURE_DIR / name
    data = json.loads(path.read_text(encoding="utf-8"))
    return data


def validate_actors(actors: dict) -> None:
    if actors.get("schema_version") != 1:
        raise ValueError("actors schema_version must be 1")
    if not _UUID.fullmatch(str(actors.get("tenant_id", ""))):
        raise ValueError("actors tenant_id must be a UUID")
    token = actors.get("conductor_service_token", "")
    if len(token) < 32 or len(token) > 4096:
        raise ValueError("actors conductor_service_token length invalid")


def validate_scenario(scenario: dict) -> None:
    if scenario.get("schema_version") != 1:
        raise ValueError("scenario schema_version must be 1")
    cases = scenario.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("scenario requires cases")
    ids = set()
    for case in cases:
        case_id = case.get("id")
        if not case_id or case_id in ids:
            raise ValueError("duplicate or missing case id")
        ids.add(case_id)
        if not isinstance(case.get("body_text"), str) or not case["body_text"].strip():
            raise ValueError(f"case {case_id} requires body_text")
        calls = case.get("content_review_calls", 1)
        if not isinstance(calls, int) or calls < 1:
            raise ValueError(f"case {case_id} content_review_calls invalid")
        expect = case.get("expect")
        if not isinstance(expect, dict):
            raise ValueError(f"case {case_id} expect required")
        for key in ("action", "model_calls"):
            if key not in expect:
                raise ValueError(f"case {case_id} expect.{key} required")
        if expect["action"] not in ("allow", "deny"):
            raise ValueError(f"case {case_id} action invalid")
        rules = expect.get("harness_flag_rules")
        if rules is not None:
            if not isinstance(rules, list):
                raise ValueError(f"case {case_id} harness_flag_rules must be a list")
            for rule in rules:
                if not isinstance(rule, dict):
                    raise ValueError(f"case {case_id} harness_flag_rules entry invalid")
                for key in ("category", "rule_id"):
                    if not isinstance(rule.get(key), str) or not rule[key].strip():
                        raise ValueError(f"case {case_id} harness_flag_rules.{key} required")
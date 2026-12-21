"""Fixed external clock slots for Spanopticon-hosted scheduler lanes (see FyberLabs/infra REMOTE_LANES)."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

REPO = "hyperme-sh/spanopticon"
MAIN_REF = "refs/heads/main"
WINDOW = 900
ALL_HOURS = tuple(range(24))

LANES = {
    "spanopticon-nightly": (27, (5,)),
    "spanopticon-startup-nightly": (11, (6,)),
    "spanopticon-integration": (7, ALL_HOURS),
}


def lane_schedule(lane: str) -> tuple[int, tuple[int, ...]]:
    try:
        return LANES[lane]
    except KeyError as exc:
        raise ValueError("scheduler-lane-unknown") from exc


def slot_kind(lane: str) -> str:
    _, hours = lane_schedule(lane)
    if hours == ALL_HOURS:
        return "hourly"
    if len(hours) == 1:
        return "daily"
    return "sparse"


def slot_datetime(ts: float) -> datetime:
    return datetime.fromtimestamp(ts, timezone.utc)


def occurrence_id(lane: str, due: float) -> str:
    return lane + "-" + slot_datetime(due).strftime("%Y%m%dT%H%MZ")


def slot_timestamp(day, hour: int, minute: int) -> int:
    return int(datetime(day.year, day.month, day.day, hour, minute, tzinfo=timezone.utc).timestamp())


def current_due(lane: str, now: float) -> float:
    minute, hours = lane_schedule(lane)
    kind = slot_kind(lane)
    if kind == "hourly":
        due = now - now % 3600 + minute * 60
        if due > now:
            due -= 3600
        return due
    dt = slot_datetime(now)
    best = None
    for day_offset in range(3):
        day = (dt - timedelta(days=day_offset)).date()
        for hour in sorted(hours, reverse=True):
            candidate = slot_timestamp(day, hour, minute)
            if candidate <= now and (best is None or candidate > best):
                best = candidate
    if best is None:
        raise ValueError("slot-unavailable")
    return float(best)


def nightly_slot(env: dict, lane: str):
    occurrence = env.get("CI_SCHEDULER_OCCURRENCE") or ""
    match = re.fullmatch(rf"{re.escape(lane)}-([0-9]{{8}}T[0-9]{{4}}Z)", occurrence)
    if not match:
        return None
    try:
        slot = datetime.strptime(match[1], "%Y%m%dT%H%M%z")
    except ValueError:
        return None
    due = current_due(lane, slot.timestamp())
    return slot if due == slot.timestamp() else None
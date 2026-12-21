"""File or update GitHub issues when a VPN nightly lane fails on main."""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

LANE_MARKER_PREFIX = "ci-nightly-lane:"
_MARKER = re.compile(rf"<!--\s*{re.escape(LANE_MARKER_PREFIX)}(?P<lane>[-\w]+)\s*-->")


def lane_marker(lane: str) -> str:
    if not re.fullmatch(r"[-\w]+", lane):
        raise ValueError("lane refused")
    return f"<!-- {LANE_MARKER_PREFIX}{lane} -->"


def _api_request(
    method: str,
    url: str,
    token: str,
    payload: dict | None = None,
) -> dict | list | None:
    body = None if payload is None else json.dumps(payload).encode()
    request = urllib.request.Request(
        url,
        data=body,
        method=method,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            raw = response.read()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")
        raise RuntimeError(f"GitHub API {exc.code}: {detail}") from exc


def _search_issues(repo: str, token: str, *, lane: str, state: str) -> list[dict]:
    query = urllib.parse.quote(
        f'repo:{repo} is:issue is:{state} "{LANE_MARKER_PREFIX}{lane}"',
    )
    url = f"https://api.github.com/search/issues?q={query}&sort=updated&order=desc&per_page=5"
    result = _api_request("GET", url, token) or {}
    items = result.get("items", [])
    matched = []
    for item in items:
        body = item.get("body") or ""
        marker = _MARKER.search(body)
        if marker and marker.group("lane") == lane:
            matched.append(item)
    return matched


def run_url(env: dict) -> str:
    server = (env.get("GITHUB_SERVER_URL") or "https://github.com").rstrip("/")
    repository = env["GITHUB_REPOSITORY"]
    run_id = env["GITHUB_RUN_ID"]
    return f"{server}/{repository}/actions/runs/{run_id}"


def issue_body(lane: str, env: dict, closed_issue: dict | None) -> str:
    lines = [
        lane_marker(lane),
        f"Nightly lane `{lane}` failed.",
        "",
        f"- Run: {run_url(env)}",
        f"- Workflow: {env.get('GITHUB_WORKFLOW', '')}",
        f"- Job: {env.get('GITHUB_JOB', '')}",
    ]
    if closed_issue:
        number = closed_issue["number"]
        html = closed_issue.get("html_url", f"#{number}")
        lines.extend(["", f"Previously closed: {html}"])
    return "\n".join(lines)


def comment_body(lane: str, env: dict) -> str:
    return "\n".join([
        f"Another failure on nightly lane `{lane}`.",
        "",
        f"- Run: {run_url(env)}",
        f"- Job: {env.get('GITHUB_JOB', '')}",
    ])


def report(env: dict | None = None) -> int:
    environment = os.environ if env is None else env
    if environment.get("GITHUB_REPOSITORY") != "hyperme-sh/spanopticon":
        return 0
    lane = (environment.get("CI_SCHEDULER_LANE") or "").strip()
    if not lane:
        raise ValueError("CI_SCHEDULER_LANE required")
    token = environment.get("GITHUB_TOKEN") or ""
    if not token:
        raise ValueError("GITHUB_TOKEN required")
    repo = environment["GITHUB_REPOSITORY"]
    open_issues = _search_issues(repo, token, lane=lane, state="open")
    if open_issues:
        issue = open_issues[0]
        number = issue["number"]
        url = f"https://api.github.com/repos/{repo}/issues/{number}/comments"
        _api_request("POST", url, token, {"body": comment_body(lane, environment)})
        return 0
    closed_issues = _search_issues(repo, token, lane=lane, state="closed")
    closed = closed_issues[0] if closed_issues else None
    create_url = f"https://api.github.com/repos/{repo}/issues"
    _api_request(
        "POST",
        create_url,
        token,
        {
            "title": f"Nightly failure: {lane}",
            "body": issue_body(lane, environment, closed),
            "labels": ["nightly-failure"],
        },
    )
    return 0


def main() -> int:
    return report()


if __name__ == "__main__":
    raise SystemExit(main())
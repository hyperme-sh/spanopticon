"""Run the synthetic Conductor → AIuditor content review integration scenario."""
from __future__ import annotations

import argparse
import json
import sys

from scripts.content_review.fixtures import load_json, validate_actors, validate_scenario
from scripts.content_review.harness import run_case
from scripts.content_review.stack import SyntheticStack


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_known_args()
    actors = load_json("actors.json")
    scenario = load_json("scenario.json")
    validate_actors(actors)
    validate_scenario(scenario)
    results: dict[str, str] = {}
    for case in scenario["cases"]:
        rules_only = case.get("stack") == "rules_only"
        stack = SyntheticStack.from_fixture(mode="enabled", rules_only=rules_only)
        url = stack.serve()
        try:
            run_case(case, stack, url)
            results[case["id"]] = "ok"
        except AssertionError as exc:
            print(json.dumps({"status": "failed", "case": case["id"], "error": str(exc)}, sort_keys=True))
            return 1
        finally:
            stack.shutdown()
    print(json.dumps({"status": "passed", "cases": results}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
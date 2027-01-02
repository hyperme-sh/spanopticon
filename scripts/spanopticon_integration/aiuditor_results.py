"""Require a complete AIuditor PostgreSQL run with commit, rollback and refusal replay."""
from collections import Counter
from pathlib import Path
import sys
from xml.etree import ElementTree

MODULE = "test_content_review_outbox_postgres"
CASES = {
    "test_rules_only_owner_transaction[False]": "commit",
    "test_rules_only_owner_transaction[True]": "rollback",
    "test_refusal_batch_persists_and_restart": "refusal replay",
}


def verify(report: Path) -> None:
    cases = list(ElementTree.parse(report).iter("testcase"))
    passed = Counter()
    for case in cases:
        if any(case.find(tag) is not None for tag in ("skipped", "failure", "error")):
            raise ValueError("AIuditor PostgreSQL suite has unsuccessful cases")
        if case.get("classname", "").split(".")[-1] == MODULE:
            passed[case.get("name")] += 1
    for name, outcome in CASES.items():
        if passed[name] != 1:
            raise ValueError(f"Expected exactly one {outcome} case, found {passed[name]}")
    print(f"AIuditor PostgreSQL: {len(cases)} passed")
    for name, outcome in CASES.items():
        print(f"- {MODULE}::{name} ({outcome}): passed")


if __name__ == "__main__":
    verify(Path(sys.argv[1]))

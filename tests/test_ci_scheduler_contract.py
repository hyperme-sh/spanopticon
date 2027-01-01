"""Contract tests for VPN scheduler admission on Spanopticon."""
from datetime import datetime, timedelta, timezone
import unittest

from scripts.ci_scheduler import slots
from scripts.ci_scheduler.authorize import authorize
from scripts.startup_nightly.owner_transport import connect
from scripts.ci_scheduler.contract import LANE_WORKFLOW_KEYS, require_vpn_dispatch, scheduler_dispatch, workflow_ref
from scripts.ci_scheduler.startup_gate import ephemeral_admitted, require_startup_nightly


def vpn_env(lane: str) -> dict:
    due = slots.current_due(lane, datetime.now(timezone.utc).timestamp())
    slot = datetime.fromtimestamp(due, timezone.utc)
    workflow_key = LANE_WORKFLOW_KEYS[lane]
    return {
        "GITHUB_ACTIONS": "true",
        "GITHUB_EVENT_NAME": "workflow_dispatch",
        "GITHUB_REPOSITORY": slots.REPO,
        "GITHUB_REF": slots.MAIN_REF,
        "GITHUB_RUN_ATTEMPT": "1",
        "GITHUB_ACTOR": "scheduler",
        "GITHUB_TRIGGERING_ACTOR": "scheduler",
        "GITHUB_ACTOR_ID": "424242",
        "GITHUB_WORKFLOW_REF": workflow_ref(workflow_key),
        "CI_SCHEDULER_ENABLED": "true",
        "CI_SCHEDULER_ACTOR_ID": "424242",
        "CI_SCHEDULER_LANE": lane,
        "CI_SCHEDULER_OCCURRENCE": f"{lane}-{slot.strftime('%Y%m%dT%H%MZ')}",
    }


class SchedulerContractTests(unittest.TestCase):
    def test_scheduler_dispatch_requires_matching_actor(self):
        env = vpn_env("spanopticon-integration")
        self.assertTrue(scheduler_dispatch(env, workflow_key="spanopticon-integration"))
        env["GITHUB_ACTOR_ID"] = "1"
        self.assertFalse(scheduler_dispatch(env, workflow_key="spanopticon-integration"))

    def test_vpn_dispatch_accepts_current_slot(self):
        lane = "spanopticon-integration"
        env = vpn_env(lane)
        due = slots.current_due(lane, datetime.now(timezone.utc).timestamp())
        slot = datetime.fromtimestamp(due, timezone.utc)
        frozen = slot + timedelta(seconds=30)
        with unittest.mock.patch("scripts.ci_scheduler.contract.datetime") as clock:
            clock.now.return_value = frozen
            require_vpn_dispatch(env, lane=lane, workflow_key="spanopticon-integration")

    def test_startup_ephemeral_mode(self):
        env = {
            "GITHUB_ACTIONS": "true",
            "GITHUB_REPOSITORY": slots.REPO,
            "GITHUB_REF": slots.MAIN_REF,
            "NIGHTLY_MODE": "ephemeral",
            "NIGHTLY_SUITE": "startup-identity",
        }
        self.assertTrue(ephemeral_admitted(env, suite="startup-identity"))
        require_startup_nightly(env, suite="startup-identity")

    def test_fork_refused(self):
        env = vpn_env("spanopticon-startup-nightly")
        env["GITHUB_REPOSITORY"] = "evil/fork"
        with self.assertRaises(ValueError):
            require_vpn_dispatch(
                env,
                lane="spanopticon-startup-nightly",
                workflow_key="startup-nightly",
            )

    def test_full_test_accepts_manual_dispatch_and_rerun(self):
        env = dict(vpn_env("spanopticon-startup-nightly"), STARTUP_FULL_TEST="true",
                   CI_SCHEDULER_OCCURRENCE="", GITHUB_ACTOR_ID="123", GITHUB_ACTOR="operator",
                   GITHUB_TRIGGERING_ACTOR="operator", TMPDIR="/example",
                   STACKS_TEST_SSH_TARGET="test", STACKS_TEST_JUMP_HOST="jump",
                   STACKS_TEST_KNOWN_HOSTS="pins", TEST_SSH_KEY="fixture")
        for attempt in ("1", "2"):
            env["GITHUB_RUN_ATTEMPT"] = attempt
            authorize(env)
            for suite in ("startup-identity", "startup-consumers"):
                job = dict(env, NIGHTLY_SUITE=suite)
                require_startup_nightly(job, suite=suite)
                self.assertEqual(connect(job)["RUNNER_TEMP"], "/example")
                with self.assertRaises(ValueError):
                    require_startup_nightly(job, suite="other")

    def test_manual_startup_rejects_mixed_or_wrong_context(self):
        env = dict(vpn_env("spanopticon-startup-nightly"), STARTUP_FULL_TEST="true",
                   CI_SCHEDULER_OCCURRENCE="", GITHUB_ACTOR_ID="123")
        for key, value in (
            ("CI_SCHEDULER_OCCURRENCE", "scheduled"), ("STARTUP_FULL_TEST", "false"),
            ("GITHUB_ACTIONS", "false"), ("GITHUB_EVENT_NAME", "pull_request"),
            ("GITHUB_REPOSITORY", "other/fork"), ("GITHUB_REF", "refs/heads/topic"),
            ("GITHUB_WORKFLOW_REF", workflow_ref("test-vm-nightly")),
            ("CI_SCHEDULER_LANE", "spanopticon-integration"),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                authorize({**env, key: value})

    def test_scheduled_startup_still_rejects_replayed_occurrence(self):
        env = dict(vpn_env("spanopticon-startup-nightly"), GITHUB_RUN_ATTEMPT="2",
                   STARTUP_FULL_TEST="false")
        with self.assertRaisesRegex(ValueError, "scheduler-attempt-refused"):
            authorize(env)

import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import yaml

from scripts.spanopticon_integration.run import INTEGRATION_SUITES
from scripts.test_vm_nightly import suites


class PaymentHistoryTests(unittest.TestCase):
    def test_both_schedules_report_actual_coverage(self):
        for schedule in (INTEGRATION_SUITES, suites.SUITE_NAMES):
            self.assertEqual(schedule.count("payment-history"), 1)
        env = {"fixture": "test"}
        for reply, expected in (("history-empty\n", "empty-list"), ("history-detail\n", "detail-and-isolation")):
            with patch.object(suites, "remote_probe", return_value=reply) as probe, redirect_stdout(io.StringIO()) as output:
                self.assertEqual(suites.run_suite("payment-history", env, Path(".")), expected)
                probe.assert_called_once_with(env, "payment-history")
                self.assertEqual(json.loads(output.getvalue()), {"suite": "payment-history", "coverage": expected})

    def test_reject_ambiguous_results_without_echoing_them(self):
        for reply in ("", "ok\n", "history-detail\nprivate", "history-empty\nhistory-detail\n"):
            with patch.object(suites, "remote_probe", return_value=reply), redirect_stdout(io.StringIO()) as output:
                with self.assertRaisesRegex(ValueError, "^Unexpected TEST billing history result$"):
                    suites.payment_history({})
                self.assertEqual(output.getvalue(), "")

    def test_internal_refund_journal_requires_denial_and_journal_miss(self):
        for schedule in (INTEGRATION_SUITES, suites.SUITE_NAMES):
            self.assertEqual(schedule.count("payment-refund-journal"), 1)
        with patch.object(suites, "remote_probe", return_value="refund-journal-miss-verified\n") as probe:
            self.assertEqual(suites.run_suite("payment-refund-journal", {}, Path(".")), "denial-and-journal-miss")
            probe.assert_called_once_with({}, "payment-refund-journal")
            for reply in ("ok\n", "history-detail\n", "refund-journal-miss-verified\nprivate"):
                probe.return_value = reply
                with self.assertRaisesRegex(ValueError, "^Unexpected TEST refund journal result$"):
                    suites.run_suite("payment-refund-journal", {}, Path("."))

    def test_internal_bank_journal_requires_denial_and_journal_miss(self):
        for schedule in (INTEGRATION_SUITES, suites.SUITE_NAMES):
            self.assertEqual(schedule.count("payment-bank-journal"), 1)
        with patch.object(suites, "remote_probe", return_value="bank-journal-miss-verified\n") as probe:
            self.assertEqual(suites.run_suite("payment-bank-journal", {}, Path(".")), "denial-and-journal-miss")
            probe.assert_called_once_with({}, "payment-bank-journal")
            for reply in ("ok\n", "history-detail\n", "bank-journal-miss-verified\nprivate"):
                probe.return_value = reply
                with self.assertRaisesRegex(ValueError, "^Unexpected TEST bank journal result$"):
                    suites.run_suite("payment-bank-journal", {}, Path("."))

    def test_internal_obligations_requires_denial_and_tenant_list(self):
        for schedule in (INTEGRATION_SUITES, suites.SUITE_NAMES):
            self.assertEqual(schedule.count("payment-obligations"), 1)
        with patch.object(suites, "remote_probe", return_value="obligations-read-verified\n") as probe:
            self.assertEqual(suites.run_suite("payment-obligations", {}, Path(".")), "denial-and-tenant-list")
            probe.assert_called_once_with({}, "payment-obligations")
            for reply in ("ok\n", "history-detail\n", "obligations-read-verified\nprivate"):
                probe.return_value = reply
                with self.assertRaisesRegex(ValueError, "^Unexpected TEST obligations result$"):
                    suites.run_suite("payment-obligations", {}, Path("."))

    def test_internal_invoice_requires_denial_and_ineligible(self):
        for schedule in (INTEGRATION_SUITES, suites.SUITE_NAMES):
            self.assertEqual(schedule.count("payment-invoice"), 1)
        with patch.object(suites, "remote_probe", return_value="invoice-ineligible-verified\n") as probe:
            self.assertEqual(suites.run_suite("payment-invoice", {}, Path(".")), "denial-and-ineligible")
            probe.assert_called_once_with({}, "payment-invoice")
            for reply in ("ok\n", "history-detail\n", "invoice-ineligible-verified\nprivate"):
                probe.return_value = reply
                with self.assertRaisesRegex(ValueError, "^Unexpected TEST invoice result$"):
                    suites.run_suite("payment-invoice", {}, Path("."))

    def test_internal_lease_requires_owner_denial_and_miss(self):
        for schedule in (INTEGRATION_SUITES, suites.SUITE_NAMES):
            self.assertEqual(schedule.count("payment-lease"), 1)
        with patch.object(suites, "remote_probe", return_value="lease-access-verified\n") as probe:
            self.assertEqual(suites.run_suite("payment-lease", {}, Path(".")), "owner-denial-and-miss")
            probe.assert_called_once_with({}, "payment-lease")
            for reply in ("ok\n", "history-detail\n", "lease-access-verified\nprivate"):
                probe.return_value = reply
                with self.assertRaisesRegex(ValueError, "^Unexpected TEST lease result$"):
                    suites.run_suite("payment-lease", {}, Path("."))

    def test_internal_usage_requires_replay_and_isolation(self):
        for schedule in (INTEGRATION_SUITES, suites.SUITE_NAMES):
            self.assertEqual(schedule.count("payment-usage"), 1)
        with patch.object(suites, "remote_probe", return_value="usage-replay-isolated\n") as probe:
            self.assertEqual(suites.run_suite("payment-usage", {}, Path(".")), "replay-and-isolation")
            probe.assert_called_once_with({}, "payment-usage")
            for reply in ("ok\n", "history-detail\n", "usage-replay-isolated\nprivate"):
                probe.return_value = reply
                with self.assertRaisesRegex(ValueError, "^Unexpected TEST usage result$"):
                    suites.run_suite("payment-usage", {}, Path("."))

    def test_only_payment_and_plane_declare_billing_roles(self):
        docs = Path(__file__).resolve().parents[1] / "profiles/enterprise/service-requirements"
        consumers = {"PLANE_PAYMENT_REFUND_JOURNAL_TOKEN": set(), "PLANE_PAYMENT_BANK_JOURNAL_TOKEN": set(), "PLANE_PAYMENT_OBLIGATIONS_TOKEN": set(), "PLANE_PAYMENT_INVOICE_TOKEN": set(), "PLANE_PAYMENT_LEASE_TOKEN": set(), "PLANE_PAYMENT_HISTORY_TOKEN": set(), "PLANE_PAYMENT_USAGE_TOKEN": set()}
        for path in docs.glob("*.yaml"):
            for item in yaml.safe_load(path.read_text()).get("requirements", []):
                if item["name"] in consumers:
                    consumers[item["name"]].add(path.stem)
                    self.assertEqual(item["delivery"], "environment")
                    self.assertIn("distinct", item["notes"])
                    self.assertFalse(item["required"])
        for peers in consumers.values():
            self.assertEqual(peers, {"payment", "plane"})

    def test_lane_summary_keeps_empty_coverage_and_compose_status(self):
        with patch.object(suites, "remote_probe", return_value="history-empty\n"), redirect_stdout(io.StringIO()) as output:
            self.assertEqual(suites.run_selected(["payment-history"], {}, Path("."), {"plane-test-compose": "ok"}), 0)
        self.assertEqual(json.loads(output.getvalue().splitlines()[-1])["suites"],
                         {"plane-test-compose": "ok", "payment-history": "empty-list"})

    def test_unavailable_guest_fails_the_lane(self):
        with patch.object(suites, "remote_probe", side_effect=TimeoutError()), redirect_stdout(io.StringIO()) as output:
            self.assertEqual(suites.run_selected(["payment-history"], {}, Path("."), {}), 1)
        self.assertEqual(json.loads(output.getvalue())["suite"], "payment-history")

import unittest
from unittest.mock import patch

from scripts.startup_nightly import qualify_gateway as probe


class GatewayQualificationTests(unittest.TestCase):
    def client(self):
        fixture = {"environment": "test", "tenant_id": probe.RENTER,
                   "origins": {"gateway": probe.GATEWAY}, "runtime": {}}
        fields = dict(probe.TARGETS, key_prefix="a" * 16)
        raw = fields["key_prefix"] + "." + "b" * 43
        with patch.object(probe, "consumer_fields", return_value=(fields, raw)), \
                patch.object(probe, "control_key", return_value="control"):
            return probe.Qualification(fixture)

    @staticmethod
    def listing(*names):
        return 200, {"object": "list", "data": [{"id": probe.TARGETS[name]} for name in names]}

    def test_waits_for_both_before_running_shared_checks(self):
        client = self.client()
        agx = self.listing("catalog_id")
        nx = self.listing("foreign_catalog_id")
        with patch.object(client, "request", side_effect=[agx, self.listing(), agx, nx]) as request, \
                patch.object(probe.time, "sleep") as sleep, patch.object(client, "gateway_key_scope") as scope:
            client.run()
            sleep.assert_called_once_with(10)
            scope.assert_called_once_with()
            self.assertEqual(request.call_args.args[1], "control")
            self.assertEqual(request.call_args.kwargs["headers"]["X-Tenant-ID"], probe.CONTROL_TENANT)

    def test_no_retry_or_inference_on_leak_or_denial(self):
        for replies in ([self.listing("foreign_catalog_id")],
                        [self.listing(), self.listing("catalog_id")], [(403, {})]):
            client = self.client()
            with patch.object(client, "request", side_effect=replies), \
                    patch.object(probe.time, "sleep") as sleep, patch.object(client, "gateway_key_scope") as scope:
                with self.assertRaises(ValueError):
                    client.run()
                sleep.assert_not_called()
                scope.assert_not_called()

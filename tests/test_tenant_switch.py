import unittest

from scripts.test_vm_nightly.tenant_switch import PAYER, verify


class TenantSwitchTests(unittest.TestCase):
    def test_current_grant_and_unknown_subject(self):
        grant = dict(user_id=PAYER, role_name="user", permissions=[], groups=[])
        verify(lambda body: (200, "no-store", grant if body["user"]["sub"] == PAYER else None))
        for response in ((503, "no-store", None), (200, "no-store", grant),
                         (200, "no-store", dict(grant, role_name="admin")), (200, "", grant)):
            with self.assertRaises(ValueError):
                verify(lambda body: response)

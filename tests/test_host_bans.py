import unittest
from uuid import uuid4

from scripts.test_vm_nightly.host_bans import check
from scripts.test_vm_nightly.ssh_compose import host_ban_command


class HostBans(unittest.TestCase):
    def test_kind_isolation(self):
        check(lambda query: {**query, "banned": "groups" in query}, uuid4(), uuid4())
        self.assertIn("exec -T user ", host_ban_command())

    def test_refuses_unbound_and_constant_answers(self):
        for patch in ({"tenant_id": str(uuid4())}, {"request_id": str(uuid4())},
                      {"banned": True}, {"banned": False}, {"banned": 1}):
            with self.assertRaises(ValueError):
                check(lambda query: {**query, "banned": "groups" in query, **patch}, uuid4(), uuid4())

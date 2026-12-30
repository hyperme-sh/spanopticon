import unittest
from unittest.mock import patch
from uuid import uuid4

from scripts.test_vm_nightly import production_sea_owner as owner


class ProductionOwner(unittest.TestCase):
    def test_no_manual_run(self):
        with patch.dict(owner.os.environ, {}, clear=True), patch.object(owner, "api") as api:
            with self.assertRaises(RuntimeError):
                owner.run()
            api.assert_not_called()

    def test_complete_profile_before_activation(self):
        with patch.object(owner, "api", side_effect=RuntimeError) as api:
            with self.assertRaises(RuntimeError):
                owner.create([])
        profile = api.call_args.args[2]
        self.assertTrue(profile["firstName"] and profile["lastName"])
        self.assertFalse(profile["enabled"])

    def test_retirement_refuses_other_accounts_and_continues_cleanup(self):
        name = "sea-canary-" + uuid4().hex + "@example.invalid"
        actor = dict(username=name, email=name, id=str(uuid4()), attributes={owner.MARKER: ["forum"]})
        with patch.object(owner, "api", return_value=actor) as api:
            with self.assertRaises(RuntimeError):
                owner.retire([{**actor, "attributes": {}}, actor])
        self.assertEqual(api.call_count, 3)
        api.assert_called_with("users/" + actor["id"], "DELETE")

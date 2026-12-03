import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from intake import admin


class AdminInputTests(unittest.TestCase):
    def test_members_reads_json_before_opening_the_database(self):
        records = [{"tenant": "00000000-0000-0000-0000-000000000001",
                    "issuer": "https://issuer.test", "subject": "member",
                    "role": "submitter", "enabled": True}]
        with tempfile.TemporaryDirectory() as directory:
            database_url = Path(directory) / "admin-dsn"
            database_url.write_text("dbname=intake-contract")
            with (
                patch.dict(os.environ, {"INTAKE_ADMIN_DATABASE_URL_FILE": str(database_url)}),
                patch("sys.stdin", io.StringIO(json.dumps(records))),
                patch.object(admin.psycopg, "connect") as connect,
                patch.object(admin, "members") as members,
            ):
                admin.main(["members"])

        connect.assert_called_once_with("dbname=intake-contract", row_factory=admin.dict_row)
        members.assert_called_once_with(connect.return_value.__enter__.return_value, records)

    def test_bad_membership_input_does_not_open_the_database(self):
        for value in ("", "{", "{}"):
            with (
                self.subTest(value=value),
                patch("sys.stdin", io.StringIO(value)),
                contextlib.redirect_stderr(io.StringIO()) as stderr,
                patch.object(admin.psycopg, "connect") as connect,
                self.assertRaises(SystemExit),
            ):
                admin.main(["members"])
            connect.assert_not_called()
            self.assertIn("Expected a JSON array of memberships", stderr.getvalue())

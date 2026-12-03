import contextlib
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from verification.backup_expiry import expire, main


class BackupExpiry(unittest.TestCase):
    def test_command_uses_the_configured_archive_directory(self):
        with (
            patch.dict(os.environ, VERIFICATION_ARCHIVE_DIRECTORY='/configured/archives'),
            patch('verification.backup_expiry.expire', return_value={'eligible_archives': 0, 'applied': False}) as expire_command,
            contextlib.redirect_stdout(io.StringIO()) as stdout,
        ):
            main(['--retention-days', '7'])
        expire_command.assert_called_once_with(Path('/configured/archives'), 7, apply=False)
        self.assertEqual(json.loads(stdout.getvalue()), {'eligible_archives': 0, 'applied': False})

    def test_cutoff_and_archive_selection(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            now = datetime(2026, 1, 2, tzinfo=timezone.utc)
            old = "verification-20260101T000000Z-"
            suffix = "a" * 32 + ".tar"
            boundary = root / (old + suffix)
            boundary.touch()
            recent = root / ("verification-20260101T000001Z-" + suffix)
            recent.touch()
            (root / (old + "b" * 32 + ".tar")).symlink_to(recent)
            (root / (old + "c" * 32 + ".tar")).mkdir()
            (root / (boundary.name + ".partial")).touch()
            (root / "secret").touch()
            with self.assertRaises(ValueError):
                expire(root, 0, apply=True, now=now)
            self.assertEqual(expire(root, 1, now=now)["eligible_archives"], 1)
            self.assertTrue(boundary.exists())
            self.assertEqual(expire(root, 1, apply=True, now=now)["eligible_archives"], 1)
            self.assertFalse(boundary.exists())
            self.assertEqual(len(list(root.iterdir())), 5)

    def test_expiry_refuses_a_shared_directory(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            root.chmod(0o750)
            with self.assertRaisesRegex(ValueError, "owner-only"):
                expire(root, 1, apply=True)

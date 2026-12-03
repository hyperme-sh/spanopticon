import hashlib
import io
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from verification.backup_replica import main, transfer


class BackupReplica(unittest.TestCase):
    def test_cli_uses_only_the_configured_archive_directory(self):
        name = "verification-20261107T120000Z-" + "a" * 32 + ".tar"
        digest = hashlib.sha256(b"snapshot").hexdigest()
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            with patch.dict(os.environ, VERIFICATION_ARCHIVE_DIRECTORY=tmp), patch('verification.backup_replica.transfer') as send:
                with patch('sys.stderr', io.StringIO()), self.assertRaises(SystemExit):
                    main(['put', str(directory / 'somewhere-else'), name, digest])
                send.assert_not_called()
                main(['put', name, digest])
                main(['get', tmp, name, digest])
                self.assertEqual([call.args for call in send.call_args_list], [(directory, name, digest)] * 2)

    def test_linked_parent_refuses_archive_transfer(self):
        name = "verification-20261107T120000Z-" + "a" * 32 + ".tar"
        digest = hashlib.sha256(b"").hexdigest()
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            directory = root / 'private' / 'archives'
            directory.mkdir(mode=0o700, parents=True)
            link = root / 'link'
            link.symlink_to(directory.parent, target_is_directory=True)
            with self.assertRaisesRegex(ValueError, 'real archive directory'):
                transfer(link / 'archives', name, digest, upload=True, stream=io.BytesIO())
            self.assertEqual(list(directory.iterdir()), [])

    def test_incomplete_upload_duplicate_and_corruption(self):
        data = b"snapshot"
        digest = hashlib.sha256(data).hexdigest()
        name = "verification-20261107T120000Z-" + "a" * 32 + ".tar"
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(ValueError):
                transfer(root, name, digest, upload=True, stream=io.BytesIO(data[:-1]))
            self.assertEqual(list(root.iterdir()), [])
            transfer(root, name, digest, upload=True, stream=io.BytesIO(data))
            output = io.BytesIO()
            transfer(root, name, digest, upload=False, stream=output)
            self.assertEqual(output.getvalue(), data)
            with self.assertRaises(FileExistsError):
                transfer(root, name, digest, upload=True, stream=io.BytesIO(data))
            (root / name).write_bytes(b"corrupt")
            output = io.BytesIO()
            with self.assertRaises(ValueError):
                transfer(root, name, digest, upload=False, stream=output)
            self.assertEqual(output.getvalue(), b"")

    def test_requires_a_private_directory_and_regular_archive(self):
        name = "verification-20261107T120000Z-" + "a" * 32 + ".tar"
        digest = hashlib.sha256(b"").hexdigest()
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            root.chmod(0o750)
            with self.assertRaisesRegex(ValueError, "owner-only"):
                transfer(root, name, digest, upload=True, stream=io.BytesIO())
            root.chmod(0o700)
            self.assertEqual(list(root.iterdir()), [])
            (root / name).mkdir()
            with self.assertRaisesRegex(ValueError, "regular replica archive"):
                transfer(root, name, digest, upload=False, stream=io.BytesIO())

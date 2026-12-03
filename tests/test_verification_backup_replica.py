import hashlib
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from verification.backup_replica import transfer


class BackupReplica(unittest.TestCase):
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

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from device import write_projection
from portal import configuration
from channel_rollout import apply_queue


class Fixtures(unittest.TestCase):
    def test_exclusive(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "input"
            write_projection(path, lambda: b"first")
            with self.assertRaises(FileExistsError):
                write_projection(path, lambda: b"second")
            self.assertEqual(path.read_bytes(), b"first")
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_wrong_environment(self):
        with self.assertRaises(ValueError):
            configuration(b'{"environment":"production"}')

    def test_empty_queue(self):
        self.assertEqual(apply_queue(None, {}), {})

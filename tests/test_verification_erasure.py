import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from verification import authority, erasure, store, worker


class VerificationErasure(unittest.TestCase):
    def test_record_command_uses_the_configured_authority(self):
        tenant = '00000000-0000-0000-0000-000000000001'
        with patch.dict(os.environ, VERIFICATION_KEY_FILE='/configured/authority'), patch.object(authority, 'record') as record:
            erasure.main(['record', '--issuer', 'issuer', '--tenant', tenant, '--subject', 'subject'])
        record.assert_called_once_with('/configured/authority', store.principal_scope('issuer', tenant, 'subject'))

    def test_authority_preserves_file_mode_for_the_runtime_reader(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "key"
            key = os.urandom(32)
            path.write_bytes(key)
            path.chmod(0o640)
            scope = "a" * 64
            authority.record(path, scope)
            self.assertEqual(path.stat().st_mode & 0o777, 0o640)
            self.assertEqual(authority.read(path), (key, frozenset({scope})))

    def test_link_is_supported_for_read_only_mounts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            regular = root / "key"
            key = os.urandom(32)
            regular.write_bytes(key)
            projected = root / "projected-key"
            projected.symlink_to(regular)
            self.assertEqual(authority.read(projected), (key, frozenset()))
            with self.assertRaises(OSError):
                authority.record(projected, "a" * 64)
            self.assertEqual(regular.read_bytes(), key)

    def test_restore_with_current_authority(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            secret = root / "secret"
            secret.write_bytes(os.urandom(32))
            state, mailbox = root / "state", root / "mailbox"
            with patch.dict(os.environ, VERIFICATION_KEY_FILE=str(secret), VERIFICATION_DB=str(state),
                            VERIFICATION_MAILBOX=str(mailbox), VERIFICATION_DELIVERY_MODE="local"):
                store.migrate()
                scopes = [store.principal_scope("issuer", tenant, subject) for tenant, subject in
                          [("one", "owner"), ("two", "owner"), ("one", "peer")]]
                ids = []
                for n, scope in enumerate(scopes):
                    cid = store.create(scope, f"user{n}@example.test", "first")["challenge_id"]
                    ids.append(cid)
                    self.assertTrue(worker.deliver_one())
                    self.assertTrue(store.complete(scope, cid, store.delivery_code(store.key(), cid)))
                store.create(scopes[0], "new@example.test", "pending")
                for path in (state, mailbox):
                    shutil.copyfile(path, path.with_suffix(".backup"))
                authority.record(secret, scopes[0])
                authority.record(secret, scopes[0])
                for restored in (False, True):
                    if restored:
                        for path in (state, mailbox):
                            shutil.copyfile(path.with_suffix(".backup"), path)
                    with self.assertRaisesRegex(RuntimeError, "replay required"):
                        store.ready()
                    erasure.replay()
                    erasure.replay()
                    store.ready()
                    self.assertFalse(worker.deliver_one())
                    self.assertFalse(store.evidence(scopes[0])["verified"])
                    self.assertFalse(store.complete(scopes[0], ids[0], store.delivery_code(store.key(), ids[0])))
                    with self.assertRaises(store.RetiredSubject):
                        store.create(scopes[0], "x@example.test", "again")
                    for scope in scopes[1:]:
                        self.assertTrue(store.evidence(scope)["verified"])
                    with sqlite3.connect(str(mailbox)) as db:
                        self.assertEqual(set(db.execute("SELECT id FROM message")), {(i,) for i in ids[1:]})
                    with store.transaction() as db:
                        for table in ("contact", "challenge"):
                            rows = db.execute(f"SELECT scope FROM {table}").fetchall()
                            self.assertCountEqual([row[0] for row in rows], scopes[1:])

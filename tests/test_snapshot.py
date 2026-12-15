"""Recovery must keep the previous demo state isolated."""

import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from support_copilot.config import Settings
from support_copilot.db import connect_db, ensure_seeded
from tools.snapshot_db import snapshot


class TestSnapshot(unittest.TestCase):
    def test_restore_keeps_committed_revision_and_does_not_overwrite(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            db = Settings(data_dir=root / "active")
            backup = root / "backup"
            restored = root / "restored"
            with closing(connect_db(db.db_path)) as conn:
                ensure_seeded(conn, db.corpus_path, db.orders_path)
                conn.execute("UPDATE kb_state SET kb_revision=11")
                conn.commit()
                snapshot(db.data_dir, backup)
                conn.execute("UPDATE kb_state SET kb_revision=12")
                conn.commit()
                with self.assertRaises(FileExistsError):
                    snapshot(db.data_dir, backup)
            snapshot(backup, restored)
            with closing(sqlite3.connect(restored / "copilot.sqlite")) as conn:
                self.assertEqual(conn.execute("SELECT kb_revision FROM kb_state").fetchone(), (11,))
                self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone(), ("ok",))

    def test_missing_source_never_creates_empty_backup(self):
        with TemporaryDirectory() as temp:
            dest = Path(temp) / "dest"
            with self.assertRaises(FileNotFoundError):
                snapshot(Path(temp), dest)
            self.assertFalse(dest.exists())

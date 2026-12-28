import os
import sqlite3
from contextlib import closing

from tests.support import Project
from claimroster.ledger import run
from claimroster.validation import LedgerError


class Storage(Project):
    def test_busy_writer_returns_defined_error_then_recovers(self):
        self.go("init")
        self.add()
        with closing(sqlite3.connect(self.file)) as holder:
            holder.execute("BEGIN IMMEDIATE")
            message = self.rejected("storage", "claim", task="t", agent="worker", timeout=0.01)
            self.assertIn("busy", message)
        self.assertEqual(len(self.go("events")["events"]), 1)
        self.claim()

    def test_clock_is_sampled_only_after_lock_acquisition(self):
        self.go("init")
        samples = []
        with closing(sqlite3.connect(self.file)) as holder:
            holder.execute("BEGIN IMMEDIATE")
            with self.assertRaises(LedgerError):
                run(self.project, "status", timeout=0, clock=lambda: samples.append(0))
        self.assertEqual(samples, [])

    def test_write_failure_rolls_back_completion_evidence_and_unrelated_expiry(self):
        self.go("init")
        self.add()
        self.add("u", "test")
        key = self.claim()
        self.claim("u", ttl=1)
        with closing(sqlite3.connect(self.file, isolation_level=None)) as db:
            db.execute("""CREATE TRIGGER simulate_error BEFORE INSERT ON evidence
                          BEGIN SELECT RAISE(ABORT, 'simulated failure'); END""")
            self.now += 1000
            self.rejected("storage", "complete", claim_id=key, evidence="check result")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM leases WHERE ended_at IS NULL").fetchone()[0], 2)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE state='active'").fetchone()[0], 2)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM events").fetchone()[0], 4)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM evidence").fetchone()[0], 0)
            db.execute("DROP TRIGGER simulate_error")
            self.go("complete", claim_id=key, evidence="check result")
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertFalse(self.go("status")["leases"])

    def test_unique_indexes_backstop_application_checks(self):
        self.go("init")
        self.add()
        self.add("u")
        self.claim()
        with closing(sqlite3.connect(self.file)) as db:
            for task, resource in [("t", "other"), ("u", "studio")]:
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute("""INSERT INTO leases(claim_id,task_id,resource,agent,acquired_at,expires_at)
                                  VALUES ('duplicate',?,?,'b',10,20)""", (task, resource))
        self.assertEqual(len(self.go("status")["leases"]), 1)

    def test_corrupt_database_returns_json_storage_error(self):
        self.file.parent.mkdir()
        self.file.write_bytes(b"not a sqlite database")
        self.invoke("status", expected=6)
        self.invoke("init", expected=6)
        self.assertEqual(self.file.read_bytes(), b"not a sqlite database")

    def test_database_from_another_application_is_preserved(self):
        self.file.parent.mkdir()
        with closing(sqlite3.connect(self.file)) as db:
            db.execute("CREATE TABLE unrelated(example TEXT)")
        before = self.file.read_bytes()
        self.invoke("init", expected=6)
        self.assertEqual(before, self.file.read_bytes())

    def test_incomplete_or_newer_schema_is_rejected(self):
        self.go("init")
        with closing(sqlite3.connect(self.file, isolation_level=None)) as db:
            db.execute("PRAGMA user_version=9")
            self.rejected("storage", "init")
            db.execute("PRAGMA user_version=1")
            db.execute("DROP INDEX one_resource")
        self.rejected("storage", "status")
        self.rejected("storage", "init")

    def test_state_directory_collision_is_reported(self):
        self.file.parent.write_text("existing file", encoding="utf-8")
        self.invoke("init", expected=6)
        self.assertEqual(self.file.parent.read_text(encoding="utf-8"), "existing file")

    def test_symlink_does_not_redirect_private_state(self):
        other = self.project / "other"
        other.mkdir()
        try:
            os.symlink(other, self.file.parent, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Account cannot create symlinks on this platform")
        self.rejected("storage", "init")
        self.assertEqual(list(other.iterdir()), [])

    def test_bad_column_types_return_storage_error_without_traceback(self):
        self.go("init")
        self.add()
        with closing(sqlite3.connect(self.file, isolation_level=None)) as db:
            db.execute("UPDATE tasks SET title=X'FF'")
            self.invoke("status", expected=6)
            db.execute("UPDATE tasks SET title='Example', updated_at='invalid'")
            self.invoke("status", expected=6)

    def test_inconsistent_expiry_cannot_partially_commit(self):
        self.go("init")
        self.add()
        self.claim(ttl=1)
        self.now += 1000
        with closing(sqlite3.connect(self.file, isolation_level=None)) as db:
            db.execute("PRAGMA foreign_keys=OFF")
            db.execute("UPDATE tasks SET id='orphan'")
            self.rejected("storage", "status")
            self.assertEqual(db.execute("SELECT outcome FROM leases").fetchone(), (None,))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM events").fetchone()[0], 2)

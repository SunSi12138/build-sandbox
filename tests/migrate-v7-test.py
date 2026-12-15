"""Offline upgrade regression, including the SQLite snapshot and rollback path."""
import runpy
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

root = Path(__file__).resolve().parents[1]
migrate = runpy.run_path(str(root / "tools/migrate-v6-v7.py"))["migrate"]


class Upgrade(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "app.db"
        self.snapshot = Path(str(self.path) + ".v6.bak")
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript("""
                PRAGMA application_id=1397048143;
                PRAGMA user_version=6;
                CREATE TABLE points(id TEXT PRIMARY KEY);
                CREATE TABLE matters(id TEXT PRIMARY KEY,point_id TEXT REFERENCES points(id),received_date TEXT);
                CREATE INDEX ix_matters_point_date ON matters(point_id,received_date);
                CREATE TABLE issues(id TEXT PRIMARY KEY,inspection_id TEXT);
                CREATE TABLE issue_actions(id TEXT PRIMARY KEY,issue_id TEXT,kind TEXT);
                CREATE TABLE photos(id TEXT PRIMARY KEY,issue_id TEXT,inspection_id TEXT,action_id TEXT,phase TEXT,uploaded_at TEXT);
                INSERT INTO points VALUES('a');
                INSERT INTO matters VALUES('m','a','2026-01-01'),('other',NULL,'2026-01-02');
                INSERT INTO issues VALUES('i','x');
                INSERT INTO issue_actions VALUES('f','i','feedback'),('g','i','feedback');
                INSERT INTO photos VALUES('s2','i',NULL,NULL,'site','1'),('s1','i',NULL,NULL,'site','1'),
                  ('y','i',NULL,'f','after','2'),('x','i',NULL,'f','after','1'),('z','i',NULL,'g','after','3');
            """)

    def test_snapshot_links_and_pairs(self):
        migrate(self.path)
        with closing(sqlite3.connect(self.snapshot)) as db:
            self.assertEqual(6, db.execute("pragma user_version").fetchone()[0])
            self.assertEqual("a", db.execute("select point_id from matters where id='m'").fetchone()[0])
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(7, db.execute("pragma user_version").fetchone()[0])
            self.assertEqual([("a", "m")], db.execute("select * from point_matters").fetchall())
            self.assertEqual([("x", "s1"), ("y", "s2"), ("z", None)], db.execute(
                "select id,site_photo_id from photos where phase='after' order by id").fetchall())
        with self.assertRaises(ValueError):
            migrate(self.path)

    def test_failure_rolls_back(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("drop index ix_matters_point_date")
        with self.assertRaises(sqlite3.OperationalError):
            migrate(self.path)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(6, db.execute("pragma user_version").fetchone()[0])
            self.assertIsNone(db.execute("select name from sqlite_master where name='point_matters'").fetchone())

    def test_backup_never_overwritten(self):
        self.snapshot.write_bytes(b"original")
        with self.assertRaises(FileExistsError):
            migrate(self.path)
        self.assertEqual(b"original", self.snapshot.read_bytes())


if __name__ == "__main__":
    unittest.main()

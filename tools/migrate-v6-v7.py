"""Offline upgrade. Stop hbtool, then run python3 tools/migrate-v6-v7.py data/app.db."""
import argparse
from pathlib import Path
import sqlite3
from contextlib import closing

LINKS = """CREATE TABLE point_matters (
    point_id TEXT NOT NULL REFERENCES points(id) ON DELETE RESTRICT,
    matter_id TEXT NOT NULL REFERENCES matters(id) ON DELETE CASCADE,
    PRIMARY KEY(point_id,matter_id))"""
PAIR = "ALTER TABLE photos ADD COLUMN site_photo_id TEXT REFERENCES photos(id) ON DELETE SET NULL"
PAIR_INDEX = "CREATE UNIQUE INDEX ix_photo_pair ON photos(action_id,site_photo_id) WHERE site_photo_id IS NOT NULL"


def check(db):
    if db.execute('PRAGMA integrity_check').fetchall() != [('ok',)] or db.execute('PRAGMA foreign_key_check').fetchone():
        raise ValueError('完整性或外键检查失败，已停止。')


def migrate(path):
    if sqlite3.sqlite_version_info < (3, 35, 5):
        raise RuntimeError('需要 SQLite 3.35.5 或更新版本。')
    path = path.resolve(strict=True)
    backup = path.with_name(path.name + '.v6.bak')
    with closing(sqlite3.connect(path.as_uri() + '?mode=rw', uri=True, timeout=2)) as db:
        db.execute('PRAGMA foreign_keys=ON')
        with db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('PRAGMA application_id').fetchone()[0] != 1397048143 or db.execute('PRAGMA user_version').fetchone()[0] != 6:
                raise ValueError('只接受 hbtool v6 数据库。')
            check(db)
            backup.touch(mode=0o600, exist_ok=False)
            with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as source, closing(sqlite3.connect(backup)) as snapshot:
                source.backup(snapshot)
                check(snapshot)
            db.execute(LINKS)
            db.execute('CREATE INDEX ix_point_matters_matter ON point_matters(matter_id)')
            db.execute('INSERT INTO point_matters SELECT point_id,id FROM matters WHERE point_id IS NOT NULL ORDER BY rowid')
            db.execute('DROP INDEX ix_matters_point_date')
            db.execute('ALTER TABLE matters DROP COLUMN point_id')
            db.execute(PAIR)
            db.execute(PAIR_INDEX)
            # v6 paired the first feedback by Word's upload time / ID ordering.
            db.execute("""
                WITH original AS (
                    SELECT id,issue_id,row_number() OVER (PARTITION BY issue_id ORDER BY uploaded_at,id) AS n
                    FROM photos WHERE phase='site' AND issue_id IS NOT NULL
                ), first_feedback AS (
                    SELECT issue_id,min(rowid) AS first_row FROM issue_actions WHERE kind='feedback' GROUP BY issue_id
                ), result AS (
                    SELECT p.id,p.issue_id,row_number() OVER (PARTITION BY p.issue_id ORDER BY p.uploaded_at,p.id) AS n
                    FROM photos p JOIN issue_actions a ON a.id=p.action_id JOIN first_feedback f ON f.first_row=a.rowid
                    WHERE p.phase='after' AND NOT EXISTS (
                        SELECT 1 FROM issues i JOIN photos s ON s.inspection_id=i.inspection_id WHERE i.id=p.issue_id AND s.phase='site')
                )
                UPDATE photos SET site_photo_id=o.id FROM original o JOIN result r ON o.issue_id=r.issue_id AND o.n=r.n
                WHERE photos.id=r.id
            """)
            db.execute('PRAGMA user_version=7')
            check(db)
    print('已升级到 v7。原数据库备份', backup)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('database', type=Path)
    migrate(parser.parse_args().database)

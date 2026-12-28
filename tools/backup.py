"""Make a verified SQLite snapshot, including committed WAL data."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import os
import sqlite3
import tempfile


def snapshot(source,directory):
    source=Path(source).resolve(strict=True)
    directory=Path(directory)
    directory.mkdir(mode=0o700,parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=directory,prefix='.backup-',delete=False) as f:
        temp=Path(f.name)
    try:
        with closing(sqlite3.connect(source.as_uri()+'?mode=ro',uri=True)) as db, closing(sqlite3.connect(temp)) as copy:
            db.execute('SELECT id FROM pharmacies LIMIT 1')
            db.backup(copy)
            copy.execute('PRAGMA journal_mode=DELETE')
            if copy.execute('PRAGMA integrity_check').fetchall()!=[('ok',)] or copy.execute('PRAGMA foreign_key_check').fetchone():
                raise RuntimeError('Bản sao chưa đạt kiểm tra toàn vẹn.')
        dest=directory/datetime.now(timezone.utc).strftime('pharmavision-%Y%m%dT%H%M%S-%fZ.sqlite3')
        temp.replace(dest)
        return dest
    finally:
        temp.unlink(missing_ok=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--db',default=os.getenv('PHARMAVISION_DB','/var/lib/pharmora/pharmavision.sqlite3'))
    parser.add_argument('--out',default='/var/backups/pharmora')
    args=parser.parse_args()
    print(snapshot(args.db,args.out))

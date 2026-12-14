"""SQLite backup and fresh-destination restore for the dedicated beta database."""
import argparse
from contextlib import closing
import os
from pathlib import Path
import sqlite3

from customer_beta import config


def copy(source, destination):
    if source.is_symlink() or not source.is_file() or source.resolve() != source:
        raise ValueError("Missing or invalid beta backup source.")
    with destination.open("xb"):
        pass
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as reader,             closing(sqlite3.connect(destination)) as writer:
        reader.backup(writer)
        if writer.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("Backup integrity check failed.")
        if writer.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Backup foreign key check failed.")
    print("PASS SQLite integrity and foreign-key checks")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("backup", "restore"))
    parser.add_argument("file", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    *_, database = config()
    other = args.file.absolute()
    if args.mode == "backup":
        copy(database, other)
    else:
        # Only cold restoration into an unused beta database path is supported.
        import fcntl
        with database.with_name(".customer-beta.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if any(Path(str(database) + suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
                raise ValueError("Unexpected sidecars at the restore destination.")
            copy(other, database)


if __name__ == "__main__":
    main()

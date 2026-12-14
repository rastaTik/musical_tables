"""Rehearse a failure, dry run, real import and duplicate rejection on fresh staging."""
import argparse
from hashlib import file_digest
from pathlib import Path
import shutil
import sqlite3
import tempfile
from unittest.mock import patch

from psycopg.errors import NumericValueOutOfRange

import database
from staging_migrate import FIXTURES, fingerprint, manifest, migrate, sqlite_schema


def assert_empty():
    with database.transaction() as db:
        assert db.execute("SELECT to_regclass('schema_migrations') AS relation").fetchone()["relation"] is None


def refuse(action, exception):
    try:
        action()
    except exception:
        return
    raise AssertionError("Migration accepted a prohibited input")


def checksum(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def run(source):
    assert_empty()
    with patch.object(database, "DB_PATH", str(source)):
        refuse(lambda: migrate(source), ValueError)
    baseline = checksum(source)
    with tempfile.TemporaryDirectory(dir=FIXTURES) as folder:
        missing = Path(folder) / "missing-smtp-settings.sqlite3"
        shutil.copyfile(source, missing)
        with sqlite3.connect(missing) as db:
            db.execute("DELETE FROM local_smtp_settings")
        refuse(lambda: migrate(missing), ValueError)
        assert_empty()
        invalid = Path(folder) / "out-of-range.sqlite3"
        shutil.copyfile(source, invalid)
        with sqlite3.connect(invalid) as db:
            db.execute("UPDATE orders SET total=?", (2**40,))
        # SQLite accepts the value; PostgreSQL's INTEGER rejects it partway through COPY.
        refuse(lambda: migrate(invalid), NumericValueOutOfRange)
    assert_empty()
    plan = migrate(source, dry_run=True)
    assert_empty()
    committed = migrate(source)
    assert plan == committed and checksum(source) == baseline
    with sqlite3.connect(f"{source.resolve().as_uri()}?mode=ro", uri=True) as fixture:
        fixture.row_factory = sqlite3.Row
        columns = {name: facts[0] for name, facts in sqlite_schema(fixture).items()}
        source_manifest = manifest(fixture, columns)
        source_settings = dict(fixture.execute("SELECT * FROM local_smtp_settings").fetchone())
        assert source_settings["enabled"] == 1 and source_settings["approval"]
        assert source_manifest["tables"]["local_smtp_settings"] != committed["tables"]["local_smtp_settings"]
        source_manifest["tables"]["local_smtp_settings"] = fingerprint(
            (dict(source_settings, enabled=0, approval=""),), columns["local_smtp_settings"])
        assert committed == source_manifest
    refuse(lambda: migrate(source), ValueError)
    with database.transaction() as db:
        for sql in ("SELECT 1 FROM financial_entries WHERE original_id IS NOT NULL",
                    "SELECT 1 FROM notification_jobs WHERE resend_of IS NOT NULL",
                    "SELECT 1 FROM seasonal_media", "SELECT 1 FROM local_smtp_checkout_tokens",
                    "SELECT 1 FROM local_smtp_tests WHERE status='queued'",
                    "SELECT 1 FROM local_smtp_orders WHERE approval<>''"):
            assert db.execute(sql).fetchone()
        settings = dict(db.execute("SELECT * FROM local_smtp_settings").fetchone())
        assert settings == dict(source_settings, enabled=0, approval="")
        assert not db.execute("SELECT 1 FROM pg_constraint WHERE connamespace=current_schema()::regnamespace "
                              "AND NOT convalidated").fetchone()
    tables = committed["tables"]
    print(f"PASS missing singleton, integer overflow and rollback, dry run, import, duplicate and active-source rejection")
    print(f"PASS unchanged source and {len(tables)} verified tables with only SMTP enablement and approval normalized")
    for name in ("orders", "financial_entries", "invoice_documents", "notification_messages", "seasonal_media",
                 "local_smtp_orders", "local_smtp_checkout_tokens", "local_smtp_tests"):
        print(f"{name}={tables[name][0]}")
    print(committed["financial"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    run(parser.parse_args().source)

"""Native PostgreSQL encrypted recovery against an isolated private staging fixture."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import os

import database
import backup_admin
import observability
import recovery
import recovery_archive as archive
from backup_http_check import measure
import staging_backup


def run():
    # This integration check only accepts the engineering gate's disposable test database.
    config = archive.postgres_config()
    if config["dbname"] != "staging_ci_restore":
        raise ValueError("Use the disposable restored database from tools/verify.py.")
    with TemporaryDirectory() as scratch:
        folder = Path(scratch)
        key = folder / "isolated-key"
        key.touch(mode=0o600)
        key.write_bytes(os.urandom(32))
        with patch.dict("os.environ", {"BACKUP_KEY_FILE":str(key), "BACKUP_MIN_FREE_MB":"1"}):
            runner = recovery.Recovery(folder/"backups", folder, version="fixture-version")
            monitor = observability.Monitor(folder, expected_workers=())
            with patch.object(observability, "ACTIVE", monitor):
                page = backup_admin.page("en", runner)
            assert "<dt>Current database schema</dt><dd>016_observability_indexes.sql</dd>" in page
            assert "<dt>Backup worker</dt><dd>Disabled</dd>" in page and "No backup recorded" in page
            with database.transaction(write=True) as db:
                db.execute("INSERT INTO notification_local_settings VALUES(1,'ephemeral-plaintext-signing-key') "
                           "ON CONFLICT (id) DO UPDATE SET signing_key=excluded.signing_key")
            with database.transaction() as db:
                baseline = staging_backup.facts(db, include_schema=True)
            original = staging_backup.invoke

            def during_dump(tool, args, target):
                # Commits after pg_export_snapshot must not change the archived generation or its manifest.
                if Path(tool).name == "pg_dump":
                    with database.transaction(write=True) as db:
                        db.execute("UPDATE deposit_settings SET basis_points=basis_points+1 WHERE method='online'")
                return original(tool, args, target)

            with patch.object(staging_backup, "invoke", side_effect=during_dump):
                identifier = runner.queue("backup")
                assert runner.tick()
            with database.transaction() as db:
                changed = staging_backup.facts(db, include_schema=True)
            assert changed != baseline and changed["tables"]["deposit_settings"] != baseline["tables"]["deposit_settings"]
            bundle = runner.bundle(identifier)
            assert bundle.stat().st_mode & 0o777 == 0o600
            raw = bundle.read_bytes()
            altered = folder/"altered.mtbackup"
            altered.write_bytes(raw[:-1] + bytes((raw[-1] ^ 1,)))
            for name, target, secret in (("wrong", bundle, os.urandom(32)), ("altered", altered, archive.key())):
                try:
                    archive.verify(folder/name, target, secret)
                except archive.RecoveryError as error:
                    assert str(error) == "integrity"
                else:
                    raise AssertionError(name)
            metadata, _ = archive.verify(folder/"opened", bundle, archive.key())
            baseline["tables"][archive.SIGNING] = archive.EMPTY
            assert metadata["facts"] == baseline
            for table in ("financial_entries", "invoice_documents", "notification_attempts", "seasonal_media"):
                assert baseline["tables"][table][0] > 0, table
            job = runner.queue("restore", identifier)
            with runner.state(write=True) as state:
                stamp = state["job"]["requested"]
                state["job"].update(phase="running", attempt=1)
            # Leave a native destination behind exactly as an interrupted process would.
            from psycopg import sql
            with archive.pg_admin(config) as owner:
                owner.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(
                    sql.Identifier(archive.target_name(job))))
            restarted = recovery.Recovery(runner.folder, folder)
            assert not restarted.tick(stamp)
            assert restarted.tick(stamp+60)
            with restarted.state() as state:
                assert state["history"][0]["outcome"] == "success", state["history"][0].get("error")
            backup, restored = measure(runner)
            snapshot = monitor.snapshot(force=True)
            assert snapshot["backup"] == backup["finished"] and snapshot["restore"] == restored["finished"]
            assert snapshot["backup_evidence"]["restore"]["artifact"] == identifier
            assert "Operational backup · current database" in backup_admin.page("en", runner)
            with archive.pg_admin(config) as owner:
                assert not owner.execute("SELECT 1 FROM pg_database WHERE datname=%s", (archive.target_name(job),)).fetchone()
            with database.transaction() as db:
                assert staging_backup.facts(db, include_schema=True) == changed
            assert not list(runner.work.iterdir())
    print("PASS PostgreSQL exported snapshot under concurrent write, financial and binary digest parity, interruption cleanup", flush=True)


if __name__ == "__main__":
    run()

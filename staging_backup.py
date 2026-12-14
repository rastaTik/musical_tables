"""Back up or restore an isolated PostgreSQL staging database."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

import database
import observability
from business import APP_ENV
from staging_migrate import manifest, postgres_schema


def invoke(tool, args, config):
    env = {key: value for key, value in os.environ.items() if not key.startswith("PG")}
    env.update(PGHOST=config["host"], PGPORT=config["port"], PGUSER=config["user"],
               PGDATABASE=config["dbname"], PGPASSFILE="/dev/null", PGCONNECT_TIMEOUT="5")
    subprocess.run([tool, *args], env=env, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   timeout=600)


def checksum(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def facts(db, *, include_schema=False, omit_signing_key=False):
    tables = postgres_schema(db)
    if omit_signing_key:
        del tables["notification_local_settings"]
    data = manifest(db, tables)
    if omit_signing_key:
        data["tables"]["notification_local_settings"] = [0, hashlib.sha256(b"").hexdigest()]
    if include_schema:
        statements = (
            "SELECT table_name,column_name,data_type,is_nullable,column_default FROM information_schema.columns "
            "WHERE table_schema=current_schema() ORDER BY table_name,ordinal_position",
            "SELECT indexname,indexdef FROM pg_indexes WHERE schemaname=current_schema() ORDER BY indexname",
            "SELECT relname,conname,pg_get_constraintdef(pg_constraint.oid) AS definition "
            "FROM pg_constraint JOIN pg_class ON conrelid=pg_class.oid "
            "WHERE connamespace=current_schema()::regnamespace ORDER BY relname,conname",
        )
        catalog = [[dict(row) for row in db.execute(query)] for query in statements]
        data["schema_sha256"] = hashlib.sha256(json.dumps(catalog, sort_keys=True).encode()).hexdigest()
    # JSON uses arrays for each table's count and digest.
    return json.loads(json.dumps(data, sort_keys=True))


def verify_schema(db):
    if (database.migration_versions(db) != {path.name for path in database.migration_paths()}
            or db.execute("SELECT 1 FROM pg_constraint WHERE connamespace=current_schema()::regnamespace "
                          "AND NOT convalidated").fetchone()
            or db.execute("SELECT 1 FROM pg_namespace WHERE nspname NOT IN ('public','information_schema') "
                          "AND left(nspname,3) <> 'pg_'").fetchone()):
        raise ValueError("Migration versions or constraint validation do not match.")


def backup(archive, metadata, config, *, omit_signing_key=False, bin_dir=None):
    created = []
    try:
        for path in (archive, metadata):
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            created.append(path)
            os.close(fd)
        with database.transaction() as db:
            verify_schema(db)
            snapshot = db.execute("SELECT pg_export_snapshot() AS snapshot").fetchone()["snapshot"]
            tool = str(bin_dir / "pg_dump") if bin_dir else "pg_dump"
            exclusions = ["--exclude-table-data=public.notification_local_settings"] if omit_signing_key else []
            invoke(tool, ["--format=custom", "--no-owner", "--no-privileges", *exclusions,
                               "--no-password", "--snapshot", snapshot, "--file", str(archive)], config)
            payload = facts(db, include_schema=omit_signing_key, omit_signing_key=omit_signing_key)
        verified_at = int(time.time())
        digest = checksum(archive)
        metadata.write_text(json.dumps({"database": config["dbname"], "archive_sha256": digest,
                                        "verified_at": verified_at,
                                        "manifest": payload}, sort_keys=True))
    except BaseException:
        for path in created:
            path.unlink()
        raise
    if not omit_signing_key:
        observability.staging_recovery_verified("backup", verified_at, digest)


def restore(archive, metadata, config):
    payload = json.loads(metadata.read_text())
    if config["dbname"] == payload["database"] or checksum(archive) != payload["archive_sha256"]:
        raise ValueError("Use a fresh destination and a verified archive.")
    with database.transaction(write=True) as db:
        if db.execute("SELECT 1 FROM pg_class JOIN pg_namespace ON relnamespace=pg_namespace.oid "
                      "WHERE nspname=current_schema() LIMIT 1").fetchone():
            raise ValueError("Destination is occupied.")
        invoke("pg_restore", ["--single-transaction", "--no-owner", "--no-privileges", "--no-password",
                              "--dbname", config["dbname"], "--", str(archive)], config)
        verify_schema(db)
        if facts(db) != payload["manifest"]:
            raise ValueError("Restored rows, documents or financial totals differ. Keep the database offline.")
    observability.staging_recovery_verified("restore", int(time.time()), payload["archive_sha256"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("backup", "restore"))
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    try:
        if APP_ENV != "staging":
            raise ValueError("Use APP_ENV=staging.")
        config = database.private_postgres(database.DATABASE_URL)
        umask = os.umask(0o077)
        try:
            action = backup if args.action == "backup" else restore
            action(args.archive, args.archive.with_suffix(args.archive.suffix + ".json"), config)
        finally:
            os.umask(umask)
    except Exception as error:
        kind = type(error).__name__
        parser.exit(1, f"Staging {args.action} failed ({kind}). Keep the target offline.\n")
    print(f"Staging {args.action} verified.")


if __name__ == "__main__":
    main()

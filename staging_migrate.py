"""Copy a synthetic SQLite fixture into an empty local PostgreSQL staging database."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3

import database
from business import APP_ENV, ROOT

FIXTURES = ROOT / "var" / "staging" / "fixtures"
SEEDED = ("calendar_defaults", "deposit_settings")
SMTP_SETTINGS = "local_smtp_settings"


def fixture_path(raw):
    path = Path(raw).resolve(strict=True)
    active = Path(database.DB_PATH)
    if (not path.is_relative_to(FIXTURES.resolve()) or not path.is_file() or path.stat().st_nlink != 1
            or any(candidate.exists() and path.samefile(candidate)
                   for candidate in (active, ROOT / "var" / "musical-tables.sqlite3"))):
        raise ValueError("Source must be a standalone disposable SQLite fixture under var/staging/fixtures.")
    return path


def identifier(name):
    if not re.fullmatch(r"[a-z_][a-z0-9_]*", name):
        raise ValueError("Unexpected SQL identifier in fixture schema.")
    return '"' + name + '"'


def sqlite_schema(source):
    tables = {}
    for row in source.execute("SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%'"):
        name = row["name"]
        quoted = identifier(name)
        columns = tuple(col["name"] for col in source.execute(f"PRAGMA table_info({quoted})"))
        parents = {fk["table"] for fk in source.execute(f"PRAGMA foreign_key_list({quoted})")} - {name}
        tables[name] = (columns, parents)
    return tables


def table_order(tables):
    pending = set(tables)
    while pending:
        ready = sorted(name for name in pending if tables[name][1] <= set(tables) - pending)
        if not ready:
            raise ValueError("Unsupported cross-table dependency in fixture.")
        yield from ready
        pending.difference_update(ready)


def postgres_schema(db):
    tables = {}
    for row in db.execute("SELECT table_name,column_name FROM information_schema.columns "
                          "WHERE table_schema=current_schema() ORDER BY ordinal_position"):
        tables.setdefault(row["table_name"], []).append(row["column_name"])
    return {table: tuple(columns) for table, columns in tables.items()}


def column_list(columns):
    return ",".join(map(identifier, columns))


def normalized(value):
    return {"bytes_sha256": hashlib.sha256(value).hexdigest(), "length": len(value)} if isinstance(value, bytes) else value


def fingerprint(rows, columns):
    hashes = sorted(hashlib.sha256(json.dumps([normalized(row[col]) for col in columns],
                                             ensure_ascii=False, separators=(",", ":")).encode()).digest()
                    for row in rows)
    return len(hashes), hashlib.sha256(b"".join(hashes)).hexdigest()


def manifest(db, schema):
    checks = {}
    for name, columns in schema.items():
        rows = db.execute(f"SELECT {column_list(columns)} FROM {identifier(name)}")
        checks[name] = fingerprint(rows, columns)
    financial = {}
    for name, group, amounts in (
        ("orders", "currency", "SUM(total) AS total,SUM(deposit) AS deposit"),
        ("payments", "currency", "SUM(amount) AS amount"),
        ("financial_entries", "currency,kind", "SUM(amount) AS amount"),
    ):
        financial[name] = [dict(row) for row in db.execute(
            f"SELECT {group},COUNT(*) AS records,{amounts} FROM {name} GROUP BY {group} ORDER BY {group}")]
        for row in financial[name]:
            for key in row.keys() - {"currency", "kind"}:
                row[key] = int(row[key])
    return {"tables": checks, "financial": financial}


def imported_smtp_settings(source):
    rows = source.execute("SELECT * FROM local_smtp_settings").fetchall()
    if len(rows) != 1 or rows[0]["id"] != 1:
        raise ValueError("Restricted SMTP settings must contain exactly one singleton row.")
    # Import preferences, but treat approvals as environment-specific. History stays intact.
    return dict(rows[0], enabled=0, approval="")


def migrate(path, dry_run=False):
    if APP_ENV != "staging" or not database.DATABASE_URL:
        raise ValueError("Use APP_ENV=staging and an explicit private DATABASE_URL.")
    with closing(sqlite3.connect(f"{fixture_path(path).as_uri()}?mode=ro", uri=True)) as source:
        source.row_factory = sqlite3.Row
        source.execute("PRAGMA query_only = ON")
        source.execute("BEGIN")
        expected = {item.name for item in database.migration_paths()}
        if (source.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
                or source.execute("PRAGMA foreign_key_check").fetchone()
                or database.migration_versions(source) != expected):
            raise ValueError("SQLite integrity, foreign-key or migration history check failed.")
        schema = sqlite_schema(source)
        columns_by_table = {name: value[0] for name, value in schema.items()}
        baseline = manifest(source, columns_by_table)
        smtp_settings = imported_smtp_settings(source)
        baseline["tables"][SMTP_SETTINGS] = fingerprint((smtp_settings,), columns_by_table[SMTP_SETTINGS])
        with database.transaction(write=True) as target:
            if target.execute("SELECT 1 FROM pg_class JOIN pg_namespace ON relnamespace=pg_namespace.oid "
                              "WHERE nspname=current_schema() LIMIT 1").fetchone():
                raise ValueError("Destination schema is occupied. Use a fresh staging database.")
            database.apply_migrations(target)
            if columns_by_table != postgres_schema(target):
                raise ValueError("Source columns differ from the PostgreSQL migration schema.")
            for table in table_order(schema):
                if table == "schema_migrations":
                    continue
                name = identifier(table)
                columns = columns_by_table[table]
                fields = column_list(columns)
                if table in SEEDED or table == SMTP_SETTINGS:
                    target.execute(f"DELETE FROM {name}")
                rows = (smtp_settings,) if table == SMTP_SETTINGS else source.execute(f"SELECT {fields} FROM {name}")
                # One statement per table allows valid same-table references, including refunds and resends.
                with target.connection.cursor().copy(f"COPY {name} ({fields}) FROM STDIN") as copy:
                    for row in rows:
                        copy.write_row(tuple(row[column] for column in columns))
            if baseline != manifest(target, columns_by_table):
                raise ValueError("Destination row, binary or financial verification failed.")
            if dry_run:
                target.connection.rollback()
        return baseline


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    parser.add_argument("--synthetic-or-sanitized", action="store_true", required=True)
    parser.add_argument("--dry-run", action="store_true", help="Run the entire import and roll it back.")
    args = parser.parse_args()
    try:
        report = migrate(args.source, args.dry_run)
    except Exception as error:
        # Database exception details can contain business values. Report only the class.
        detail = f" ({error})" if type(error) is ValueError else ""
        parser.exit(1, f"Migration failed: {type(error).__name__}{detail}\n")
    print(json.dumps({"result": "verified rollback" if args.dry_run else "verified commit",
                      "counts": {name: facts[0] for name, facts in report["tables"].items()},
                      "financial": report["financial"]}, sort_keys=True))


if __name__ == "__main__":
    main()

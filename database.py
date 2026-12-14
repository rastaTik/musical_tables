import os
import json
from hashlib import sha256
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from business import ROOT, STAGING

DATABASE_URL = os.getenv("DATABASE_URL")
DB_PATH = os.getenv("SQLITE_PATH", str(ROOT / "var" / "musical-tables.sqlite3"))
DB_SCHEMA = None  # Isolated test schemas.


def private_postgres(url):
    """Require an explicit private staging database over an owner-only socket."""
    from psycopg.conninfo import conninfo_to_dict

    config = conninfo_to_dict(url or "")
    host = Path(config.get("host", ""))
    port = config.get("port", "")
    if (set(config) != {"host", "port", "dbname", "user"} or not host.is_absolute()
            or not host.is_dir() or host.stat().st_uid != os.getuid() or host.stat().st_mode & 0o077
            or not re.fullmatch(r"staging_[a-z0-9_]+", config.get("dbname", ""))
            or not port.isdecimal() or not 1 <= int(port) <= 65535):
        raise ValueError("Use an explicit staging_* database and an owner-only PostgreSQL Unix socket.")
    socket = host / f".s.PGSQL.{port}"
    if not socket.is_socket() or socket.stat().st_uid != os.getuid():
        raise ValueError("Private PostgreSQL socket is unavailable.")
    return config


class Database:
    def __init__(self, connection):
        self.connection = connection

    def execute(self, query, values=()):
        if not isinstance(self.connection, sqlite3.Connection):
            query = query.replace("?", "%s")
        return self.connection.execute(query, values)


@contextmanager
def transaction(write=False):
    postgres = bool(DATABASE_URL) or STAGING
    if postgres:
        import psycopg
        from psycopg.rows import dict_row
        if DB_SCHEMA and not re.fullmatch(r"[a-z][a-z0-9_]*", DB_SCHEMA):
            raise ValueError("Invalid test schema.")
        dsn = DATABASE_URL
        if STAGING:
            dsn = psycopg.conninfo.make_conninfo(**private_postgres(dsn), hostaddr="", passfile="/dev/null/no-pgpass")
        schema = DB_SCHEMA or "public"
        connection = psycopg.connect(dsn, row_factory=dict_row, connect_timeout=5,
                                     options=f"-c search_path={schema} -c statement_timeout=30000 -c lock_timeout=10000")
    else:
        try:
            fd = os.open(DB_PATH, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(fd)
        connection = sqlite3.connect(DB_PATH, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
    try:
        db = Database(connection)
        if postgres:
            if write:
                db.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
            else:
                db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            if STAGING and db.execute("SHOW listen_addresses").fetchone()["listen_addresses"]:
                raise ValueError("Staging PostgreSQL must have TCP disabled.")
            if write:
                db.execute("SELECT pg_advisory_xact_lock(812439017)")
        else:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield db
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    finally:
        connection.close()


def migration_paths():
    folder = ROOT / "migrations"
    manifest = json.loads((folder / "checksums.json").read_text())
    canonical, alternates = manifest["canonical"], manifest["local_alternates"]
    files = {p.relative_to(folder).as_posix(): p for p in folder.rglob("*.sql")}
    if set(files) - canonical.keys() - alternates.keys() or canonical.keys() - files.keys():
        raise ValueError("Migration files do not match the checksum manifest.")
    paths = {}
    for name, expected in canonical.items():
        path = files[name]
        if sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(f"Migration checksum mismatch: {name}")
        if path.name in paths:
            raise ValueError(f"Duplicate canonical migration: {path.name}")
        paths[path.name] = path
    for name, expected in alternates.items():
        if name in files:
            path = files[name]
            if sha256(path.read_bytes()).hexdigest() != expected or path.name not in paths:
                raise ValueError(f"Local migration checksum mismatch: {name}")
            paths[path.name] = path
    return [paths[name] for name in sorted(paths)]


def migration_versions(db):
    return {row["version"] for row in db.execute("SELECT version FROM schema_migrations")}


def apply_migrations(db):
    db.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY)")
    paths = migration_paths()
    applied = migration_versions(db)
    if applied != {path.name for path in paths[:len(applied)]}:
        raise ValueError("Database migration history is not a supported prefix.")
    for path in paths[len(applied):]:
        for statement in path.read_text().split(";"):
            if statement.strip():
                db.execute(statement)
        db.execute("INSERT INTO schema_migrations VALUES (?)", (path.name,))


def migrate():
    if not (DATABASE_URL or STAGING):
        Path(DB_PATH).parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with transaction(write=True) as db:
        apply_migrations(db)


def ready():
    with transaction() as db:
        return migration_versions(db) == {path.name for path in migration_paths()}

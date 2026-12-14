"""Build and verify encrypted, application-scoped recovery archives."""
from contextlib import closing, contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import stat
import subprocess
import tarfile
import time

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

import database
import observability
import staging_backup
from business import ROOT
from staging_migrate import manifest, sqlite_schema

MAGIC = b"MTBACKUP\x01"
BLOCK = 1024 * 1024
ASSET = re.compile(r"public/[a-z0-9][a-z0-9_.-]*\.(?:jpg|jpeg|png|webp)")
JOB_ID = re.compile(r"[a-f0-9]{32}")
PAYLOAD = {"sqlite": "database.sqlite3", "postgres": "database.dump"}
SIGNING = "notification_local_settings"
EMPTY = [0, sha256(b"").hexdigest()]
EXTERNAL = "UPDATE local_smtp_settings SET enabled=0,approval='' WHERE id=1"


class RecoveryError(Exception):
    """An operator-facing error containing a fixed category only."""


def key_status():
    try:
        key()
    except (RecoveryError, OSError):
        return False
    return True


def key():
    path = Path(os.getenv("BACKUP_KEY_FILE", ""))
    if not path.is_absolute():
        raise RecoveryError("key")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        info = os.fstat(stream.fileno())
        value = stream.read(33) if stat.S_ISREG(info.st_mode) else b""
        if info.st_uid != os.getuid() or info.st_nlink != 1 or info.st_mode & 0o077 or len(value) != 32:
            raise RecoveryError("key")
        return value


def transform(source, target, secret, *, decrypt=False):
    """Stream AES-256-GCM. Callers only inspect plaintext after tag verification."""
    with source.open("rb") as origin, os.fdopen(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as output:
        if decrypt:
            prefix = origin.read(len(MAGIC) + 12)
            extent = source.stat().st_size - len(prefix) - 16
            if len(prefix) != len(MAGIC) + 12 or not prefix.startswith(MAGIC) or extent <= 0:
                raise RecoveryError("integrity")
            origin.seek(-16, os.SEEK_END)
            cipher = Cipher(algorithms.AES(secret), modes.GCM(prefix[len(MAGIC):], origin.read(16))).decryptor()
            origin.seek(len(prefix))
        else:
            nonce = secrets.token_bytes(12)
            prefix, extent = MAGIC + nonce, source.stat().st_size
            cipher = Cipher(algorithms.AES(secret), modes.GCM(nonce)).encryptor()
            output.write(prefix)
        cipher.authenticate_additional_data(prefix)
        while extent:
            data = origin.read(min(BLOCK, extent))
            if not data:
                raise RecoveryError("integrity")
            output.write(cipher.update(data))
            extent -= len(data)
        try:
            output.write(cipher.finalize())
        except InvalidTag as error:
            raise RecoveryError("integrity") from error
        if not decrypt:
            output.write(cipher.tag)
        output.flush()
        os.fsync(output.fileno())


def digest(path):
    return {"size": path.stat().st_size, "sha256": staging_backup.checksum(path)}


def assets(root):
    approved = {"public/placeholder.png"}
    for row in json.loads((root / "IMAGE_MANIFEST.json").read_text()):
        approved.update(row[name] for name in ("derivative", "smallDerivative") if name in row)
    if not all(ASSET.fullmatch(name) for name in approved):
        raise RecoveryError("media")
    return sorted(approved)


def copy_assets(root, destination):
    try:
        for name in assets(root):
            source = root / name
            if source.is_symlink() or not source.is_file():
                raise RecoveryError("media")
            target = destination / name
            target.parent.mkdir(mode=0o700, exist_ok=True)
            shutil.copyfile(source, target)
    except OSError as error:
        raise RecoveryError("media") from error


def migrations():
    return {path.name: staging_backup.checksum(path) for path in database.migration_paths()}


def check_compatibility(recorded):
    catalog = json.loads((ROOT / "migrations" / "checksums.json").read_text())
    accepted = {}
    for name, fingerprint in (catalog["canonical"] | catalog["local_alternates"]).items():
        accepted.setdefault(Path(name).name, set()).add(fingerprint)
    if (not isinstance(recorded, dict) or set(recorded) != set(migrations())
            or any(not isinstance(value, str) or value not in accepted[name] for name, value in recorded.items())):
        raise RecoveryError("schema")


def sqlite_facts(connection):
    connection.row_factory = sqlite3.Row
    if (connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
            or connection.execute("PRAGMA foreign_key_check").fetchone()
            or database.migration_versions(connection) != set(migrations())):
        raise RecoveryError("schema")
    columns = {name: info[0] for name, info in sqlite_schema(connection).items()}
    definition = [tuple(row) for row in connection.execute(
        "SELECT type,name,tbl_name,sql FROM sqlite_schema WHERE sql IS NOT NULL ORDER BY type,name")]
    result = manifest(connection, columns)
    result["schema_sha256"] = sha256(json.dumps(definition).encode()).hexdigest()
    return json.loads(json.dumps(result))


def sqlite_snapshot(source, target):
    deadline = time.monotonic() + 600

    def progress(*_):
        if time.monotonic() > deadline:
            raise RecoveryError("snapshot")

    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)) as origin:
        with closing(sqlite3.connect(target)) as snapshot:
            origin.backup(snapshot, pages=256, progress=progress, sleep=.05)
            snapshot.execute("PRAGMA journal_mode=DELETE")
            snapshot.execute("PRAGMA secure_delete=ON")
            snapshot.execute("DELETE FROM notification_local_settings")
            snapshot.commit()
            snapshot.execute("VACUUM")
            return sqlite_facts(snapshot)


def engine():
    return "postgres" if database.DATABASE_URL else "sqlite"


def bin_dir():
    path = Path(os.getenv("BACKUP_PG_BIN", ""))
    if not path.is_absolute() or any(not os.access(path / item, os.X_OK) for item in ("pg_dump", "pg_restore")):
        raise RecoveryError("tools")
    return path


def postgres_config():
    return database.private_postgres(database.DATABASE_URL)


def postgres_snapshot(target):
    metadata = target.with_suffix(".json")
    staging_backup.backup(target, metadata, postgres_config(), omit_signing_key=True, bin_dir=bin_dir())
    try:
        return json.loads(metadata.read_text())["manifest"]
    finally:
        metadata.unlink()


def pg_admin(config):
    import psycopg
    return psycopg.connect(**dict(config, dbname="postgres"), hostaddr="", passfile="/dev/null/no-pgpass",
                           connect_timeout=5, autocommit=True, options="-c statement_timeout=30000")


def target_name(job):
    if not JOB_ID.fullmatch(job):
        raise RecoveryError("destination")
    return "staging_recovery_" + job


def drop_destination(job, config):
    from psycopg import sql
    name = target_name(job)
    if name == config["dbname"]:
        raise RecoveryError("destination")
    with pg_admin(config) as owner:
        owner.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))


@contextmanager
def postgres_destination(job):
    from psycopg import rows, sql
    import psycopg
    config = postgres_config()
    name = target_name(job)
    if name == config["dbname"]:
        raise RecoveryError("destination")
    with pg_admin(config) as owner:
        owner.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(sql.Identifier(name)))
    target = dict(config, dbname=name)
    try:
        yield target, psycopg.connect(**target, hostaddr="", passfile="/dev/null/no-pgpass", row_factory=rows.dict_row,
                                      connect_timeout=5, options="-c statement_timeout=30000")
    finally:
        drop_destination(job, config)


def postgres_restore(payload, expected, job, export=None):
    with postgres_destination(job) as (config, connection), connection:
        tools = bin_dir()
        staging_backup.invoke(str(tools / "pg_restore"), ["--single-transaction", "--no-owner", "--no-privileges",
                                                         "--no-password", "--dbname", config["dbname"], "--",
                                                         str(payload)], config)
        db = database.Database(connection)
        staging_backup.verify_schema(db)
        if staging_backup.facts(db, include_schema=True) != expected or expected["tables"][SIGNING] != EMPTY:
            raise RecoveryError("restore")
        quarantine(db)
        connection.commit()
        if export is not None:
            staging_backup.invoke(str(tools / "pg_dump"), ["--format=custom", "--no-owner", "--no-privileges",
                                                           "--no-password", "--file", str(export)], config)


def quarantine(db):
    db.execute(EXTERNAL)
    db.execute("DELETE FROM administrator_sessions")
    db.execute("DELETE FROM administrator_resets")
    db.execute("DELETE FROM administrator_mfa_pending")
    db.execute("DELETE FROM local_smtp_checkout_tokens")
    approval = db.execute("SELECT enabled,approval FROM local_smtp_settings").fetchone()
    if tuple(approval.values() if isinstance(approval, dict) else approval) != (0, ""):
        raise RecoveryError("restore")


def git_revision():
    try:
        result = subprocess.run(["git", "rev-parse", "--verify", "HEAD"], cwd=ROOT, capture_output=True,
                                text=True, timeout=3, check=True).stdout.strip()
        return result if re.fullmatch(r"[a-f0-9]{40}", result) else None
    except (OSError, subprocess.SubprocessError):
        return None


def fsync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def build(work, target, secret, version, *, root=ROOT):
    kind = engine()
    contents = work / "contents"
    contents.mkdir(mode=0o700)
    payload = contents / PAYLOAD[kind]
    facts = postgres_snapshot(payload) if kind == "postgres" else sqlite_snapshot(Path(database.DB_PATH), payload)
    copy_assets(root, contents)
    files = {name: digest(contents / name) for name in (PAYLOAD[kind], *assets(root))}
    metadata = {"format": 1, "engine": kind, "migrations": migrations(), "version": version,
                "scope": observability.database_scope(),
                "revision": git_revision(), "created": int(time.time()), "facts": facts, "files": files}
    (contents / "manifest.json").write_text(json.dumps(metadata, sort_keys=True))
    plain = work / "backup.tar"
    with tarfile.open(plain, "x") as bundle:
        for name in ("manifest.json", *files):
            bundle.add(contents / name, arcname=name, recursive=False)
    encrypted = work / "sealed"
    transform(plain, encrypted, secret)
    # Authenticate and hash-check the completed ciphertext before exposing the final filename.
    verify(work / "publication", encrypted, secret, root=root)
    os.link(encrypted, target)
    fsync_directory(target.parent)
    return metadata


def verify(work, archive, secret, *, root=ROOT):
    work.mkdir(mode=0o700)
    plain = work / "verified.tar"
    transform(archive, plain, secret, decrypt=True)
    output = work / "contents"
    output.mkdir(mode=0o700)
    with tarfile.open(plain, "r:") as bundle:
        item = bundle.next()
        if item is None or item.name != "manifest.json" or not item.isfile() or item.size > BLOCK:
            raise RecoveryError("integrity")
        metadata = json.load(bundle.extractfile(item))
        if metadata["format"] != 1 or metadata["engine"] not in PAYLOAD:
            raise RecoveryError("integrity")
        check_compatibility(metadata["migrations"])
        remaining = set(metadata["files"])
        payload = PAYLOAD[metadata["engine"]]
        if remaining != {payload, *assets(root)}:
            raise RecoveryError("media")
        while (item := bundle.next()) is not None:
            if item.name not in remaining or not item.isfile() or item.size != metadata["files"][item.name]["size"]:
                raise RecoveryError("integrity")
            destination = output / item.name
            destination.parent.mkdir(mode=0o700, exist_ok=True)
            with bundle.extractfile(item) as source, destination.open("xb") as target:
                shutil.copyfileobj(source, target, length=BLOCK)
            if digest(destination) != metadata["files"][item.name]:
                raise RecoveryError("integrity")
            remaining.remove(item.name)
        if remaining:
            raise RecoveryError("integrity")
    plain.unlink()
    return metadata, output


def restore(work, archive, secret, job, *, export=None):
    metadata, output = verify(work, archive, secret)
    kind, expected = metadata["engine"], metadata["facts"]
    if kind != engine():
        raise RecoveryError("schema")
    payload = output / PAYLOAD[kind]
    if kind == "sqlite":
        with closing(sqlite3.connect(payload)) as connection:
            if sqlite_facts(connection) != expected or expected["tables"][SIGNING] != EMPTY:
                raise RecoveryError("restore")
            with connection:
                quarantine(connection)
        if export is not None:
            shutil.copyfile(payload, export / PAYLOAD[kind])
    else:
        postgres_restore(payload, expected, job, export / PAYLOAD[kind] if export is not None else None)
    if export is not None:
        (export / PAYLOAD[kind]).chmod(0o600)
        shutil.copytree(output / "public", export / "public")
    return metadata

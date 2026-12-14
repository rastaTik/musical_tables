"""Exercise recovery on disposable HTTP and database fixtures only."""
from contextlib import closing, contextmanager
import os
from pathlib import Path
import shutil
import sqlite3
import sys
from tempfile import TemporaryDirectory
from urllib.request import HTTPCookieProcessor, build_opener
from unittest.mock import patch

import admin_auth
import database
import observability
import recovery
import recovery_archive as archive
from system_http_check import local_site, request

OWNER = "system-admin@example.test"
PASSWORD = "isolated system password"


@contextmanager
def recovery_fixture(source):
    with TemporaryDirectory() as scratch:
        folder = Path(scratch)
        monitor_dir = folder/"monitor"
        monitor_dir.mkdir(mode=0o700)
        copied = folder/"synthetic.sqlite3"
        shutil.copyfile(source, copied)
        key = folder/"key"
        key.touch(mode=0o600)
        key.write_bytes(os.urandom(32))
        with patch.multiple(database, DB_PATH=str(copied), DATABASE_URL=None), patch.dict("os.environ", {
             "SYSTEM_OBSERVABILITY_DIR":str(monitor_dir), "BACKUP_KEY_FILE":str(key), "BACKUP_MIN_FREE_MB":"1"}):
            with database.transaction(write=True) as db:
                admin_auth.audit_security(db, None, "login_success", admin_auth.clock())
            monitor = observability.Monitor(monitor_dir, expected_workers=())
            with patch.object(observability, "ACTIVE", monitor), local_site(workers=False) as origin:
                yield origin, recovery.service(), monitor


def client(origin, mail=None):
    jar = build_opener(HTTPCookieProcessor())
    if mail:
        assert request(origin, jar, "/admin/login?lang=en", {"email":mail,"password":PASSWORD})[0] == 200
    return jar


def measure(runner):
    with runner.state() as state:
        rows = state["history"]
    build = next(item for item in rows if item["action"] == "backup" and item["outcome"] == "success")
    restore = next(item for item in rows if item["action"] == "restore" and item["outcome"] == "success")
    print(f'PASS {build["engine"]} bundle {build["size"]} bytes, backup {build["seconds"]:.3f} s, '
          f'isolated restore {restore["seconds"]:.3f} s', flush=True)
    return build, restore


def run(source):
    with recovery_fixture(source) as (origin, runner, monitor):
        owner = client(origin, OWNER)
        for role in ("admin", "staff", None):
            account = client(origin, f"system-{role}-role@example.test" if role else None)
            if role:
                assert request(origin, account, recovery.PATH)[0] == 403
            assert request(origin, account, recovery.PATH, {"action":"backup","confirmed":"1"})[0] == (403 if role else 401)
        page = request(origin, owner, recovery.PATH)[2]
        assert b"Backup Center" in page
        assert b"<dt>Backup worker</dt><dd>Disabled</dd>" in page
        assert b"<dt>Current database schema</dt><dd>016_observability_indexes.sql</dd>" in page
        assert b"No backup recorded" in page and b"No restore verified" in page
        with patch.object(admin_auth, "clock", return_value=admin_auth.clock()+admin_auth.RECENT_SECONDS):
            assert request(origin, owner, recovery.PATH, {"action":"backup","confirmed":"1"})[0] == 403
        assert request(origin, owner, recovery.PATH, {"action":"backup","confirmed":"1"},
                       origin_override="https://unrelated.example.test")[0] == 403
        assert request(origin, owner, recovery.PATH, {"action":"backup"})[0] == 422
        assert request(origin, owner, recovery.PATH, {"action":"backup","confirmed":"1"})[0] == 200
        assert runner.tick()
        with runner.state() as state:
            identifier = state["history"][0]["id"]
        assert request(origin, owner, recovery.PATH, {"action":"restore","archive":"../fixture","confirmed":"1"})[0] == 422
        assert request(origin, owner, recovery.PATH, {"action":"restore","archive":identifier,"confirmed":"1"})[0] == 200
        assert runner.tick()
        build, restore = measure(runner)
        assert monitor.snapshot(force=True)["restore"] == restore["finished"]
        health = request(origin, owner, "/admin/system-health")[2]
        assert b"Last verified restore" in health and b"Unknown UTC" not in health
        assert "Operational backup · current database".encode() in health
        page = request(origin, owner, recovery.PATH)[2]
        assert b"<dt>Archive schema</dt><dd>016</dd>" in page
        assert "Operational backup · current database".encode() in page
        assert str(runner.folder).encode() not in page
        with runner.state(write=True) as state:
            state["job"] = runner.new_job("backup", None, int(observability.time.time()))
            state["job"]["phase"] = "running"
        stamp = int(observability.time.time())
        observability.atomic_json(runner.monitor_dir/"backup.heartbeat.json",
                                  {"scope":observability.database_scope(), "running":True, "timestamp":stamp-120})
        with patch.object(monitor, "expected_workers", ("backup",)):
            monitor.snapshot(force=True)
            page = request(origin, owner, recovery.PATH)[2]
        assert b"<dt>Backup worker</dt><dd>Failed</dd>" in page
        assert b"Last recorded phase: running" in page
        with TemporaryDirectory() as scratch:
            meta, data = archive.verify(Path(scratch)/"verify", runner.bundle(build["id"]), archive.key())
            for table in ("financial_entries", "invoice_documents", "notification_attempts",
                          "notification_messages", "seasonal_media", "administrator_security_events"):
                assert meta["facts"]["tables"][table][0] > 0, table
            with closing(sqlite3.connect(data/"database.sqlite3")) as db:
                assert db.execute("SELECT COUNT(*) FROM notification_local_settings").fetchone() == (0,)
    print("PASS HTTP role, origin, recent auth, explicit confirmation, isolated restore, and dashboard checks", flush=True)


if __name__ == "__main__":
    run(Path(sys.argv[1]))

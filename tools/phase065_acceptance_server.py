"""Run the pinned Phase 6 application with business writes frozen."""
import json
from contextvars import ContextVar
import os
from pathlib import Path
import re
import signal
import sqlite3
import sys
from threading import Event

release, expected_db = map(Path, sys.argv[1:])
sys.path.insert(0, str(release))
import database
import observability
import recovery
import server
import stripe_test

AUTH_TABLES = {"administrator_limits", "administrator_sessions", "administrator_security_events"}
AUTH_UPDATES = {"administrator_accounts": {"password_hash"}, "administrator_mfa": {"last_step"}}
AUTH_POSTS = {"/admin/login", "/admin/logout"}
AUTH_CLEANUP = ContextVar("authentication_cleanup", default=None)


def recovery_factor(data):
    factor = data.get("factor", "").replace("-", "").strip().lower()
    return re.fullmatch(r"[a-f0-9]{32}", factor) is not None


def authorize(action, table, column, schema, trigger):
    if action in (sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE):
        if schema != "main" or trigger:
            return sqlite3.SQLITE_DENY
        if table in AUTH_TABLES:
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_UPDATE and column in AUTH_UPDATES.get(table, ()):
            return sqlite3.SQLITE_OK
        if (action == sqlite3.SQLITE_DELETE and AUTH_CLEANUP.get() == "recovery"
                and table in ("administrator_recovery_codes", "administrator_resets", "administrator_mfa_pending")):
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_DELETE and table == "administrator_mfa_pending" and AUTH_CLEANUP.get() == "reauth":
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY
    if action in (sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH, sqlite3.SQLITE_ALTER_TABLE):
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


connect = sqlite3.connect


def guarded_connect(path, *args, **kwargs):
    if Path(path).resolve() != expected_db:
        raise RuntimeError("Unexpected database path")
    connection = connect(path, *args, **kwargs)
    connection.set_authorizer(authorize)
    return connection


class AcceptanceHandler(server.Handler):
    def do_POST(self):
        if self.path_only in AUTH_POSTS or self.path_only == "/admin/security":
            return super().do_POST()
        self.json(423, {"error": "owner_acceptance_write_freeze"})

    def auth_post(self, path, data):
        if path != "/admin/login" or not recovery_factor(data):
            return super().auth_post(path, data)
        marker = AUTH_CLEANUP.set("recovery")
        try:
            return super().auth_post(path, data)
        finally:
            AUTH_CLEANUP.reset(marker)

    def security_post(self, data):
        if data.get("action") != "reauth" or not {"action", "password"} <= data.keys() <= {"action", "password", "factor"}:
            return self.json(423, {"error": "owner_acceptance_write_freeze"})
        marker = AUTH_CLEANUP.set("recovery" if recovery_factor(data) else "reauth")
        try:
            return super().security_post(data)
        finally:
            AUTH_CLEANUP.reset(marker)


def main(*, allow_operational_schedule=False):
    if (Path(server.__file__).resolve().parent != release or Path(database.DB_PATH).resolve() != expected_db
            or database.DATABASE_URL or server.APP_ENV != "development" or stripe_test.SECRET or stripe_test.SIGNING_SECRET
            or os.environ.get("CUSTOMER_MAIL_WORKER") != "0" or os.environ["PORT"] not in ("8000", "18000")
            or stripe_test.BASE_URL != "http://127.0.0.1:" + os.environ["PORT"]):
        raise RuntimeError("Unsafe startup configuration")
    sqlite3.connect = guarded_connect
    if not database.ready():
        raise RuntimeError("Unexpected migration state")
    with database.transaction() as db:
        actual_db = next(row["file"] for row in db.execute("PRAGMA database_list") if row["name"] == "main")
        settings = db.execute("SELECT enabled, approval FROM local_smtp_settings WHERE id=1").fetchone()
        if Path(actual_db).resolve() != expected_db or any(settings):
            raise RuntimeError("Unsafe database state")
        for sql in ("UPDATE orders SET status=status WHERE 0", "DELETE FROM financial_entries WHERE 0"):
            try:
                db.execute(sql)
            except sqlite3.DatabaseError as error:
                if error.sqlite_errorcode != sqlite3.SQLITE_AUTH:
                    raise
            else:
                raise RuntimeError("Business write guard failed")
    with recovery.service().state() as state:
        scheduled = state["settings"]["enabled"]
        if not allow_operational_schedule and (scheduled or state["job"]):
            raise RuntimeError("Backup state is active")
    monitor = observability.configure(expected_workers=())
    stop = Event()
    def interrupt(signum, frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, interrupt)
    with server.LocalServer(("127.0.0.1", int(os.environ["PORT"])), AcceptanceHandler) as http:
        thread = monitor.start_sampler(stop)
        print(json.dumps({"pid": os.getpid(), "source_fingerprint": monitor.version,
                          "python": sys.version.split()[0], "sqlite": sqlite3.sqlite_version,
                          "database": actual_db, "migration_count": len(monitor.expected_migrations),
                          "bind": list(http.server_address), "business_write_guard": True,
                          "workers": [], "external_smtp": False, "automatic_backups": scheduled,
                          "payment_credentials": False, "environment": server.APP_ENV}), flush=True)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            stop.set()
            thread.join(timeout=5)


if __name__ == "__main__":
    main()

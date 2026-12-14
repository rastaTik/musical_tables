"""Disposable HTTP verification for redacted telemetry and administrative boundaries."""
from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from urllib.request import HTTPCookieProcessor, Request, build_opener
from unittest.mock import patch

import admin_auth
import database
import observability as obs
from operations import create_booking, now
from server import Handler
from system_http_check import local_site, request
from test_core import test_order

PASSWORD = "isolated observability fixture password"
OWNER = "observer@example.test"


@contextmanager
def fixture(directory):
    directory = Path(directory)
    telemetry = directory / "logs"
    telemetry.mkdir(mode=0o700)
    with patch.multiple(database, DATABASE_URL=None, DB_PATH=str(directory/"fixture.sqlite3")):
        database.migrate()
        admin_auth.bootstrap(OWNER, PASSWORD)
        token = admin_auth.login(OWNER, PASSWORD, "127.0.0.1")
        owner = admin_auth.account_for(token)["id"]
        for role in ("admin", "staff"):
            admin_auth.manage_account(owner, "", role + "@example.test", role, True, PASSWORD)
        create_booking(test_order(locale="en"))
        with database.transaction(write=True) as db:
            db.execute("UPDATE notification_jobs SET created=?", (now()-600,))
        monitor = obs.Monitor(telemetry)
        monitor.pulse("invoice")
        obs.atomic_json(telemetry/"notification.heartbeat.json",
                        {"timestamp":now()-360, "running":True, "scope":obs.database_scope()})
        monitor.event("invoice", "info", "worker_started")
        with patch.object(obs, "ACTIVE", monitor), local_site(workers=False) as origin:
            yield origin, monitor


def make_client():
    return build_opener(HTTPCookieProcessor())


def run():
    with TemporaryDirectory() as scratch, fixture(scratch) as (origin, monitor):
        anonymous, owner, admin, staff = (make_client() for _ in range(4))
        for client, address in ((owner, OWNER), (admin,"admin@example.test"), (staff,"staff@example.test")):
            assert request(origin, client, "/admin/login?lang=en", {"email":address,"password":PASSWORD})[0] == 200
        for path in ("/admin/system-health", "/admin/system-health?view=partial", "/admin/system-logs"):
            assert b"data-auth-form" in request(origin, anonymous, path)[2]
            for client in (admin, staff):
                assert request(origin, client, path)[0] == 403
        assert request(origin, owner, "/admin/system-logs", {"request_id":"cc"*16})[0] == 403
        assert request(origin, owner, "/admin/system-logs", {"field":"value"},
                       origin_override="https://unrelated.example.test")[0] == 403
        with owner.open(Request(origin+"/robots.txt?fixture=private-local-context", headers={"X-Request-ID":"cc"*16})) as response:
            cid = response.headers["X-Request-ID"]
            assert obs.ID.fullmatch(cid) and cid != "cc"*16
        results, _ = monitor.logs.search(request_id=cid)
        assert results[0]["route"] == "/robots.txt"
        assert results[0]["status"] == 200
        assert "private-local-context" not in Path(monitor.logs.path("web")).read_text()
        status, _, body = request(origin, owner, "/admin/system-logs?request_id="+cid+"&severity=info&component=web")
        assert status == 200 and cid.encode() in body and b"/robots.txt" in body
        assert request(origin, owner, "/admin/system-health")[0] == 200
        _, _, body = request(origin, owner, "/admin/system-health?view=partial")
        assert b"Last heartbeat" in body and b"notification" not in body.split(b"<time>")[0]
        assert b"Email worker is not reporting" in body and b"SQLite" in body and b"016_" in body
        assert request(origin, anonymous, "/healthz")[0] == 200
        status, _, body = request(origin, anonymous, "/readyz")
        assert status == 200 and json.loads(body) == {"status":"degraded"}
        with patch("observability.database.transaction", side_effect=sqlite3.OperationalError("private fixture data")):
            monitor.snapshot(force=True)
            status, headers, body = request(origin, anonymous, "/readyz")
        assert status == 503 and json.loads(body) == {"status":"unavailable"}
        assert "Python" not in headers["Server"] and headers["Cache-Control"] == "no-store"
        monitor.snapshot(force=True)
        assert "database_unavailable" not in monitor.active_alerts
    print("PASS correlation, redaction, Super Admin read-only views, stale worker, aging queue and safe database-failure readiness")


if __name__ == "__main__":
    run()

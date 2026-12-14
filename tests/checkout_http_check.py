"""Exercise a lost booking reply and restart against a disposable local site."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Lock
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, Request, build_opener, urlopen
from unittest.mock import patch

import database
from server import Handler
from system_http_check import local_site
from test_core import test_order


def post(client, origin, path, payload, headers=None):
    request = Request(origin + path, json.dumps(payload).encode(),
                      {"Content-Type": "application/json", "Origin": origin, **(headers or {})})
    try:
        reply = client.open(request, timeout=12)
    except HTTPError as error:
        reply = error
    with reply:
        return reply.status, reply.headers, json.load(reply)


@contextmanager
def lose_first_response():
    original = Handler.respond
    gate, dropped = Lock(), []
    def respond(self, status, *args, **kwargs):
        if self.path_only == "/api/bookings" and status == 201:
            with gate:
                if not dropped:
                    dropped.append(True)
                    self.connection.shutdown(socket.SHUT_RDWR)
                    return
        return original(self, status, *args, **kwargs)
    with patch.object(Handler, "respond", respond):
        yield dropped


@contextmanager
def restart_site(port, path):
    origin = f"http://127.0.0.1:{port}"
    env = {"PATH": os.environ.get("PATH", os.defpath), "APP_ENV": "development",
           "PORT": str(port), "PUBLIC_URL": origin, "SQLITE_PATH": path, "CUSTOMER_MAIL_WORKER": "0"}
    server = subprocess.Popen([sys.executable, "server.py"], env=env, stdout=subprocess.DEVNULL)
    try:
        deadline = monotonic() + 8
        while monotonic() < deadline and server.poll() is None:
            try:
                with urlopen(origin + "/robots.txt", timeout=1) as reply:
                    assert reply.status == 200
                break
            except OSError:
                sleep(.05)
        else:
            raise AssertionError("Restarted checkout fixture did not listen")
        yield origin
    finally:
        server.terminate()
        server.wait(timeout=6)


def run():
    from http.client import RemoteDisconnected
    with TemporaryDirectory() as scratch, patch.multiple(database, DATABASE_URL=None,
                                                         DB_PATH=str(Path(scratch) / "checkout.sqlite3")):
        database.migrate()
        browser = build_opener(HTTPCookieProcessor())
        with local_site(workers=False) as origin, lose_first_response() as dropped:
            port = int(origin.rsplit(":", 1)[1])
            code, headers, session = post(browser, origin, "/api/checkout", {"action":"prepare"})
            cookie = headers["Set-Cookie"]
            assert code == 200 and "HttpOnly" in cookie and "SameSite=Strict" in cookie
            attempt = session["attempt"]
            body = test_order(locale="en")
            try:
                post(browser, origin, "/api/bookings", body, {"Checkout-Attempt":attempt})
            except RemoteDisconnected:
                assert dropped
            else:
                raise AssertionError("Expected a lost response after commit")
            with database.transaction() as db:
                assert db.execute("SELECT COUNT(*) AS n FROM orders").fetchone()["n"] == 1
        with restart_site(port, database.DB_PATH) as origin:
            alien = build_opener(HTTPCookieProcessor())
            assert post(alien, origin, "/api/checkout", {"action":"recover","reference":attempt})[0] == 409
            assert post(browser, origin, "/api/checkout", {"action":"recover","reference":attempt},
                        {"Origin":"https://foreign.example.test"})[0] == 403
            code, headers, recovered = post(browser, origin, "/api/checkout", {"action":"recover","reference":attempt})
            assert code == 200 and headers["Cache-Control"] == "no-store" and recovered["token"]
            assert post(browser, origin, "/api/bookings", body)[0] == 409
            assert post(browser, origin, "/api/bookings", {**body,"payment":"cash"}, {"Checkout-Attempt":attempt})[0] == 409
            code, _, retried = post(browser, origin, "/api/bookings", body, {"Checkout-Attempt":attempt})
            assert code == 201 and retried == {k: v for k,v in recovered.items() if k not in ("state","attempt")}
            class_body = test_order(key="los-angeles")
            class_attempt = {"Idempotency-Key": "21" * 32}
            for _ in range(2):
                code, _, registration = post(browser, origin, "/api/bookings", class_body, class_attempt)
                assert code == 201 and registration == {"status": "pending"}
            with database.transaction() as db:
                assert db.execute("SELECT COUNT(*) AS n FROM notification_jobs").fetchone()["n"] == 1
                assert db.execute("SELECT COUNT(*) AS n FROM class_registrations").fetchone()["n"] == 1
    print("PASS lost HTTP reply, server restart, authenticated recovery, CSRF and body-conflict isolation")


if __name__ == "__main__":
    run()

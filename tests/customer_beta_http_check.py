"""Process-level test of the real beta entry with a dedicated ordinary Admin."""
import hashlib
from http.cookiejar import CookieJar
from io import BytesIO
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
from threading import Event, Thread
import time
from contextlib import contextmanager
from urllib.request import Request, HTTPCookieProcessor, build_opener
from urllib.error import HTTPError
from unittest.mock import patch

from PIL import Image
import admin_auth
import database
from system_http_check import request, CampaignFixture, exercise_fulfillment
from test_booking_calendar import BookingCalendarTests

EMAIL = "customer-admin@example.test"
PASSWORD = "Dedicated beta acceptance password 572."


@contextmanager
def serving(env, origin):
    process = subprocess.Popen([sys.executable, "-m", "customer_beta", "serve"], env=env)
    stop = Event()
    rss = []
    def sample():
        while not stop.is_set():
            try:
                rss.append(int(subprocess.check_output(["/bin/ps", "-o", "rss=", "-p", str(process.pid)],
                                                       stderr=subprocess.DEVNULL)))
            except (ValueError, subprocess.CalledProcessError):
                pass
            stop.wait(.25)
    sampler = Thread(target=sample)
    sampler.start()
    try:
        for _ in range(100):
            if process.poll() is not None:
                raise RuntimeError(f"Beta stopped with {process.returncode}")
            try:
                if request(origin, build_opener(), "/readyz")[0] == 200:
                    break
            except OSError:
                pass
            time.sleep(.05)
        else:
            raise RuntimeError("Beta did not become ready")
        yield
    finally:
        stop.set()
        sampler.join(timeout=2)
        process.terminate()
        assert process.wait(timeout=40) == 0
        if rss:
            print(f"Peak sampled combined web and in-process workers RSS: {max(rss)/1024:.1f} MiB (macOS)")


def upload(origin, client, color):
    data = BytesIO()
    Image.new("RGB", (128, 128), color).save(data, "PNG")
    with client.open(Request(origin + "/admin/seasonal/upload", data.getvalue(),
                             {"Content-Type": "image/png", "Origin": origin}), timeout=5) as response:
        assert response.status == 201
        return json.load(response)["filename"]


def main():
    with tempfile.TemporaryDirectory(prefix="mt-customer-beta-") as raw:
        disk = Path(raw).resolve()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        origin = f"http://127.0.0.1:{port}"
        code = secrets.token_urlsafe(32)
        path = disk / "customer-beta.sqlite3"
        env = dict(PATH=os.defpath, APP_ENV="customer-beta", CUSTOMER_BETA_APPROVED="1", CUSTOMER_BETA_LOCAL="1",
                   CUSTOMER_BETA_DISK=str(disk), SQLITE_PATH=str(path), PUBLIC_URL=origin, PORT=str(port),
                   CUSTOMER_BETA_SESSION_KEY=secrets.token_hex(32),
                   CUSTOMER_BETA_INVITE_DIGESTS=hashlib.sha256(code.encode()).hexdigest())
        subprocess.run([sys.executable, "-m", "customer_beta", "initialize"], check=True, env=env)
        with patch.object(database, "DB_PATH", str(path)), patch.object(database, "DATABASE_URL", None):
            admin_auth.bootstrap("owner@example.test", "Separate synthetic owner password 542.")
            with database.transaction() as db:
                owner = db.execute("SELECT id FROM administrator_accounts WHERE role='super_admin'").fetchone()["id"]
            admin_auth.manage_account(owner, "", EMAIL, "admin", True, PASSWORD)
            with database.transaction() as db:
                assert db.execute("SELECT role FROM administrator_accounts WHERE email=?", (EMAIL,)).fetchone()["role"] == "admin"

            admin = build_opener(HTTPCookieProcessor(CookieJar()))
            customer = build_opener(HTTPCookieProcessor(CookieJar()))
            anonymous = build_opener()
            with serving(env, origin):
                for path in ("/en/", "/api/seasonal", "/admin/login"):
                    assert request(origin, anonymous, path)[0] == 403
                assert request(origin, anonymous, "/beta-access", {"code": code}, origin_override="http://foreign.test")[0] == 403
                for client in (admin, customer):
                    assert request(origin, client, "/beta-access", {"code": code})[0] == 200
                assert request(origin, admin, "/admin/login", {"email": EMAIL, "password": PASSWORD})[0] == 200
                for path in ("/admin/accounts", "/admin/backups", "/admin/system-health", "/admin/notifications/settings"):
                    assert request(origin, admin, path)[0] == 403
                for path in ("/admin/boards", "/admin/homepage", "/admin/seasonal", "/admin/orders",
                             "/admin/invoices", "/admin/payments", "/admin/notifications", "/admin/media"):
                    assert request(origin, admin, path)[0] == 200, path
                    assert request(origin, customer, path, {"action": "forbidden"})[0] == 401
                first = upload(origin, admin, "red")
                second = upload(origin, admin, "blue")
                assert request(origin, anonymous, "/" + first)[0] == 403
                assert request(origin, customer, "/" + first)[0] == 200

                fixture = CampaignFixture()
                fixture.setUp()
                item = fixture.item
                item.update(image=first, title={"hy": "Հատուկ առաջարկ", "en": "Beta offer", "ru": "Бета-предложение"})
                item["products"][0].update(name={"hy": "Տոնական", "en": "Beta product", "ru": "Праздничный"})
                item["products"][0]["variants"][0]["price"] = 17000
                result = request(origin, admin, "/admin/seasonal/new",
                                 {"configuration": json.dumps(item), "intent": "publish"})
                assert result[0] == 200, result[2]
                data = json.loads(request(origin, customer, "/api/seasonal")[2])
                offer = next(row for row in data["campaigns"] if row["title"]["en"] == "Beta offer")
                key = offer["id"]
                assert offer["image"] == first and key in [data["homepage_campaigns"]["hero"], *data["homepage_campaigns"]["featured"]]
                assert request(origin, admin, "/admin/media", {"image": first})[0] == 422
                item.update(id=key, image=second)
                assert request(origin, admin, f"/admin/seasonal/{key}",
                               {"configuration": json.dumps(item), "intent": "publish"})[0] == 200
                assert request(origin, admin, "/admin/media", {"image": first})[0] == 200
                assert request(origin, customer, "/" + first)[0] == 404

                from board_catalog import read_catalog
                with database.transaction() as db:
                    boards = read_catalog(db)
                boards["products"][0]["photos"] = [second]
                assert request(origin, admin, "/admin/boards", {"configuration": json.dumps(boards)})[0] == 200
                assert json.loads(request(origin, customer, "/api/boards")[2])["products"][0]["photos"] == [second]
                lifecycle = BookingCalendarTests()
                lifecycle.day = fixture.day
                order_paths = exercise_fulfillment(origin, admin, customer, lifecycle)
                assert request(origin, admin, "/admin/logout", {"logout": "1"})[0] == 200
                assert request(origin, admin, "/admin/media", {"image": second})[0] == 401

            with serving(env, origin):
                assert request(origin, admin, "/admin/login", {"email": EMAIL, "password": PASSWORD})[0] == 200
                for locale in ("hy", "en", "ru"):
                    assert request(origin, customer, f"/{locale}/seasonal/{key}")[0] == 200
                live = json.loads(request(origin, customer, "/api/seasonal")[2])
                row = next(item for item in live["campaigns"] if item["id"] == key)
                assert row["title"] == item["title"] and row["image"] == second
                assert row["products"][0]["variants"][0]["price"] == 17000
                assert request(origin, customer, "/" + second)[0] == 200
                for order_path in order_paths:
                    assert request(origin, customer, order_path)[0] == 200

    print("PASS dedicated customer Admin, invite and role boundaries, multilingual content and media, mock orders and invoice mail capture, logout and restart persistence")


if __name__ == "__main__":
    main()

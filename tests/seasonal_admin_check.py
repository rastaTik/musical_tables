"""Isolated browser and HTTP check for Seasonal Offers Admin."""
from base64 import b64encode
from copy import deepcopy
from datetime import timedelta
from http.cookiejar import CookieJar
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import tempfile
from urllib.parse import urlsplit
from urllib.request import HTTPCookieProcessor, build_opener
from unittest.mock import patch

from PIL import Image
import admin_auth
from business import la_today
import database
from seasonal import campaign, validate_campaign
from system_http_check import local_site, request

EMAIL = "seasonal-fixture@example.test"
PASSWORD = "seasonal test fixture password"


def photo(color):
    data = BytesIO()
    Image.new("RGB", (100, 80), color).save(data, "PNG")
    return b64encode(data.getvalue()).decode()


def run_browser(binary, origin, route, cookie, mode, width=1440, **extra):
    process = subprocess.run([binary, origin + route, str(width), json.dumps(dict(mode=mode, **extra))],
                             capture_output=True, text=True, timeout=25,
                             env={**os.environ, "FIXTURE_ADMIN_SESSION": cookie})
    assert process.returncode == 0, process.stdout + process.stderr
    return process.stdout.strip()


def verify(binary, origin):
    jar = CookieJar()
    admin = build_opener(HTTPCookieProcessor(jar))
    staff = build_opener(HTTPCookieProcessor(CookieJar()))
    public = build_opener()
    assert request(origin, admin, "/admin/login", {"email": EMAIL, "password": PASSWORD})[0] == 200
    assert request(origin, staff, "/admin/login", {"email": "seasonal-staff@example.test", "password": PASSWORD})[0] == 200
    cookie = next(value.value for value in jar if value.name == admin_auth.COOKIE)
    assert request(origin, staff, "/admin/seasonal")[0] == 403
    assert request(origin, staff, "/admin/seasonal/new/preview", {"configuration": "{}"})[0] == 403
    assert request(origin, public, "/admin/seasonal/new/preview", {"configuration": "{}"})[0] == 401
    today = la_today()
    tomorrow = today + timedelta(days=1)
    draft = run_browser(binary, origin, "/admin/seasonal/new?lang=en&editor=advanced", cookie, "new",
                        today=today.isoformat(), tomorrow=tomorrow.isoformat(),
                        photo1=photo("#b76745"), photo2=photo("#365c43"))
    path = urlsplit(draft).path
    slug = path.rsplit("/", 1)[-1]
    with database.transaction(write=True) as db:
        assert db.execute("SELECT COUNT(*) AS count FROM seasonal_campaigns").fetchone()["count"] == 1
        item = campaign(db, slug)
        assert item["state"] == "draft" and item["products"][0]["variants"][0]["price"] == 15000
        assert item["image"].startswith("campaign-") and len(item["products"]) == 2
        assert db.execute("SELECT COUNT(*) AS count FROM seasonal_media").fetchone()["count"] == 2
        assert item["fulfillment"] == [tomorrow.isoformat()] and item["order_start"] == today.isoformat()
        assert tuple(item["title"].values()) == ("Ամանորյա առաջարկ", "Browser New Year", "Новогоднее предложение")
        item["hero"].update(focal=[26, 70], mobile_focal=[45, 34], mobile="fruit.jpg",
                            secondary={"hy": "Մանրամասն", "en": "Details", "ru": "Подробнее"})
        item["priority"] = -10
        db.execute("UPDATE seasonal_campaigns SET configuration=? WHERE id=?", (json.dumps(item), slug))
    assert request(origin, public, f"/en/seasonal/{slug}")[0] == 404
    assert b'Browser New Year' not in request(origin, public, path + "/preview?lang=en")[2]
    assert json.loads(request(origin, public, "/api/seasonal")[2])["homepage_campaigns"]["hero"] is None
    assert run_browser(binary, origin, path + "/preview?lang=en", cookie, "preview") == "PASS"
    assert run_browser(binary, origin, path + "?lang=en&editor=advanced", cookie, "native-preview") == "PASS"
    assert request(origin, admin, path, {"configuration": json.dumps({**item, "image": "https://bad.example.test/a.jpg"}),
                                       "intent": "publish"})[0] == 422
    assert request(origin, admin, path, {"configuration": json.dumps(item), "intent": "publish"},
                   origin_override="https://outside.example.test")[0] == 403
    assert "result=published" in run_browser(binary, origin, path + "?lang=en&editor=advanced", cookie, "publish")
    with database.transaction() as db:
        saved = campaign(db, slug)
        assert saved["state"] == "published" and saved["hero"] == item["hero"] and saved["priority"] == -10
        assert saved["order_end"] == item["order_end"] and saved["id"] == item["id"]
    data = json.loads(request(origin, public, "/api/seasonal")[2])
    assert data["homepage_campaigns"]["hero"] == slug and data["campaigns"][0]["image"] == item["image"]
    assert run_browser(binary, origin, "/en/", cookie, "public", offer=slug, photograph=item["image"]) == "PASS"
    assert request(origin, public, f"/en/seasonal/{slug}")[0] == 200

    assert request(origin, admin, path + "/action?lang=en", {"action": "duplicate"})[0] == 200
    with database.transaction(write=True) as db:
        duplicate = db.execute("SELECT id,configuration FROM seasonal_campaigns WHERE id<>?", (slug,)).fetchone()
        assert duplicate["id"] != slug and json.loads(duplicate["configuration"])["state"] == "draft"
        for name, days in (("future", 4), ("expired", -4)):
            other = deepcopy(saved)
            scheduled = today + timedelta(days=days)
            other.update(id=name, display_start=scheduled.isoformat(), display_end=scheduled.isoformat(),
                         order_start=scheduled.isoformat(), order_end=scheduled.isoformat(),
                         fulfillment=[(scheduled + timedelta(days=1)).isoformat()])
            validate_campaign(db, other)
            db.execute("INSERT INTO seasonal_campaigns VALUES (?,?)", (name, json.dumps(other)))
    active = request(origin, admin, "/admin/seasonal?lang=en&status=active&q=Browser")[2]
    assert b'data-status="active"' in active and b'data-status="draft"' not in active
    for state in ("scheduled", "expired"):
        dashboard = request(origin, admin, "/admin/seasonal?lang=en&status=" + state)[2]
        assert f'data-status="{state}"'.encode() in dashboard
    assert request(origin, admin, path + "/action?lang=en", {"action": "unpublish"})[0] == 200
    assert json.loads(request(origin, public, "/api/seasonal")[2])["homepage_campaigns"]["hero"] is None
    with database.transaction() as db:
        assert campaign(db, slug)["state"] == "draft"
    assert run_browser(binary, origin, path + "?lang=hy&editor=advanced", cookie, "hy", 390) == "PASS"
    assert run_browser(binary, origin, path + "?lang=ru&editor=advanced", cookie, "ru", 820) == "PASS"
    print("PASS browser create, image upload and replacement, three language tabs, products, USD 150.00, dates and save draft")
    print("PASS protected preview, publish, Homepage eligibility, advanced preservation, duplicate, unpublish, statuses and denied requests")


def main():
    with tempfile.TemporaryDirectory(dir="var") as folder, patch.object(database, "DATABASE_URL", None), patch.object(
            database, "DB_PATH", str(Path(folder) / "test.sqlite3")):
        database.migrate()
        admin_auth.bootstrap(EMAIL, PASSWORD)
        with database.transaction() as db:
            actor = db.execute("SELECT id FROM administrator_accounts").fetchone()["id"]
        admin_auth.manage_account(actor, "", "seasonal-staff@example.test", "staff", True, PASSWORD)
        binary = Path(folder) / "seasonal-webkit"
        cache = os.getenv("WEBKIT_SWIFT_CACHE", str(Path(folder) / "swift"))
        subprocess.run(["swiftc", "-module-cache-path", cache, "tests/seasonal_editor_webkit.swift", "-o", binary], check=True)
        with local_site(workers=False) as origin:
            verify(binary, origin)


if __name__ == "__main__":
    main()

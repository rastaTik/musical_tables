"""Verify Homepage Admin, existing public links and the three-layout WebKit journey."""
from io import BytesIO
from http.cookiejar import CookieJar
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from unittest.mock import patch
from urllib.request import HTTPCookieProcessor, Request, build_opener

from PIL import Image

import admin_auth
import database
from seasonal import DEFAULT_HERO, hero_config, localized
from system_http_check import CampaignFixture, local_site, request
from test_core import test_order


def promotions_from(html):
    return json.loads(re.search(rb'<script type="application/json" id="promotion-data">(.*?)</script>', html)[1])


def login(origin, email):
    client = build_opener(HTTPCookieProcessor(CookieJar()))
    assert request(origin, client, "/admin/login", {"email": email, "password": "homepage fixture password"})[0] == 200
    return client


def verify_http(origin):
    public = build_opener()
    owner = login(origin, "homepage-owner@example.test")
    admin = login(origin, "homepage-admin@example.test")
    staff = login(origin, "homepage-staff@example.test")
    assert request(origin, staff, "/admin/homepage")[0] == 403
    assert request(origin, staff, "/admin/homepage", {"configuration": "{}"})[0] == 403
    assert request(origin, owner, "/admin/homepage")[0] == 200
    assert promotions_from(request(origin, public, "/en/")[2])["hero"]["announcement"]["enabled"] is False

    with database.transaction() as db:
        config = hero_config(db)
    assert config["duration"] == 7000  # Legacy custom setting survives new division defaults.
    photo = BytesIO()
    Image.new("RGB", (80, 84), "#315745").save(photo, format="PNG")
    upload = Request(origin + "/admin/seasonal/upload", photo.getvalue(),
                     {"Origin": origin, "Content-Type": "image/png"})
    with owner.open(upload, timeout=5) as response:
        assert response.status == 201
        filename = json.load(response)["filename"]
    assert request(origin, public, "/" + filename)[0] == 200
    config["divisions"]["catering"]["image"] = filename
    config["divisions"]["catering"]["description"] = localized("Catering description hy", "Catering description en", "Catering description ru")
    config["divisions"]["shop"]["image"] = "cheese.jpg"
    config["divisions"]["shop"]["cta"] = localized("Shop CTA hy", "Shop CTA en", "Shop CTA ru")
    config["announcement"] = {"enabled": True, "text": localized("Announcement hy", "Announcement en", "Announcement ru")}
    form = {"configuration": json.dumps(config)}
    assert request(origin, owner, "/admin/homepage", form, origin_override="https://foreign.example.test")[0] == 403
    assert request(origin, admin, "/admin/homepage", form)[0] == 200
    bad = json.loads(form["configuration"])
    bad["divisions"]["shop"]["image"] = "https://foreign.example.test/image.jpg"
    assert request(origin, owner, "/admin/homepage", {"configuration": json.dumps(bad)})[0] == 422
    assert promotions_from(request(origin, owner, "/admin/homepage/preview")[2])["hero"]["divisions"] == config["divisions"]
    # Older clients can still save hero settings without clearing newly saved content.
    assert request(origin, owner, "/admin/homepage", {"configuration": json.dumps(DEFAULT_HERO)})[0] == 200
    for locale in ("hy", "en", "ru"):
        for path in ("", "catering", "catering/build-your-menu", "classes", "classes/los-angeles",
                     "classes/yerevan", "shop", "signature-boards", "seasonal", "seasonal/new-year", "weddings"):
            assert request(origin, public, f"/{locale}/{path}")[0] == 200
        assert promotions_from(request(origin, public, f"/{locale}/shop")[2])["hero"]["divisions"] == config["divisions"]
    for city in ("los-angeles", "yerevan"):
        code, _, payload = request(origin, public, "/api/bookings", test_order(key=city), as_json=True)
        assert code == 201 and json.loads(payload)["status"] == "pending"
    print("PASS legacy setup, Admin edit and upload, Staff and foreign-origin denial, localized routes and both class registrations")


def run():
    with tempfile.TemporaryDirectory(dir="var") as folder, patch.object(database, "DATABASE_URL", None), patch.object(
            database, "DB_PATH", str(Path(folder) / "test.sqlite3")):
        database.migrate()
        CampaignFixture().setUp()
        admin_auth.bootstrap("homepage-owner@example.test", "homepage fixture password")
        with database.transaction(write=True) as db:
            actor = db.execute("SELECT id FROM administrator_accounts").fetchone()["id"]
            db.execute("INSERT INTO homepage_promotions VALUES (1, ?)", (json.dumps({**DEFAULT_HERO, "duration": 7000}),))
        for role in ("admin", "staff"):
            admin_auth.manage_account(actor, "", f"homepage-{role}@example.test", role, True, "homepage fixture password")
        with local_site(workers=False) as origin:
            verify_http(origin)
            binary = Path(folder) / "homepage-webkit"
            cache = os.getenv("WEBKIT_SWIFT_CACHE", str(Path(folder) / "swift"))
            subprocess.run(["swiftc", "-module-cache-path", cache, "tests/homepage_webkit.swift", "-o", binary], check=True)
            result = subprocess.run([binary, origin], capture_output=True, text=True, timeout=25)
            print(result.stdout.strip())
            assert result.returncode == 0


if __name__ == "__main__":
    run()

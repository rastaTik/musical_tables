"""Verify the reference editor through a real WebKit browser on an isolated database."""
from datetime import timedelta
from copy import deepcopy
from http.cookiejar import CookieJar
import json
import os
from pathlib import Path
import subprocess
import tempfile
from urllib.parse import urlsplit
from urllib.request import HTTPCookieProcessor, build_opener
from unittest.mock import patch

import admin_auth
from business import la_today
import database
from seasonal import campaign, validate_campaign
from seasonal_admin_check import EMAIL, PASSWORD, photo, run_browser
from system_http_check import local_site, request


def verify(binary, origin, date):
    token = admin_auth.login(EMAIL, PASSWORD, "127.0.0.1")
    guest = build_opener()
    assert request(origin, guest, "/admin/seasonal/new", {"compact": "{}"})[0] == 401
    saved = run_browser(binary, origin, "/admin/seasonal/new?lang=en", token, "create", 834,
                        start=date.isoformat(), end=(date + timedelta(days=2)).isoformat(), png=photo("#b76745"))
    path = urlsplit(saved).path
    slug = path.rsplit("/", 1)[-1]
    with database.transaction() as db:
        draft = campaign(db, slug)
        assert draft["state"] == "draft" and draft["priority"] == 2 and draft["promote"]
        assert draft["products"][0]["variants"][0]["price"] == 15000
        assert draft["order_start"] == date.isoformat()
    assert request(origin, guest, "/en/seasonal/" + slug)[0] == 404
    result = run_browser(binary, origin, path + "?lang=en", token, "publish", 834)
    assert "result=published" in result
    with database.transaction() as db:
        published = campaign(db, slug)
        assert published["state"] == "published" and published["id"] == slug
        assert published["fulfillment"] == [(date + timedelta(days=2)).isoformat()]
        assert all(published["title"].values())
    assert json.loads(request(origin, guest, "/api/seasonal")[2])["homepage_campaigns"]["hero"] == slug
    assert run_browser(binary, origin, "/en/", token, "hero", 834, slug=slug, photo=published["image"]) == "PASS"
    with database.transaction(write=True) as db:
        legacy = deepcopy(published)
        legacy.pop("compact_editor")
        legacy.update(id="legacy-simple", promote=False)
        validate_campaign(db, legacy)
        db.execute("INSERT INTO seasonal_campaigns VALUES (?,?)", (legacy["id"], json.dumps(legacy)))
        legacy["products"][0]["variants"].append(dict(legacy["products"][0]["variants"][0], id="large"))
        legacy["id"] = "legacy-complex"
        validate_campaign(db, legacy)
        db.execute("INSERT INTO seasonal_campaigns VALUES (?,?)", (legacy["id"], json.dumps(legacy)))
    client = build_opener(HTTPCookieProcessor(CookieJar()))
    assert request(origin, client, "/admin/login", {"email": EMAIL, "password": PASSWORD})[0] == 200
    dashboard = request(origin, client, "/admin/seasonal?lang=en")[2]
    assert b'class="seasonal-dashboard"' in dashboard and b'/admin/seasonal/new?lang=en' in dashboard
    assert b'/admin/seasonal/legacy-simple?lang=en"' in dashboard
    assert b'/admin/seasonal/legacy-complex?lang=en"' not in dashboard
    for path in ("/admin/seasonal/new", "/admin/seasonal/legacy-simple"):
        assert b'id="compact-offer"' in request(origin, client, path)[2]
    assert b'class="seasonal-dashboard"' in request(origin, client, "/admin/seasonal/legacy-complex")[2]
    assert b'id="seasonal-editor"' in request(origin, client, "/admin/seasonal/legacy-complex?editor=advanced")[2]
    print("PASS exact fields, upload and replacement, date controls, toggle, Cancel destination, Save Draft, contextual review, Publish and live Homepage Hero")
    print("PASS dashboard navigation, legacy simple default, and complex offers require explicit Advanced Edit")


def main():
    with tempfile.TemporaryDirectory(dir="var") as folder, patch.object(database, "DATABASE_URL", None), patch.object(
            database, "DB_PATH", str(Path(folder) / "test.sqlite3")), patch.dict(
            os.environ, {"WEBKIT_CHECK_SOURCE": "tests/seasonal_compact_browser.js"}):
        database.migrate()
        admin_auth.bootstrap(EMAIL, PASSWORD)
        binary = Path(folder) / "compact-webkit"
        cache = os.getenv("WEBKIT_SWIFT_CACHE", str(Path(folder) / "swift"))
        subprocess.run(["swiftc", "-module-cache-path", cache, "tests/seasonal_editor_webkit.swift", "-o", binary], check=True)
        with local_site(workers=False) as origin:
            verify(binary, origin, la_today())


if __name__ == "__main__":
    main()

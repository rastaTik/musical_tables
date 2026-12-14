"""Isolated HTTP authorization and step-up check for the Security Center."""
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import HTTPCookieProcessor, build_opener
from unittest.mock import patch

import admin_auth as auth
import database
from business import eligible_date, la_today
from operations import create_booking, lookup
from system_http_check import local_site, request
from test_core import test_order

PASSWORD = "isolated security browser password"


def run():
    stamp = auth.clock()
    with TemporaryDirectory() as scratch, patch.multiple(
            database, DATABASE_URL=None, DB_PATH=str(Path(scratch) / "security.sqlite3")), patch.object(
            auth, "clock", side_effect=lambda: stamp):
        database.migrate()
        auth.bootstrap("fixture-owner@example.test", PASSWORD)
        owner_id = auth.account_for(auth.login("fixture-owner@example.test", PASSWORD, "127.0.0.1"))["id"]
        for role in ("staff", "admin"):
            auth.manage_account(owner_id, "", role + "@example.test", role, True, PASSWORD)
        today = la_today()
        date = next(v.isoformat() for i in range(1, 9) if eligible_date("boards", (v := today + timedelta(days=i)).isoformat(), today))
        order = lookup(create_booking(test_order(date=date))["token"])
        with local_site(workers=False) as origin:
            owner, staff, admin, anonymous = (build_opener(HTTPCookieProcessor()) for _ in range(4))
            for client, mail in ((owner,"fixture-owner"), (staff,"staff"), (admin,"admin")):
                assert request(origin, client, "/admin/login?lang=en", {"email":mail + "@example.test", "password":PASSWORD})[0] == 200
                assert request(origin, client, "/admin/security")[0] == 200
            assert request(origin, staff, "/admin/orders/" + order["id"])[0] == 200
            for path in ("/admin/accounts", "/admin/notifications/settings", "/admin/business/export/customers.csv",
                         "/admin/payments", "/admin/customers", "/admin/invoices"):
                assert request(origin, staff, path)[0] == 403
            assert request(origin, admin, "/admin/notifications/settings")[0] == 403
            assert request(origin, anonymous, "/admin/security", {"action":"enroll"})[0] == 401
            assert request(origin, owner, "/admin/security", {"action":"password"}, origin_override="https://unrelated.example.test")[0] == 403
            stamp += auth.RECENT_SECONDS
            for path, data in (
                ("/admin/accounts/new", {"email":"never-created@example.test","password":PASSWORD,"role":"admin","enabled":"1"}),
                ("/admin/notifications/settings", {"action":"save","confirmed":"1","enabled":"1","deposit":"1"}),
                ("/admin/payments", {"operation":"rates","method":"online","rate":"100","reason":"Synthetic rate test"}),
            ):
                status, _, body = request(origin, owner, path, data)
                assert status == 403 and b"Confirm your identity" in body
            status, _, body = request(origin, owner, "/admin/business/export/customers.csv")
            assert status == 403 and b"Confirm your identity" in body
            assert request(origin, owner, "/admin/business/export/services.csv")[0] == 200
            assert request(origin, owner, "/admin/security", {"action":"reauth","password":PASSWORD})[0] == 200
            status, headers, _ = request(origin, owner, "/admin/business/export/customers.csv")
            assert status == 200 and headers.get_content_type() == "text/csv"
            with database.transaction() as db:
                assert db.execute("SELECT COUNT(*) AS n FROM administrator_accounts").fetchone()["n"] == 3
                assert db.execute("SELECT enabled FROM local_smtp_settings").fetchone()["enabled"] == 0
                assert db.execute("SELECT basis_points FROM deposit_settings WHERE method='online'").fetchone()["basis_points"] == 1000
    print("PASS owner, staff, admin and anonymous boundaries, origin check and recent authentication on sensitive actions")


if __name__ == "__main__":
    run()

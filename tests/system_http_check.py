"""Isolated mock-only HTTP release check. Run from the project root."""
import argparse
from io import BytesIO
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from datetime import timedelta
from email import policy
from email.parser import BytesParser
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, Request, build_opener
from unittest.mock import patch

import admin_auth
import database
import invoices
import notifications
import reconciliation
import restricted_smtp as smtp
import server
import stripe_test
from business import eligible_date, la_today
from operations import create_booking, lookup, now
from test_booking_calendar import BookingCalendarTests
from test_core import test_order
from test_seasonal import SeasonalFixture


class Empty:
    def setUp(self):
        pass


class CampaignFixture(SeasonalFixture, Empty):
    pass


@contextmanager
def local_site(port=0, workers=True):
    with server.LocalServer(("127.0.0.1", port), server.Handler) as http:
        origin = f"http://127.0.0.1:{http.server_port}"
        with patch.object(stripe_test, "BASE_URL", origin), patch.dict("os.environ", {"CUSTOMER_PUBLIC_URL": origin}):
            thread = threading.Thread(target=http.serve_forever, daemon=True)
            thread.start()
            active = (invoices.start_worker(), notifications.start_worker()) if workers else ()
            try:
                yield origin
            finally:
                for stop, worker in active:
                    stop.set()
                    worker.join(timeout=5)
                http.shutdown()
                thread.join()


def request(origin, client, path, fields=None, as_json=False, origin_override=None):
    raw = None if fields is None else (json.dumps(fields) if as_json else urlencode(fields)).encode()
    headers = {"Origin": origin_override or origin,
               "Content-Type": "application/json" if as_json else "application/x-www-form-urlencoded"}
    try:
        reply = client.open(Request(origin + path, raw, headers), timeout=5)
    except HTTPError as error:
        reply = error
    with reply:
        return reply.status, reply.headers, reply.read()


def wait_for(sql, args):
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        with database.transaction() as db:
            row = db.execute(sql, args).fetchone()
            if row:
                return row
        time.sleep(.05)
    raise AssertionError("Background fixture timed out")


def mailed(origin, admin, customer, order_id, kind, invoice_version, recipient="test@example.test"):
    row = wait_for("SELECT * FROM notification_jobs WHERE order_id=? AND kind=? AND status='sent'", (order_id, kind))
    assert row["invoice_version"] == invoice_version and row["provider_reference"] == "local_capture"
    code, headers, data = request(origin, admin, f'/admin/notifications/{row["id"]}/message.eml')
    assert code == 200 and headers.get_content_type() == "message/rfc822"
    message = BytesParser(policy=policy.default).parsebytes(data)
    assert str(message["To"]) == recipient
    plain = message.get_body(("plain",)).get_content()
    link = re.search(r"/(?:hy|en|ru)/order/[A-Za-z0-9_-]{43}", plain)[0]
    assert request(origin, customer, link)[0] == 200
    attached = list(message.iter_attachments())
    if invoice_version is not None:
        assert len(attached) == 1
        path = f'{link}/invoices/{row["invoice_id"]}.pdf'
        code, headers, pdf = request(origin, customer, path)
        assert code == 200 and headers.get_content_type() == "application/pdf"
        assert pdf == attached[0].get_payload(decode=True)
    else:
        assert not attached
    return link


TABLES = ("orders", "payment_attempts", "financial_entries", "invoices", "invoice_documents",
          "business_events", "notification_jobs", "notification_messages", "administrator_accounts")


def backup_verify(source, target):
    with sqlite3.connect(f"file:{source}?mode=ro", uri=True) as original, sqlite3.connect(target) as copy:
        original.backup(copy)
        assert copy.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert copy.execute("PRAGMA foreign_key_check").fetchall() == []
        for table in TABLES:
            assert original.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall() == copy.execute(
                f"SELECT * FROM {table} ORDER BY 1").fetchall()


def enrich_migration_fixture(actor):
    from PIL import Image
    from seasonal_admin import store_media

    image = BytesIO()
    Image.new("RGB", (8, 8)).save(image, format="PNG")
    with database.transaction(write=True) as db:
        order = db.execute("SELECT * FROM orders WHERE flow='custom'").fetchone()
        payment = db.execute("SELECT * FROM financial_entries WHERE order_id=? AND purpose='deposit'", (order["id"],)).fetchone()
        reconciliation.refund(db, order, payment["id"], "synthetic-refund", 100, actor, "Migration fixture", now())
        job = db.execute("SELECT * FROM notification_jobs WHERE order_id=? AND kind='deposit'", (order["id"],)).fetchone()
        notifications.admin_action(db, job, "resend", actor, "Migration fixture", now())
        store_media(db, image.getvalue(), "image/png")
    while invoices.render_next():
        pass
    while notifications.process_next():
        pass
    stamp = now()
    with patch.object(smtp, "available", return_value=True):
        with database.transaction(write=True) as db:
            smtp.update(db, 1, 0, 1, True, actor, stamp)
            token = smtp.issue(db, stamp)
            smtp.issue(db, stamp)  # An unused historical checkout authorization.
            smtp.queue_test(db, "a" * 32, "en", True, stamp)
        today = la_today()
        day = next(value.isoformat() for offset in range(21, 28)
                   if eligible_date("boards", (value := today + timedelta(days=offset)).isoformat(), today))
        receipt = create_booking(test_order(locale="en", date=day, contacts=smtp.TEST_CONTACTS), smtp_test_token=token)
    server.Handler.start_payment(None, "en", receipt["token"], "deposit", "1")
    while invoices.render_next():
        pass
    # Leave these mail jobs pending so private staging can verify the post-import safety gates.


def exercise_fulfillment(origin, admin, customer, case, cash_reference="fixture-cash"):
    order_paths = []
    for service, language, page in (("custom", "hy", "catering/build-your-menu"), ("boards", "en", "signature-boards"),
                                    ("seasonal", "ru", "seasonal/new-year"), ("weddings", "en", "weddings")):
        args = case.request_for(service)
        args["locale"] = language
        if service == "weddings":
            args["payment"] = "cash"
            args["date"] = next((case.day + timedelta(days=n)).isoformat() for n in range(1,8)
                                if eligible_date("weddings", (case.day + timedelta(days=n)).isoformat(), la_today()))
        assert request(origin, customer, f"/{language}/{page}")[0] == 200
        flow = "boards&campaign=new-year&with_boards=0" if service == "seasonal" else service
        availability = json.loads(request(origin, customer, f'/api/availability?flow={flow}&month={args["date"][:7]}')[2])
        assert availability[args["date"]]
        code, _, response = request(origin, customer, "/api/bookings", args, True)
        assert code == 201, response
        result = json.loads(response)
        order = lookup(result["token"])
        order_id = order["id"]
        assert order["status"] == "held"
        assert order_id.encode() in request(origin, admin, "/admin/orders")[2]
        rate = 30 if service == "weddings" else 10
        assert result["deposit"] == (result["total"] * rate + 50) // 100
        assert mailed(origin, admin, customer, order_id, "received", None)
        path = f'/{language}/order/{result["token"]}'
        payment_path = f'/{language}/pay/{result["token"]}'
        assert request(origin, customer, payment_path, {"action":"deposit", "revision":"1"})[0] == 200
        assert lookup(result["token"])["status"] == "awaiting_confirmation"
        with database.transaction() as db:
            assert reconciliation.booking_state(lookup(result["token"], db), now()) == "reserved"
            assert db.execute("SELECT amount,provider FROM financial_entries WHERE order_id=?",
                              (order_id,)).fetchone()["provider"] == "mock"
        mailed(origin, admin, customer, order_id, "deposit", 1)
        old = json.loads(request(origin, customer, path + "/sync")[2])
        assert request(origin, admin, "/admin/confirm", {"id":order_id})[0] == 200
        mailed(origin, admin, customer, order_id, "confirmed", 2)
        new = json.loads(request(origin, customer, path + "/sync?revision=" + old["revision"])[2])
        assert new["status"] == "confirmed" and new["revision"] != old["revision"] and new["html"]

        def transition(stage):
            assert request(origin, admin, "/admin/payments", {"operation":"transition", "order":order_id,
                           "target":stage, "reason":"Isolated system fixture"})[0] == 200

        transition("preparing")
        transition("ready")
        if service == "weddings":
            assert request(origin, admin, "/admin/payments", {"operation":"cash","order":order_id,"verified":"1",
                "amount":result["total"]-result["deposit"],"reference":cash_reference,"reason":"Mock cash received"})[0] == 200
            transition("setting_up")
        else:
            assert request(origin, customer, payment_path, {"action":"balance","revision":"1"})[0] == 200
            transition("out_for_delivery")
        mailed(origin, admin, customer, order_id, "paid", 3)
        transition("delivered")
        transition("completed")
        mailed(origin, admin, customer, order_id, "completed", None)
        with database.transaction() as db:
            final = lookup(result["token"], db)
            financial = reconciliation.finances(db, final, now())
            assert (final["status"], financial["payment"], financial["outstanding"]) == ("completed", "paid_in_full", 0)
            assert financial["booking"] == "fulfilled"
        order_paths.append(path)
        print(f"{service}: checkout → verified deposit, PDFs and mailbox → confirmation → {'cash fixture' if service == 'weddings' else 'mock balance'} → completion PASS")
    return order_paths


def run(postgres=False, fixture_output=None):
    url = os.environ.get("TEST_DATABASE_URL") if postgres else None
    if postgres:
        database.private_postgres(url)
    with tempfile.TemporaryDirectory(dir="var") as folder, patch.object(database, "DATABASE_URL", url), patch.object(
            stripe_test, "SECRET", ""), patch.object(stripe_test, "SIGNING_SECRET", ""):
        source, restored = (Path(folder) / filename for filename in ("site.sqlite3", "restored.sqlite3"))
        with patch.object(database, "DB_PATH", str(source)):
            if postgres:
                with database.transaction() as db:
                    assert not db.execute("SELECT to_regclass('schema_migrations') AS relation").fetchone()["relation"]
            database.migrate()
            campaign = CampaignFixture()
            campaign.setUp()
            admin_auth.bootstrap("system-admin@example.test", "isolated system password")
            with database.transaction() as db:
                actor = db.execute("SELECT id FROM administrator_accounts").fetchone()["id"]
            for role in ("admin", "staff"):
                admin_auth.manage_account(actor, "", f"system-{role}-role@example.test", role, True, "isolated system password")
            case = BookingCalendarTests()
            case.day = campaign.day
            with local_site() as origin:
                admin, staff, customer = (build_opener(HTTPCookieProcessor()) for _ in range(3))
                for client, role in ((admin, "admin"), (staff, "staff")):
                    assert request(origin, client, "/admin/login", {"email": f"system-{role}-role@example.test",
                        "password": "isolated system password"})[0] == 200
                assert request(origin, admin, "/admin/accounts")[0] == 403
                for path in ("/admin/payments/reconciliation", "/admin/invoices", "/admin/notifications/mailbox"):
                    assert request(origin, staff, path)[0] == 403
                assert request(origin, customer, "/admin/payments", {"operation":"refund"})[0] == 401
                assert request(origin, admin, "/admin/logout", {"logout":"1"}, origin_override="https://unrelated.example.test")[0] == 403

                order_paths = exercise_fulfillment(origin, admin, customer, case)
                port = int(origin.rsplit(":",1)[1])
            if not postgres:
                backup_verify(source, restored)
            if fixture_output:
                from staging_migrate import fixture_path, FIXTURES
                target = Path(fixture_output).resolve()
                assert not postgres and target.is_relative_to(FIXTURES.resolve())
                enrich_migration_fixture(actor)
                with target.open("xb"):
                    pass
                target.chmod(0o600)
                backup_verify(source, fixture_path(target))
        with patch.object(database, "DB_PATH", str(restored)), local_site(port, workers=False) as origin:
            for path in order_paths:
                assert json.loads(request(origin, build_opener(), path + "/sync")[2])["status"] == "completed"
        print(("PostgreSQL" if postgres else "SQLite backup/restore") + " and portal reads after restart PASS")
    result = subprocess.run([sys.executable, "server.py"], env={**os.environ, "APP_ENV": "production"},
                            capture_output=True, text=True, timeout=4)
    assert result.returncode != 0 and "Production is disabled" in result.stderr
    print("Production startup guard PASS")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--postgres", action="store_true", help="Use an empty disposable staging_* TEST_DATABASE_URL.")
    group.add_argument("--fixture-output", help="Write a synthetic SQLite fixture under var/staging/fixtures.")
    args = parser.parse_args()
    run(args.postgres, args.fixture_output)

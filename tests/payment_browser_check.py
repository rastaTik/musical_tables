"""Run the native WebKit deposit journey against an isolated SQLite database."""
from contextlib import contextmanager
from datetime import timedelta
from email import policy
from email.parser import BytesParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import tempfile
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, build_opener

from pypdf import PdfReader

import database
import notifications
import reconciliation
import server
from business import eligible_date, la_today
from operations import lookup, now
from system_http_check import local_site, request, wait_for
from test_core import test_order


@contextmanager
def record_deposit_requests():
    observations = []
    original = server.Handler.respond

    def respond(handler, status, *args, **kwargs):
        if handler.command == "POST" and handler.path_only.startswith("/en/pay/"):
            observations.append((status, handler.headers.get("Origin"), handler.headers.get("Referer")))
        return original(handler, status, *args, **kwargs)

    with patch.object(server.Handler, "respond", respond):
        yield observations


def run():
    assert notifications.DEVELOPMENT and server.DEVELOPMENT
    with tempfile.TemporaryDirectory(dir="var") as folder:
        binary = Path(folder) / "payment-webkit"
        cache = os.getenv("WEBKIT_SWIFT_CACHE", str(Path(folder) / "swift"))
        subprocess.run(["swiftc", "-module-cache-path", cache, "tests/payment_webkit.swift", "-o", binary], check=True)
        with patch.object(database, "DATABASE_URL", None), patch.object(database, "DB_PATH", str(Path(folder) / "sandbox.sqlite3")), patch.multiple(
                "stripe_test", SECRET="", SIGNING_SECRET=""):
            database.migrate()
            with local_site() as origin, record_deposit_requests() as observed:
                verify(binary, origin, observed)


def verify(binary, origin, observed):
    today = la_today()
    day = next(value.isoformat() for offset in range(1, 8)
               if eligible_date("custom", (value := today + timedelta(days=offset)).isoformat(), today))
    synthetic = test_order(key="custom", locale="en", date=day, guests=8,
                           order={"cheese": {"size": 1, "qty": 2}, "fruit": {"size": 1, "qty": 3}})
    synthetic["contacts"]["name"] = "Synthetic Deposit Fixture"
    client = build_opener()
    code, _, content = request(origin, client, "/api/bookings", synthetic, as_json=True)
    assert code == 201, f"Fixture booking returned HTTP {code}"
    result = json.loads(content)
    assert (result["total"], result["deposit"]) == (40000, 4000)
    portal = "/en/order/" + result["token"]
    status, headers, _ = request(origin, client, portal)
    assert status == 200 and headers["Cache-Control"] == "no-store"
    print("Portal Referrer-Policy:", headers["Referrer-Policy"], flush=True)
    browser = subprocess.run([binary], input=origin + portal + "\n", capture_output=True, text=True, timeout=25)
    print(browser.stdout.strip(), flush=True)
    for status, sent_origin, referrer in observed:
        # Never print the URL of a private receipt.
        print(f"Deposit POST HTTP {status}, Origin={sent_origin!r}, "
              f"Referer={'absent' if not referrer else 'origin only' if referrer == origin + '/' else 'unexpected'}", flush=True)
    assert headers["Referrer-Policy"] == "strict-origin"
    assert browser.returncode == 0 and observed == [(303, origin, origin + "/")], "Native deposit form regression"

    order = lookup(result["token"])
    identifier = order["id"]
    assert order["status"] == "awaiting_confirmation"
    with database.transaction() as db:
        state = reconciliation.finances(db, order, now())
    assert (state["booking"], state["payment"], state["deposits"], state["outstanding"]) == (
        "reserved", "deposit_paid", 4000, 36000)
    assert len(state["entries"]) == len(state["attempts"]) == 1
    entry = state["entries"][0]
    assert (entry["kind"], entry["purpose"], entry["provider"], entry["currency"]) == ("payment", "deposit", "mock", "usd")
    _, headers, _ = request(origin, client, portal + "/sync")
    assert headers["Referrer-Policy"] == "no-referrer"

    invoice = wait_for("SELECT * FROM invoices WHERE order_id=? AND status='ready'", (identifier,))
    assert invoice["kind"] == "preliminary" and invoice["version"] == 1
    code, headers, pdf = request(origin, client, f'{portal}/invoices/{invoice["id"]}.pdf')
    assert code == 200 and headers["Referrer-Policy"] == "no-referrer"
    assert sha256(pdf).hexdigest() == invoice["checksum"]
    contents = "\n".join(page.extract_text() for page in PdfReader(BytesIO(pdf)).pages)
    for expected in (invoice["number"], "Preliminary invoice", "DEVELOPMENT", "Synthetic Deposit Fixture",
                     "test@example.test", "USD 400.00", "USD 40.00", "USD 360.00"):
        assert expected in contents, f"Missing PDF content: {expected}"

    capture = wait_for("SELECT j.id,j.invoice_id,j.provider_reference,m.mime FROM notification_jobs j "
                       "JOIN notification_messages m ON m.job_id=j.id WHERE j.order_id=? "
                       "AND j.kind='deposit' AND j.status='sent'", (identifier,))
    assert capture["invoice_id"] == invoice["id"] and capture["provider_reference"] == "local_capture"
    message = BytesParser(policy=policy.default).parsebytes(capture["mime"])
    assert str(message["To"]) == "test@example.test"
    assert str(message["Message-ID"]).startswith(f'<{capture["id"]}@')
    assert [item.get_payload(decode=True) for item in message.iter_attachments()] == [pdf]

    payment_path = portal.replace("/order/", "/pay/", 1)
    for origin_override in ("null", "https://unrelated.example.test"):
        assert request(origin, client, payment_path, {"action": "deposit"}, origin_override=origin_override)[0] == 403
    try:
        with client.open(Request(origin + payment_path, b"action=deposit"), timeout=5):
            raise AssertionError("Payment POST accepted without Origin")
    except HTTPError as error:
        with error:
            assert error.code == 403
    code, _, _ = request(origin, client, payment_path, {"action": "deposit", "revision": "1"})
    assert code == 409, f"Replayed deposit POST returned HTTP {code}"
    with database.transaction(write=True) as db:
        event = db.execute("SELECT * FROM verified_payment_events WHERE order_reference=?", (identifier,)).fetchone()
        assert reconciliation.process(db, event, now()) == "applied"
        for table, key, extra in (
            ("financial_entries", "order_id", ""),
            ("payment_attempts", "order_id", ""),
            ("verified_payment_events", "order_reference", ""),
            ("invoices", "order_id", ""),
            ("notification_jobs", "order_id", " AND kind='deposit'"),
        ):
            assert db.execute(f"SELECT COUNT(*) FROM {table} WHERE {key}=?{extra}", (identifier,)).fetchone()[0] == 1
        history = db.execute("SELECT outcome FROM notification_attempts WHERE job_id=?", (capture["id"],)).fetchall()
        assert [row["outcome"] for row in history] == ["sent"]
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
    print(f"PASS synthetic {identifier}, invoice {invoice['number']}, Message-ID {message['Message-ID']}")
    print("PASS USD 400.00 total, USD 40.00 mock deposit, USD 360.00 outstanding, exact PDF, local capture and replay protection")


if __name__ == "__main__":
    run()

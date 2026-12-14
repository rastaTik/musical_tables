"""Verify HTTPS, staged isolation, and worker restart against a restored synthetic DB."""
from datetime import timedelta
from email import policy
from email.parser import BytesParser
import json
import os
import queue
import signal
import ssl
import subprocess
import sys
from threading import Thread
import time
from urllib.error import URLError
from urllib.request import HTTPCookieProcessor, HTTPSHandler, build_opener
from uuid import uuid4

import database
import restricted_smtp as smtp
from business import eligible_date, la_today
from operations import lookup
from system_http_check import CampaignFixture, exercise_fulfillment, mailed, request, wait_for
from test_booking_calendar import BookingCalendarTests
from test_core import test_order


def exit_checks(env):
    for entrypoint, overrides in (
        ("server.py", {"APP_ENV": "production"}),
        ("staging.py", {"APP_ENV": "production"}),
        ("staging.py", {"DATABASE_URL": ""}),
        ("staging.py", {"DATABASE_URL": "postgresql://127.0.0.1/staging_forbidden"}),
        ("staging.py", {"CUSTOMER_SMTP_ENABLED": "1"}),
        ("staging.py", {"CUSTOMER_SMTP_APPROVED": "1"}),
        ("staging.py", {"ADMIN_SMTP_HOST": "blocked.example.test"}),
        ("staging.py", {"STRIPE_SECRET_KEY": "blocked"}),
    ):
        args = [sys.executable, entrypoint] + (["start"] if entrypoint == "staging.py" else [])
        run = subprocess.run(args, env={**env, **overrides}, capture_output=True, timeout=5)
        assert run.returncode != 0 and b"listening" not in run.stdout


def run():
    database.private_postgres(database.DATABASE_URL)
    with database.transaction() as db:
        assert db.execute("SELECT COUNT(*) AS n FROM orders WHERE status='completed'").fetchone()["n"] >= 4
    exit_checks(dict(os.environ))
    tls = ssl.create_default_context(cafile=os.environ["STAGING_TLS_CERT"])
    client = build_opener(HTTPSHandler(context=tls))
    admin = build_opener(HTTPSHandler(context=tls), HTTPCookieProcessor())
    origin = os.environ["PUBLIC_URL"]
    outgoing = queue.Queue()
    process = subprocess.Popen([sys.executable, "staging.py", "start"], stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True)

    def read_events():
        for line in process.stdout:
            outgoing.put(json.loads(line))

    reader = Thread(target=read_events)
    reader.start()

    def wait_for_children(names):
        children = {}
        deadline = time.monotonic() + 15
        while names - children.keys():
            event = outgoing.get(timeout=max(.01, deadline - time.monotonic()))
            if event["event"] == "component_started" and event["component"] in names:
                children[event["component"]] = event["pid"]
        return children

    workers = {"invoice", "notification"}
    try:
        children = wait_for_children(workers | {"web"})
        for _ in range(50):
            try:
                assert request(origin, client, "/healthz")[0] == 200
                assert request(origin, client, "/readyz")[0] == 200
                break
            except URLError:
                time.sleep(.1)
        else:
            raise AssertionError("HTTPS staging was not ready")
        assert request(origin, admin, "/admin/login", {"email": "system-admin@example.test",
                       "password": "isolated system password"})[0] == 200
        code, health_headers, health = request(origin, admin, "/admin/system-health?lang=en")
        assert code == 200 and b"PostgreSQL" in health and b"016_" in health and b"Last verified backup" in health
        assert len(health_headers["X-Request-ID"]) == 32
        status, _, page = request(origin, admin, smtp.SETTINGS + "?lang=en")
        assert status == 200 and b"Local capture" in page
        assert b'name="enabled" value="1" role="switch"' in page
        assert request(origin, admin, smtp.SETTINGS, {"action": "save", "enabled": "1", "deposit": "1",
                       "confirmed": "1"})[0] == 422
        assert request(origin, admin, smtp.CHECKOUT, {"action": "checkout", "confirmed": "1"})[0] == 422
        with database.transaction() as db:
            config = smtp.settings(db)
            assert (config["enabled"], config["approval"]) == (0, "")
            tagged = db.execute("SELECT j.* FROM notification_jobs j JOIN local_smtp_orders o ON o.order_id=j.order_id "
                                "WHERE j.kind='deposit'").fetchone()
            assert tagged and not smtp.eligible(db, tagged, "attachment")
            assert db.execute("SELECT COUNT(*) AS n FROM local_smtp_tests WHERE status='queued'").fetchone()["n"] == 1
        mailed(origin, admin, client, tagged["order_id"], "deposit", 1, recipient=smtp.RECIPIENT)
        print("PASS restored Email Settings, rejected enablement and authorization, imported restricted deposit captured with its exact PDF")
        for name in workers:
            os.kill(children[name], signal.SIGSTOP)
        today = la_today()
        day = next(value.isoformat() for offset in range(14, 21)
                   if eligible_date("boards", (value := today + timedelta(days=offset)).isoformat(), today))
        body = test_order(date=day, locale="en")
        code, _, payload = request(origin, client, "/api/bookings", body, as_json=True)
        assert code == 201
        result = json.loads(payload)
        token = result["token"]
        assert request(origin, client, f"/en/pay/{token}", {"action": "deposit", "revision": "1"})[0] == 200
        order = lookup(token)
        assert order["status"] == "awaiting_confirmation"
        for name in workers:
            os.kill(children[name], signal.SIGKILL)
        replacements = wait_for_children(workers)
        assert all(children[name] != replacements[name] for name in workers)
        args = (order["id"],)
        captured = wait_for("SELECT m.mime,d.pdf FROM notification_jobs j JOIN notification_messages m ON m.job_id=j.id "
                            "JOIN invoice_documents d ON d.invoice_id=j.invoice_id WHERE j.order_id=? AND j.kind='deposit' "
                            "AND j.status='sent' AND j.provider_reference='local_capture'", args)
        message = BytesParser(policy=policy.default).parsebytes(captured["mime"])
        assert [item.get_payload(decode=True) for item in message.iter_attachments()] == [captured["pdf"]]
        with database.transaction() as db:
            for table, where in (("financial_entries", ""), ("invoices", ""), ("notification_jobs", " AND kind='deposit'")):
                count = db.execute(f"SELECT COUNT(*) AS n FROM {table} WHERE order_id=?{where}", args).fetchone()["n"]
                assert count == 1
        campaign = CampaignFixture()
        campaign.setUp()
        campaign.day += timedelta(days=7)
        campaign.item.update(display_end=campaign.day.isoformat(), fulfillment=[campaign.day.isoformat()])
        campaign.store()
        case = BookingCalendarTests()
        case.day = campaign.day
        assert len(exercise_fulfillment(origin, admin, client, case, "staging-" + uuid4().hex)) == 4
    finally:
        process.terminate()
        process.wait(timeout=24)
        reader.join(timeout=2)
        process.stdout.close()
    assert process.returncode == 0
    print("PASS trusted loopback HTTPS, health/readiness, guard and unsafe environment rejection")
    print("PASS restored data, both worker replacements, one verified mock deposit, exact captured PDF and supervised shutdown")


if __name__ == "__main__":
    run()

"""Run real WebKit checkout on a sealed, disposable loopback site."""
from datetime import timedelta
from email import policy
from email.parser import BytesParser
from hashlib import sha256
from http.cookies import SimpleCookie
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest.mock import patch

import checkout
import database
from business import eligible_date, la_today
from checkout_http_check import lose_first_response
from operations import now
from server import Handler
from system_http_check import local_site, wait_for


def run():
    with TemporaryDirectory() as scratch:
        folder = Path(scratch)
        binary = folder / "checkout-webkit"
        subprocess.run(["swiftc", "-module-cache-path", os.getenv("WEBKIT_SWIFT_CACHE", str(folder/"swift")),
                        "tests/checkout_webkit.swift", "-o", binary], check=True)
        original = Handler.do_POST
        def do_post(self):
            if self.path == "/api/checkout?fixture=expire":
                cookie = SimpleCookie(self.headers["Cookie"])[checkout.COOKIE].value
                with database.transaction(write=True) as db:
                    assert db.execute("UPDATE booking_retries SET expires=? WHERE browser_hash=? AND active=1",
                                      (now()-1,checkout.browser_hash(cookie))).rowcount == 1
                return self.json(200, {})
            return original(self)
        with patch.multiple(database, DATABASE_URL=None, DB_PATH=str(folder/"browser.sqlite3")), patch.multiple(
                "stripe_test", SECRET="", SIGNING_SECRET=""), patch.object(Handler, "do_POST", do_post):
            database.migrate()
            today = la_today()
            dates = [(today + timedelta(days=i)).isoformat() for i in range(1,12)]
            days = [date for date in dates if eligible_date("boards", date, today)][:2]
            with local_site() as origin, lose_first_response() as lost:
                subprocess.run([binary, origin, *days], timeout=82, check=True)
                assert len(lost) == 1
                job = wait_for("SELECT j.provider_reference,m.mime,d.pdf,i.checksum FROM notification_jobs j "
                               "JOIN notification_messages m ON m.job_id=j.id JOIN invoices i ON i.id=j.invoice_id "
                               "JOIN invoice_documents d ON d.invoice_id=i.id WHERE j.kind='deposit' AND j.status='sent'", ())
                assert job["provider_reference"] == "local_capture"
                message = BytesParser(policy=policy.default).parsebytes(job["mime"])
                assert [a.get_payload(decode=True) for a in message.iter_attachments()] == [job["pdf"]]
                assert sha256(job["pdf"]).hexdigest() == job["checksum"]
                with database.transaction() as db:
                    for table, expected in (("orders",3),("invoices",1),("financial_entries",1),("notification_jobs",4)):
                        assert db.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"] == expected
                print("PASS three total orders, one payment, one invoice and exact local PDF attachment")


if __name__ == "__main__":
    run()

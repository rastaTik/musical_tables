import json
import re
import secrets
import smtplib
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from email import policy
from email.parser import BytesParser
from unittest.mock import Mock, patch

import database
import notifications
import reconciliation as finance
from operations import create_booking, lookup, now
from server import Handler, admin_allowed
from test_core import DatabaseCase, test_order
from test_invoices import drain as invoices_drain


class NotificationTests(DatabaseCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict("os.environ", {"CUSTOMER_PUBLIC_URL": "http://127.0.0.1:8000",
                                                    "CUSTOMER_PDF_MAX_BYTES": "4000000"}))

    def book(self, **values):
        token = create_booking(test_order(**values))["token"]
        return token, lookup(token)["id"]

    def receive(self, order_id, purpose="deposit", **changes):
        with database.transaction(write=True) as db:
            row = finance.attempt(db, finance.get_order(db, order_id), "mock", purpose, now())
            ref = "fixture-" + row["id"]
            return finance.process(db, {**finance.attempt_event(row, ref, ref, now()), **changes}, now())

    def jobs(self, order):
        with database.transaction() as db:
            return {row["kind"]: row for row in db.execute("SELECT * FROM notification_jobs WHERE order_id=?", (order,))}

    def send(self, timestamp=None):
        while notifications.process_next(timestamp):
            pass

    def message(self, job):
        with database.transaction() as db:
            raw = db.execute("SELECT mime FROM notification_messages WHERE job_id=?", (job["id"],)).fetchone()["mime"]
        return BytesParser(policy=policy.default).parsebytes(raw)

    def change(self, order, function, *args):
        with database.transaction(write=True) as db:
            function(db, finance.get_order(db, order), *args, now())

    def test_order_received_and_verified_deposit_attach_only_ready_preliminary(self):
        _, order = self.book(locale="en")
        self.assertEqual(set(self.jobs(order)), {"received"})
        self.send()
        received = self.message(self.jobs(order)["received"])
        self.assertIn("temporarily held", received.get_body(("plain",)).get_content())
        self.assertEqual(str(received["To"]), "test@example.test")
        self.assertEqual(list(received.iter_attachments()), [])
        self.receive(order)
        self.assertEqual(set(self.jobs(order)), {"received"})
        invoices_drain()
        self.send()
        deposit = self.jobs(order)["deposit"]
        email = self.message(deposit)
        pdf, = email.iter_attachments()
        with database.transaction() as db:
            data = db.execute("SELECT pdf,number FROM invoice_documents JOIN invoices ON invoices.id=invoice_id WHERE invoices.id=?",
                              (deposit["invoice_id"],)).fetchone()
        self.assertEqual(pdf.get_payload(decode=True), bytes(data["pdf"]))
        self.assertEqual(pdf.get_filename(), "Musical-Tables-" + data["number"] + ".pdf")
        self.assertIn("awaits phone confirmation", email.get_body(("plain",)).get_content())
        self.assertIn("DEVELOPMENT", email.get_body(("html",)).get_content())

    def test_three_languages_and_safe_html(self):
        names = {"hy": "Անի Օրինակյան", "en": "<script>fixture</script>", "ru": "Анна Примерова"}
        orders = {}
        for locale, name in names.items():
            _, orders[locale] = self.book(locale=locale, contacts={"name":name,"email":locale+"@example.test",
                                                                   "phone":"555-0100","address":"90012"})
            self.receive(orders[locale])
        invoices_drain()
        self.send()
        expected = {"hy": "Կանխավճարը ստացվել է", "en":"Deposit received", "ru":"Предоплата получена"}
        for locale, order in orders.items():
            job = self.jobs(order)["deposit"]
            email = self.message(job)
            self.assertEqual(job["locale"], locale)
            self.assertIn(expected[locale], str(email["Subject"]))
            self.assertIn(expected[locale], email.get_body(("html",)).get_content())
            self.assertIn(names[locale], email.get_body(("plain",)).get_content())
            self.assertNotIn("<script>", email.get_body(("html",)).get_content())
            self.assertEqual(str(email["To"]), locale + "@example.test")

    def test_final_revision_paid_and_refund_each_use_exact_invoice_version(self):
        _, order = self.book(locale="en")
        self.receive(order)
        self.change(order, finance.transition, "confirmed")
        invoices_drain()
        self.send()
        confirmed = self.message(self.jobs(order)["confirmed"])
        self.assertIn("#balance-payment", confirmed.get_body(("plain",)).get_content())
        self.change(order, finance.revise, 15000, 1300, "admin", "Updated estimate")
        invoices_drain()
        self.send()
        updated = self.jobs(order)["updated"]
        self.assertEqual(updated["invoice_version"], 3)
        self.receive(order, "balance")
        invoices_drain()
        self.send()
        self.assertEqual(self.jobs(order)["paid"]["invoice_version"], 4)
        with database.transaction(write=True) as db:
            original = db.execute("SELECT id FROM financial_entries WHERE order_id=? AND purpose='balance'", (order,)).fetchone()["id"]
        self.change(order, finance.refund, original, "confirmed-refund", 400, "admin", "External refund settled")
        invoices_drain()
        self.send()
        self.assertEqual(self.jobs(order)["refund"]["invoice_version"], 5)
        email = self.message(self.jobs(order)["refund"])
        self.assertIn("USD 4.00", email.get_body(("plain",)).get_content())

    def test_full_deposit_combines_confirmation_and_paid_without_duplicate_event(self):
        with database.transaction(write=True) as db:
            db.execute("UPDATE deposit_settings SET basis_points=10000 WHERE method='online'")
        _, order = self.book()
        self.receive(order)
        self.change(order, finance.transition, "confirmed")
        invoices_drain()
        with database.transaction(write=True) as db:
            for event in db.execute("SELECT * FROM business_events WHERE kind='invoice_generated'").fetchall():
                finance.emit(db, order, event["kind"], event["id"].split(":",1)[1], now(), **json.loads(event["data"]))
        self.assertEqual(set(self.jobs(order)), {"received", "deposit", "paid"})
        self.send()

    def test_missing_pdf_retry_and_development_failure_simulation(self):
        _, order = self.book()
        self.send()
        self.receive(order)
        invoices_drain()
        job = self.jobs(order)["deposit"]
        with database.transaction(write=True) as db:
            row = db.execute("SELECT pdf FROM invoice_documents WHERE invoice_id=?", (job["invoice_id"],)).fetchone()
            db.execute("DELETE FROM invoice_documents WHERE invoice_id=?", (job["invoice_id"],))
        stamp = now()
        self.send(stamp)
        job = self.jobs(order)["deposit"]
        self.assertEqual((job["status"], job["failure"], job["next_retry"]), ("retry", "missing_pdf", stamp+30))
        self.assertFalse(notifications.process_next(stamp+29))
        with database.transaction(write=True) as db:
            db.execute("INSERT INTO invoice_documents VALUES (?,?)", (job["invoice_id"], row["pdf"]))
            notifications.admin_action(db, job, "simulate", "admin", "Test next retry", stamp)
        self.send(stamp+30)
        self.assertEqual(self.jobs(order)["deposit"]["failure"], "simulated_failure")
        self.send(stamp+90)
        self.assertEqual(self.jobs(order)["deposit"]["status"], "sent")

    def test_worker_restart_and_concurrent_claim_without_duplicate_capture(self):
        _, order = self.book()
        stamp = now()
        old_claim = notifications.claim_job(stamp)
        with ThreadPoolExecutor(max_workers=5) as pool:
            results = list(pool.map(lambda _: notifications.process_next(stamp+notifications.LEASE), range(5)))
        self.assertEqual(results.count(True), 1)
        job = self.jobs(order)["received"]
        self.assertEqual((job["status"], job["attempts"]), ("sent",2))
        with database.transaction() as db:
            self.assertEqual(db.execute("SELECT outcome FROM notification_attempts WHERE id=?", (old_claim["claim"],)).fetchone()["outcome"], "retry")
            self.assertEqual(db.execute("SELECT COUNT(*) AS count FROM notification_messages").fetchone()["count"],1)

    def test_abandoned_dispatch_requires_reconciliation_and_admin_resend_audit(self):
        _, order = self.book()
        stamp = now()
        job = notifications.claim_job(stamp)
        with database.transaction(write=True) as db:
            db.execute("UPDATE notification_jobs SET dispatching=1 WHERE id=?", (job["id"],))
        self.assertFalse(notifications.process_next(stamp+notifications.LEASE))
        job = self.jobs(order)["received"]
        self.assertEqual(job["status"], "uncertain")
        with database.transaction(write=True) as db:
            notifications.admin_action(db, job, "not_accepted", "admin", "Verified no SMTP acceptance", stamp)
        self.send(stamp)
        job = self.jobs(order)["received"]
        handler = Mock(admin_user={"id":"admin"}, admin_locale="en")
        Handler.admin_post(handler, f'/admin/notifications/{job["id"]}', {"action":"resend","reason":"Requested copy"})
        self.assertEqual(handler.admin_page.call_args.args[-1],422)
        Handler.admin_post(handler, f'/admin/notifications/{job["id"]}', {"action":"resend","reason":"Requested copy","confirmed":"1"})
        self.send()
        with database.transaction() as db:
            new = db.execute("SELECT * FROM notification_jobs WHERE resend_of=?", (job["id"],)).fetchone()
            self.assertEqual(new["status"], "sent")
            self.assertNotEqual(str(self.message(new)["Message-ID"]),str(self.message(job)["Message-ID"]))
            audit = db.execute("SELECT subject FROM audits WHERE operation='notification_resend'").fetchone()
            self.assertEqual(json.loads(audit["subject"])["actor"], "admin")

    def test_smtp_error_classification_without_network(self):
        connection = Mock()
        @contextmanager
        def stub(*args):
            yield connection
        with patch.object(notifications, "DEVELOPMENT", False), patch.object(notifications, "connect", stub), patch.dict(
            "os.environ", {"CUSTOMER_SMTP_ENABLED":"1", "CUSTOMER_SMTP_APPROVED":"1", "CUSTOMER_SMTP_HOST":"smtp.example.com",
                           "CUSTOMER_SMTP_FROM":"orders@example.com", "CUSTOMER_PUBLIC_URL":"https://orders.example.com",
                           "CUSTOMER_LINK_SECRET": secrets.token_urlsafe(48)}
        ):
            for error, expected in ((smtplib.SMTPDataError(451,b"redacted"),notifications.Retry),
                                    (smtplib.SMTPDataError(550,b"redacted"),notifications.Permanent),
                                    (smtplib.SMTPServerDisconnected(),notifications.Uncertain)):
                connection.send_message.side_effect = error
                with self.assertRaises(expected):
                    notifications.smtp_deliver(Mock())

    def test_secure_link_token_pdf_fallback_and_permissions(self):
        _, order = self.book()
        _, other = self.book()
        self.receive(order)
        invoices_drain()
        with patch.dict("os.environ", {"CUSTOMER_PDF_MAX_BYTES":"0"}):
            self.send()
        job = self.jobs(order)["deposit"]
        self.assertEqual(job["attachment_mode"],"link")
        email = self.message(job)
        self.assertEqual(list(email.iter_attachments()),[])
        text = email.get_body(("plain",)).get_content()
        token = re.search(r"/order/([A-Za-z0-9_-]{43})", text)[1]
        self.assertEqual(lookup(token)["id"],order)
        self.assertNotEqual(lookup(token)["id"],other)
        self.assertIn("/invoices/"+job["invoice_id"], text)
        for method in ("GET","POST"):
            self.assertFalse(admin_allowed("staff",method,"/admin/notifications/" + job["id"]))
            self.assertTrue(admin_allowed("admin",method,"/admin/notifications/" + job["id"]))
        with database.transaction() as db:
            self.assert_database_integrity(db)

    def test_admin_password_reset_keeps_its_separate_sender_and_content(self):
        import admin_auth
        import mail_transport

        connection = Mock()
        @contextmanager
        def stub(*args):
            self.assertEqual(args[:4], ("reset.example.test", "starttls", 587, 8))
            yield connection

        with patch.object(mail_transport, "connect", stub), patch.dict("os.environ", {
            "ADMIN_SMTP_HOST":"reset.example.test", "ADMIN_SMTP_PORT":"587", "ADMIN_SMTP_SECURITY":"starttls",
            "ADMIN_SMTP_FROM":"admin@example.test",
        }):
            admin_auth.send_reset("owner@example.test", "https://reset.example.test/reset", "Reset", "Administrator reset")
        mail = connection.send_message.call_args.args[0]
        self.assertEqual(str(mail["From"]), "admin@example.test")
        self.assertIn("https://reset.example.test/reset", mail.get_content())
        self.assertEqual(list(mail.iter_attachments()), [])

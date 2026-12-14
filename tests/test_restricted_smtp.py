from contextlib import contextmanager
from email import policy
from email.parser import BytesParser
from hashlib import sha256
from io import BytesIO
import json
import secrets
import smtplib
from unittest.mock import Mock, patch

import database
import admin_auth
import email_settings_admin
import notifications
import restricted_smtp as smtp
from business import Rejected
from operations import create_booking, lookup, now
from server import Handler, admin_allowed
from test_core import DatabaseCase, test_order
from test_invoices import drain


class RestrictedSmtpTests(DatabaseCase):
    def setUp(self):
        super().setUp()
        self.stamp = now()
        self.enterContext(patch.multiple("stripe_test", BASE_URL="http://127.0.0.1:8000",
                                        SECRET="", SIGNING_SECRET=""))
        self.read = self.enterContext(patch.object(smtp.smtp_keychain, "credential", return_value="fixture"))
        self.connection = Mock()
        self.captured = []
        self.connection.send_message.side_effect = self.capture
        self.enterContext(patch.object(notifications, "connect", self.connect))

    def capture(self, message, *, from_addr, to_addrs):
        self.assertEqual((from_addr, to_addrs), (smtp.SENDER, [smtp.RECIPIENT]))
        self.captured.append(BytesParser(policy=policy.default).parsebytes(message.as_bytes()))
        return {}

    @contextmanager
    def connect(self, host, tls, port, timeout, username, password):
        self.assertEqual((host, tls, port, username, password), ("smtp.mail.ru", "tls", 465, smtp.SENDER, "fixture"))
        yield self.connection

    def enable(self, approved=True, enabled=1, received=1, deposit=1):
        with database.transaction(write=True) as db:
            smtp.update(db, enabled, received, deposit, approved, "owner-fixture", self.stamp)

    def issue(self, timestamp=None):
        with database.transaction(write=True) as db:
            return smtp.issue(db, self.stamp if timestamp is None else timestamp)

    def book(self, token="", locale="en", contacts=None):
        contacts = smtp.TEST_CONTACTS if contacts is None else contacts
        return create_booking(test_order(locale=locale, contacts=contacts), smtp_test_token=token)["token"]

    def process(self):
        while notifications.process_next(now()):
            pass

    def test_default_persistence_roles_and_csrf(self):
        with database.transaction() as db:
            self.assertEqual(smtp.settings(db)["enabled"], 0)
            for locale in ("hy", "en", "ru"):
                page = email_settings_admin.page(db, locale)
                self.assertIn("SMTP", page)
                self.assertNotIn('name="password"', page)
        with self.assertRaises(Rejected):
            self.enable(approved=False)
        self.enable()
        with database.transaction() as db:
            self.assertTrue(smtp.active(smtp.settings(db)))
        for path in (smtp.SETTINGS, smtp.CHECKOUT):
            for method in ("GET", "POST"):
                self.assertTrue(admin_allowed("super_admin", method, path))
                self.assertFalse(admin_allowed("admin", method, path))
                self.assertFalse(admin_allowed("staff", method, path))
            handler = Mock(path_only=path, headers={"Origin": "https://unapproved.example"})
            Handler.do_POST(handler)
            handler.json.assert_called_once_with(403, {"error": "invalid"})
            handler.admin_context.assert_not_called()

    def test_admin_enablement_and_checkout_each_require_confirmation(self):
        admin_auth.bootstrap("smtp-owner@example.test", "isolated owner fixture password")
        token = admin_auth.login("smtp-owner@example.test", "isolated owner fixture password", "127.0.0.1")
        handler = Mock(admin_locale="en", admin_user=admin_auth.account_for(token), admin_token=token)
        handler.guard_admin.side_effect = lambda db, method, path: Handler.guard_admin(handler, db, method, path)
        payload = {"action": "save", "enabled": "1", "received": "1", "deposit": "1"}
        Handler.email_settings_post(handler, smtp.SETTINGS, payload)
        self.assertIn('name="confirmed"', handler.admin_page.call_args.args[1])
        with database.transaction() as db:
            self.assertFalse(smtp.active(smtp.settings(db)))
        Handler.email_settings_post(handler, smtp.SETTINGS, {**payload, "confirmed": "1"})
        handler.redirect.assert_called_once_with(smtp.SETTINGS)
        Handler.email_settings_post(handler, smtp.CHECKOUT, {"action": "checkout"})
        self.assertEqual(handler.admin_page.call_args.args[2], 422)
        Handler.email_settings_post(handler, smtp.CHECKOUT, {"action": "checkout", "confirmed": "1"})
        headers = dict(handler.respond.call_args.kwargs["headers"])
        self.assertEqual(headers["Location"], "/en/signature-boards")
        self.assertIn("Path=/api/bookings; Max-Age=1200; HttpOnly; SameSite=Strict", headers["Set-Cookie"])

    def test_settings_health_matches_only_current_external_delivery(self):
        self.enable()
        order = lookup(self.book(self.issue()))
        self.process()
        with database.transaction(write=True) as db:
            self.assertIn("SMTP accepted", email_settings_admin.page(db, "en"))
            db.execute("UPDATE notification_jobs SET provider_reference=? WHERE order_id=?",
                       ("local_capture", order["id"]))
            self.assertIn("Awaiting an approved SMTP submission", email_settings_admin.page(db, "en"))

    def test_deposit_eligibility_requires_test_preliminary_invoice(self):
        self.enable()
        token = self.book(self.issue())
        Handler.start_payment(Mock(), "en", token, "deposit", "1")
        drain()
        with database.transaction(write=True) as db:
            job = db.execute("SELECT * FROM notification_jobs WHERE kind='deposit'").fetchone()
            self.assertTrue(smtp.eligible(db, job, "attachment"))
            self.assertFalse(smtp.eligible(db, job, "link"))
            db.execute("UPDATE invoices SET number=? WHERE id=?", ("MT-OTHER", job["invoice_id"]))
            self.assertFalse(smtp.eligible(db, job, "attachment"))

    def test_only_new_armed_orders_and_two_events_with_exact_invoice(self):
        self.book()
        self.enable()
        self.book()
        token = self.book(self.issue(), locale="ru")
        with database.transaction() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) AS n FROM local_smtp_orders").fetchone()["n"], 1)
        self.process()
        self.assertEqual(len(self.captured), 1)
        self.assertIn("Заказ", str(self.captured[0]["Subject"]))
        self.assertEqual(list(self.captured[0].iter_attachments()), [])
        Handler.start_payment(Mock(), "ru", token, "deposit", "1")
        drain()
        self.process()
        self.assertEqual(len(self.captured), 2)
        deposit = self.captured[1]
        self.assertTrue(str(deposit["Subject"]).startswith("[TEST] "))
        pdf, = deposit.iter_attachments()
        self.assertIn("MT-TEST-", pdf.get_filename())
        with database.transaction() as db:
            row = db.execute("SELECT i.number,d.pdf FROM invoices i JOIN invoice_documents d ON i.id=d.invoice_id "
                             "WHERE i.order_id=? AND i.kind='preliminary'", (lookup(token)["id"],)).fetchone()
            self.assertEqual(sha256(pdf.get_payload(decode=True)).digest(), sha256(bytes(row["pdf"])).digest())
            self.assertEqual(db.execute("SELECT COUNT(*) AS n FROM notification_jobs "
                                        "WHERE provider_reference='local_capture'").fetchone()["n"], 2)
        with self.assertRaises(Rejected):
            Handler.start_payment(Mock(), "ru", token, "deposit", "1")
        drain()
        self.process()
        self.assertEqual(len(self.captured), 2)

    def test_recipient_single_use_expiry_and_disable_at_submission(self):
        self.enable()
        expired = self.issue(self.stamp - 1200)
        with self.assertRaises(Rejected):
            self.book(expired)
        token = self.issue()
        with self.assertRaises(Rejected):
            self.book(token, contacts={**smtp.TEST_CONTACTS, "email": "unapproved@example.test"})
        with self.assertRaises(Rejected):
            self.book(token, contacts={**smtp.TEST_CONTACTS, "notes": "Customer information"})
        with self.assertRaises(Rejected):
            self.book(token, contacts={**smtp.TEST_CONTACTS, "address": "100 Other Street, Los Angeles, CA 90012"})
        self.book(token)
        with self.assertRaises(Rejected):
            self.book(token)

        @contextmanager
        def disable_before_data(*args):
            self.enable(enabled=0)
            yield self.connection

        with patch.object(notifications, "connect", disable_before_data):
            self.process()
        self.assertEqual(self.captured, [])
        with database.transaction() as db:
            self.assertEqual(db.execute("SELECT provider_reference FROM notification_jobs").fetchone()["provider_reference"],
                             "local_capture")

    def test_browser_checkout_accepts_reported_zip_and_test_note_once(self):
        self.enable()
        token = self.issue()
        body = test_order(locale="en", contacts={**smtp.TEST_CONTACTS, "address": "90012", "notes": "Automatic SMTP TEST"},
                          items=[{"sku": "fruit", "variant": "medium", "quantity": 10}], expected_total=70000,
                          expected_deposit=7000)
        raw = json.dumps(body).encode()
        headers = {"Content-Length": str(len(raw)), "Idempotency-Key": secrets.token_hex(32),
                   "Cookie": f"{smtp.COOKIE}={token}"}

        def submit(origin):
            request = Mock(path_only="/api/bookings", headers={**headers, "Origin": origin},
                           rfile=BytesIO(raw), client_address=("127.0.0.1", 0))
            with patch("portal_access.allowed", return_value=True):
                Handler.do_POST(request)
            return request

        blocked = submit("http://127.0.0.1:7999")
        blocked.json.assert_called_once_with(403, {"error": "invalid"})
        for _ in range(2):
            response = submit("http://127.0.0.1:8000")
            response.json.assert_not_called()
            status, content, _ = response.respond.call_args.args
            self.assertEqual(status, 201)
            self.assertEqual((json.loads(content)["total"], json.loads(content)["deposit"]), (70000, 7000))
            self.assertIn("Max-Age=0", dict(response.respond.call_args.kwargs["headers"])["Set-Cookie"])
        with database.transaction() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) AS n FROM orders").fetchone()["n"], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) AS n FROM local_smtp_checkout_tokens").fetchone()["n"], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) AS n FROM local_smtp_orders").fetchone()["n"], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) AS n FROM notification_jobs WHERE kind='received'").fetchone()["n"], 1)
        self.process()
        self.assertEqual(len(self.captured), 1)

    def test_manual_test_is_confirmed_idempotent_and_never_retries_uncertain(self):
        self.enable()
        identifier = "a" * 32
        with database.transaction(write=True) as db:
            with self.assertRaises(Rejected):
                smtp.queue_test(db, identifier, "en", False, self.stamp)
            for _ in range(2):
                smtp.queue_test(db, identifier, "en", True, self.stamp)
        self.connection.send_message.side_effect = smtplib.SMTPServerDisconnected("fixture after DATA")
        self.assertTrue(smtp.run_test())
        self.assertFalse(smtp.run_test())
        self.connection.send_message.assert_called_once()
        with database.transaction() as db:
            job = db.execute("SELECT status,failure FROM local_smtp_tests").fetchone()
            self.assertEqual((job["status"], job["failure"]), ("uncertain", "smtp_outcome_unknown"))

    def test_restart_reads_keychain_and_resumes_persisted_queue(self):
        self.enable(received=1, deposit=0)
        self.book(self.issue(), locale="hy")
        stop = Mock()
        stop.is_set.side_effect = [False, True]
        notifications.run(stop)
        self.assertGreaterEqual(self.read.call_count, 2)
        self.assertEqual(len(self.captured), 1)
        self.assertEqual(smtp.credential_status(), "ready")
        self.captured[0]["Bcc"] = "unapproved@example.test"
        with self.assertRaises(smtp.Suppressed):
            smtp.check_envelope(self.captured[0])
        with database.transaction() as db:
            self.assertNotIn("fixture", str(tuple(smtp.settings(db))))

    def test_local_capture_only_never_dispatches_existing_approved_jobs(self):
        self.enable()
        self.book()
        self.book(self.issue())
        identifier = "b" * 32
        with database.transaction(write=True) as db:
            smtp.queue_test(db, identifier, "en", True, self.stamp)
        stop = Mock()
        stop.is_set.side_effect = [False, False, True]
        with patch.dict("os.environ", {"CUSTOMER_MAIL_LOCAL_CAPTURE_ONLY": "1"}):
            notifications.run(stop)
            self.assertFalse(smtp.available())
        self.read.assert_not_called()
        self.connection.send_message.assert_not_called()
        self.assertEqual(self.captured, [])
        with database.transaction() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) AS n FROM notification_jobs "
                                        "WHERE provider_reference='local_capture'").fetchone()["n"], 2)
            self.assertEqual(db.execute("SELECT status FROM local_smtp_tests WHERE id=?", (identifier,)).fetchone()["status"],
                             "queued")


class RestrictedSmtpUpgradeTests(DatabaseCase):
    def setUp(self):
        paths = database.migration_paths()
        with patch.object(database, "migration_paths", return_value=[p for p in paths if p.name[:3] <= "012"]):
            super().setUp()

    def test_upgrade_from_012_preserves_order_and_outbox_and_starts_disabled(self):
        token = create_booking(test_order())["token"]
        order_id = lookup(token)["id"]
        with database.transaction() as db:
            self.assertTrue(any(name.startswith("012_") for name in database.migration_versions(db)))
            original = dict(db.execute("SELECT * FROM notification_jobs WHERE order_id=?", (order_id,)).fetchone())
        database.migrate()
        database.migrate()
        self.assertEqual(lookup(token)["id"], order_id)
        with database.transaction() as db:
            self.assertEqual(database.migration_versions(db), {p.name for p in database.migration_paths()})
            self.assertEqual(dict(db.execute("SELECT * FROM notification_jobs WHERE order_id=?", (order_id,)).fetchone()), original)
            config = smtp.settings(db)
            self.assertEqual((config["enabled"], config["approval"]), (0, ""))

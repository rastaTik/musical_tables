from concurrent.futures import ThreadPoolExecutor
import json
from unittest.mock import Mock, patch

import checkout
import database
import invoices
import notifications
from business import Rejected
from operations import capacity, create_booking, lookup, now, receipt_token, reserve, token_hash
from portal_access import change
import reconciliation as finance
from server import Handler
from test_core import DatabaseCase, test_order


class CheckoutTests(DatabaseCase):
    def prepare(self, browser=""):
        result, issued = checkout.control("prepare", browser, "", now())
        return issued or browser, result["attempt"]

    def submit(self, browser, attempt, body=None):
        return create_booking(body or test_order(), browser=browser, attempt=attempt)

    def count(self, db, table):
        return db.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"]

    def test_concurrent_same_browser_preparation_and_submission_share_one_result(self):
        browser, attempt = self.prepare()
        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(set(pool.map(lambda _: self.prepare(browser), range(8))), {(browser, attempt)})
            results = list(pool.map(lambda _: self.submit(browser, attempt), range(8)))
        self.assertEqual(results, [results[0]] * 8)
        with database.transaction() as db:
            for table in ("orders", "booking_retries", "business_events", "notification_jobs"):
                self.assertEqual(self.count(db, table), 1)
            row = db.execute("SELECT * FROM booking_retries").fetchone()
            self.assertNotEqual(row["key_hash"], checkout.key(browser, attempt))
        self.assertEqual(checkout.control("recover", browser, attempt, now())[0]["token"], results[0]["token"])
        with self.assertRaisesRegex(Rejected, "checkout_conflict"):
            self.submit(browser, attempt, test_order(payment="cash"))

    def test_cross_browser_and_revoked_receipt_cannot_be_recovered(self):
        browser, attempt = self.prepare()
        original = self.submit(browser, attempt)
        unrelated, _ = self.prepare()
        for action, reference in (("recover", attempt), ("recover_order", original["cart"]["reference"]),
                                  ("status", original["cart"]["reference"])):
            with self.assertRaisesRegex(Rejected, "checkout_attempt"):
                checkout.control(action, unrelated, reference, now())
        with self.assertRaisesRegex(Rejected, "checkout_attempt"):
            self.submit(unrelated, attempt)
        with database.transaction(write=True) as db:
            change(db, lookup(original["token"], db)["id"], "rotate", "fixture", "fixture", now())
        with self.assertRaisesRegex(Rejected, "checkout_attempt"):
            checkout.control("recover", browser, attempt, now())

    def test_intentional_new_keeps_original_order_and_rejects_stale_tab(self):
        browser, attempt = self.prepare()
        first = self.submit(browser, attempt)
        new = checkout.control("new", browser, attempt, now())[0]["attempt"]
        with self.assertRaisesRegex(Rejected, "checkout_attempt"):
            self.submit(browser, attempt)
        other = self.submit(browser, new)
        self.assertNotEqual(first["token"], other["token"])
        self.assertEqual(checkout.control("recover_order", browser, first["cart"]["reference"], now())[0]["token"],
                         first["token"])
        with self.assertRaisesRegex(Rejected, "checkout_attempt"):
            checkout.control("new", browser, attempt, now())

    def test_expired_checkout_cannot_be_recovered_or_silently_reopened(self):
        browser, attempt = self.prepare()
        result = self.submit(browser, attempt)
        with database.transaction(write=True) as db:
            db.execute("UPDATE booking_retries SET expires=?", (now()-1,))
        self.assertEqual(checkout.control("prepare", browser, "", now())[0], {"state":"expired", "attempt":attempt})
        with self.assertRaisesRegex(Rejected, "checkout_attempt"):
            self.submit(browser, attempt)
        with self.assertRaisesRegex(Rejected, "checkout_attempt"):
            checkout.control("recover", browser, attempt, now())
        self.assertEqual(lookup(result["token"])["status"], "held")
        self.assertNotEqual(checkout.control("new", browser, attempt, now())[0]["attempt"], attempt)

    def test_independent_browsers_compete_for_remaining_capacity(self):
        attempts = [self.prepare() for _ in range(8)]
        def compete(pair):
            try:
                return self.submit(*pair)["status"]
            except Rejected as error:
                return str(error)
        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertCountEqual(pool.map(compete, attempts), ["held"] * 3 + ["capacity"] * 5)
        with database.transaction() as db:
            self.assertEqual(self.count(db, "orders"), 3)
            self.assertEqual(capacity(db, test_order()["date"], now()), 0)

    def test_booking_and_outbox_roll_back_together_and_retry(self):
        browser, attempt = self.prepare()
        with patch("notifications.capture", side_effect=RuntimeError("synthetic outbox failure")):
            with self.assertRaises(RuntimeError):
                self.submit(browser, attempt)
        with database.transaction() as db:
            for table in ("orders", "business_events", "notification_jobs", "invoices", "financial_entries"):
                self.assertEqual(self.count(db, table), 0)
            self.assertEqual(checkout.current(db, checkout.browser_hash(browser))["request_hash"], "")
        original = self.submit(browser, attempt)
        self.assertEqual(self.submit(browser, attempt), original)

    def test_database_constraint_failure_rolls_back_the_retry_and_outbox(self):
        browser, attempt = self.prepare()
        def violate_order_constraint(db, *args):
            _, order_id = reserve(db, *args)
            db.execute("INSERT INTO orders SELECT * FROM orders WHERE id=?", (order_id,))
        with patch("operations.reserve", side_effect=violate_order_constraint):
            with self.assertRaises(Exception) as raised:
                self.submit(browser, attempt)
            self.assertIn(type(raised.exception).__name__, {"IntegrityError", "UniqueViolation"})
        with database.transaction() as db:
            self.assertEqual(self.count(db, "orders"), 0)
            self.assertEqual(self.count(db, "notification_jobs"), 0)
            self.assertFalse(checkout.current(db, checkout.browser_hash(browser))["request_hash"])
        self.assertEqual(self.submit(browser, attempt)["status"], "held")

    def test_changed_capacity_and_quote_are_revalidated_on_the_same_attempt(self):
        browser, attempt = self.prepare()
        with database.transaction(write=True) as db:
            db.execute("UPDATE calendar_defaults SET capacity=0 WHERE service='all'")
        with self.assertRaisesRegex(Rejected, "capacity"):
            self.submit(browser, attempt)
        with database.transaction(write=True) as db:
            db.execute("UPDATE calendar_defaults SET capacity=3 WHERE service='all'")
        with self.assertRaisesRegex(Rejected, "price_changed"):
            self.submit(browser, attempt, test_order(expected_total=1))
        self.assertEqual(self.submit(browser, attempt)["status"], "held")

    def test_mock_deposit_rollback_concurrent_retry_and_invoice_worker_interruption(self):
        browser, attempt = self.prepare()
        booking = self.submit(browser, attempt)
        def pay(_=None):
            try:
                Handler.start_payment(Mock(), "en", booking["token"], "deposit", "1")
                return "applied"
            except Rejected:
                return "rejected"
        with patch.multiple("stripe_test", SECRET="", SIGNING_SECRET=""):
            with patch("notifications.capture", side_effect=RuntimeError("synthetic payment transaction failure")):
                with self.assertRaises(RuntimeError):
                    pay()
            with database.transaction() as db:
                for table in ("payment_attempts", "verified_payment_events", "financial_entries", "invoices"):
                    self.assertEqual(self.count(db, table), 0)
            with ThreadPoolExecutor(max_workers=5) as pool:
                self.assertCountEqual(pool.map(pay, range(5)), ["applied"] + ["rejected"] * 4)
        class Interrupted(BaseException):
            pass
        with patch("invoice_pdf.render", side_effect=Interrupted):
            with self.assertRaises(Interrupted):
                invoices.render_next()
        with patch("operations.now", return_value=now()+181):
            self.assertTrue(invoices.render_next())
            self.assertFalse(invoices.render_next())
        while notifications.process_next(now()+182):
            pass
        with database.transaction() as db:
            for table in ("payment_attempts", "verified_payment_events", "financial_entries", "invoices", "invoice_documents"):
                self.assertEqual(self.count(db, table), 1)
            self.assertEqual(self.count(db, "notification_jobs"), 2)
            self.assertEqual(self.count(db, "notification_messages"), 2)

    def test_checkout_races_late_verified_deposit_after_hold_expiry(self):
        browser, attempt = self.prepare()
        booked = self.submit(browser, attempt)
        order = lookup(booked["token"])
        with database.transaction(write=True) as db:
            db.execute("UPDATE calendar_defaults SET capacity=1 WHERE service='all'")
            pending = finance.attempt(db, order, "mock", "deposit", now())
            event = finance.attempt_event(pending, "fixture-event", "fixture-transaction", now())
            db.execute("UPDATE orders SET expires=? WHERE id=?", (now()-1,order["id"]))
        competitor = self.prepare()
        def complete_old():
            with database.transaction(write=True) as db:
                return finance.process(db, event, now())
        def compete():
            try:
                return self.submit(*competitor)["status"]
            except Rejected as error:
                return str(error)
        with ThreadPoolExecutor(max_workers=2) as pool:
            late, fresh = pool.submit(complete_old), pool.submit(compete)
            self.assertIn((late.result(), fresh.result()), (("applied", "capacity"), ("reservation_conflict", "held")))
        with database.transaction() as db:
            self.assertEqual(capacity(db, order["event_date"], now()), 0)
            self.assertEqual(self.count(db, "financial_entries"), 1)


class CheckoutUpgradeTests(DatabaseCase):
    def setUp(self):
        paths = [p for p in database.migration_paths() if p.name[:3] <= "013"]
        with patch.object(database, "migration_paths", return_value=paths):
            super().setUp()

    def test_legacy_booking_retry_and_order_survive_additive_migration(self):
        request = test_order()
        legacy_key = "77" * 32
        fingerprint = token_hash(json.dumps(request, sort_keys=True, separators=(",", ":")))
        with database.transaction(write=True) as db:
            original, identifier = reserve(db, request, receipt_token(legacy_key))
            db.execute("INSERT INTO booking_retries VALUES (?,?,?,?)",
                       (token_hash(legacy_key), fingerprint, original["status"], identifier))
        database.migrate()
        self.assertEqual(create_booking(request, legacy_key), original)
        self.assertEqual(lookup(original["token"])["id"], identifier)
        with database.transaction() as db:
            row = db.execute("SELECT browser_hash,expires FROM booking_retries").fetchone()
            self.assertIsNone(row["browser_hash"])
            self.assertIsNone(row["expires"])

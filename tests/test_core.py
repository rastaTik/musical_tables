import os
import secrets
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from unittest.mock import patch

import database
from business import Rejected, deposit_for, eligible_date, la_today, price_order
from operations import create_booking, lookup, now, settle


def test_order(**overrides):
    day = next(la_today() + timedelta(days=i) for i in range(1, 8)
               if eligible_date("boards", (la_today() + timedelta(days=i)).isoformat(), la_today()))
    return {
        "key": "boards", "locale": "hy", "date": day.isoformat(), "payment": "online",
        "accepted": True, "order": {"cheese": {"size": 0, "qty": 2}},
        "contacts": {"name": "Test Customer", "phone": "555-0100", "email": "test@example.test", "address": "90012"},
        **overrides,
    }


class PricingTests(unittest.TestCase):
    def test_deposits_and_rounding(self):
        self.assertEqual(deposit_for(100000, "online"), 10000)
        self.assertEqual(deposit_for(100000, "cash"), 30000)
        self.assertEqual(deposit_for(105, "online"), 11)
        self.assertEqual(105 - deposit_for(105, "cash"), 73)

    def test_wedding_caviar(self):
        _, amount = price_order("weddings", {"package": "basic", "caviar": True})
        self.assertEqual(amount, 92000)

    def test_seasonal_window(self):
        self.assertTrue(eligible_date("seasonal", "2026-11-26", date(2026, 11, 5)))
        self.assertFalse(eligible_date("seasonal", "2026-11-27", date(2026, 11, 5)))
        self.assertFalse(eligible_date("seasonal", "2026-11-26", date(2026, 10, 1)))

    def test_invalid_quantity(self):
        with self.assertRaises(Rejected):
            price_order("boards", {"order": {"cheese": {"size": 0, "qty": -1}}})


class DatabaseCase(unittest.TestCase):
    def setUp(self):
        url = os.getenv("TEST_DATABASE_URL")
        self.enterContext(patch.object(database, "DATABASE_URL", url))
        if url:
            import psycopg
            from psycopg import sql
            config = database.private_postgres(url)
            schema_name = "test_" + secrets.token_hex(10)
            schema = sql.Identifier(schema_name)
            with psycopg.connect(**config, connect_timeout=5) as connection:
                connection.execute(sql.SQL("CREATE SCHEMA {}").format(schema))

            def drop_schema():
                with psycopg.connect(**config, connect_timeout=5) as connection:
                    connection.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))

            self.addCleanup(drop_schema)
            self.enterContext(patch.object(database, "DB_SCHEMA", schema_name))
        else:
            directory = self.enterContext(tempfile.TemporaryDirectory())
            self.enterContext(patch.object(database, "DB_PATH", os.path.join(directory, "test.sqlite3")))
        database.migrate()

    def assert_database_integrity(self, db):
        if database.DATABASE_URL:
            self.assertFalse(db.execute("SELECT 1 FROM pg_constraint WHERE connamespace=current_schema()::regnamespace "
                                        "AND NOT convalidated").fetchone())
        else:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())


class PersistenceTests(DatabaseCase):
    def test_concurrent_booking_retries_share_one_order_and_hold(self):
        request = test_order()
        retry_key = "ab" * 32
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(lambda _: create_booking(request, retry_key), range(6)))
        self.assertTrue(all(result == results[0] for result in results))
        self.assertEqual(lookup(results[0]["token"])["status"], "held")
        with database.transaction() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) AS count FROM orders").fetchone()["count"], 1)
        with self.assertRaisesRegex(Rejected, "invalid"):
            create_booking({**request, "payment": "cash"}, retry_key)

    def test_class_retry_preserves_original_result_when_class_fills(self):
        request = test_order(key="los-angeles")
        retry_key = "de" * 32
        original = create_booking(request, retry_key)
        for _ in range(5):
            create_booking(request)
        self.assertEqual(create_booking(request)["status"], "waitlisted")
        self.assertEqual(create_booking(request, retry_key), original)
        with database.transaction() as db:
            count = db.execute("SELECT COUNT(*) AS count FROM class_registrations").fetchone()["count"]
        self.assertEqual(count, 7)

    def test_invalid_service_zip(self):
        request = test_order()
        request["contacts"]["address"] = "10001"
        with self.assertRaisesRegex(Rejected, "area"):
            create_booking(request)

    def test_concurrent_capacity(self):
        def reserve(_):
            try:
                return create_booking(test_order())["status"]
            except Rejected as exc:
                return str(exc)

        with ThreadPoolExecutor(max_workers=8) as pool:
            outcomes = list(pool.map(reserve, range(8)))
        self.assertEqual(outcomes.count("held"), 3)
        self.assertEqual(outcomes.count("capacity"), 5)

    def test_payment_amount_currency_and_duplicate(self):
        booking = create_booking(test_order())
        order = lookup(booking["token"])
        self.assertEqual(order["locale"], "hy")
        self.assertEqual(order["total"], 13000)
        self.assertFalse(settle(order["id"], "wrong-amount", 1, "usd", now()))
        self.assertFalse(settle(order["id"], "wrong-currency", 1300, "amd", now()))
        self.assertTrue(settle(order["id"], "first", 1300, "usd", now()))
        self.assertTrue(settle(order["id"], "first", 1300, "usd", now()))
        self.assertFalse(settle(order["id"], "second", 1300, "usd", now()))
        self.assertEqual(lookup(booking["token"])["status"], "awaiting_confirmation")
        with database.transaction() as db:
            self.assertEqual(len(db.execute("SELECT * FROM payments").fetchall()), 1)

    def test_expired_hold_releases_capacity(self):
        request = test_order()
        booked = create_booking(request)
        with database.transaction(write=True) as db:
            db.execute("UPDATE orders SET expires = ?", (now() - 1,))
        for _ in range(3):
            create_booking(request)
        order = lookup(booked["token"])
        self.assertTrue(settle(order["id"], "delayed", order["deposit"], "usd", order["expires"] - 1))
        self.assertEqual(lookup(booked["token"])["status"], "payment_review")

    def test_class_waitlist_is_per_city(self):
        for _ in range(6):
            self.assertEqual(create_booking(test_order(key="los-angeles"))["status"], "pending")
        self.assertEqual(create_booking(test_order(key="los-angeles"))["status"], "waitlisted")
        self.assertEqual(create_booking(test_order(key="yerevan"))["status"], "pending")

class StripeWebhookTests(DatabaseCase):
    # Exercise the signed endpoint contract with a test fixture and no external charges.
    def test_signed_deposit_event(self):
        import hashlib
        import hmac
        import json

        import stripe_test

        booking = create_booking(test_order())
        order = lookup(booking["token"])
        from reconciliation import attempt
        timestamp = now()
        with database.transaction(write=True) as db:
            payment_attempt = attempt(db, order, "stripe_test", "deposit", timestamp)
        event = {
            "id": "evt_fixture", "type": "checkout.session.completed", "livemode": False, "created": timestamp,
            "data": {"object": {
                "payment_status": "paid", "mode": "payment", "client_reference_id": order["id"],
                "id": "cs_test_fixture",
                "metadata": {"attempt_id": payment_attempt["id"], "purpose": "deposit", "revision": "1"},
                "payment_intent": "pi_test_fixture", "amount_total": order["deposit"], "currency": "usd",
            }},
        }
        raw = json.dumps(event).encode()
        secret = "whsec_test_fixture"
        digest = hmac.new(secret.encode(), str(timestamp).encode() + b"." + raw, hashlib.sha256).hexdigest()
        header = f"t={timestamp},v1={digest}"
        with patch.object(stripe_test, "SIGNING_SECRET", secret), patch.object(stripe_test, "SECRET", "sk_test_fixture"):
            with self.assertRaisesRegex(Rejected, "signature"):
                stripe_test.webhook(raw + b" ", header)
            self.assertTrue(stripe_test.webhook(raw, header))
            self.assertTrue(stripe_test.webhook(raw, header))
        self.assertEqual(lookup(booking["token"])["status"], "awaiting_confirmation")

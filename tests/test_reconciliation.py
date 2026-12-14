from concurrent.futures import ThreadPoolExecutor

import database
import reconciliation as finance
from business import Rejected
from operations import create_booking, lookup, now
from server import admin_allowed
from test_core import DatabaseCase, test_order


class ReconciliationTests(DatabaseCase):
    def order(self, **values):
        self.token = create_booking(test_order(**values))["token"]
        return lookup(self.token)

    def open_attempt(self, order, purpose="deposit", timestamp=None):
        with database.transaction(write=True) as db:
            return finance.attempt(db, finance.get_order(db, order["id"]), "stripe_test", purpose, timestamp or now())

    def event(self, row, event_id="evt_one", reference="pi_one", **changes):
        event = finance.attempt_event(row, event_id, reference, now())
        return {**event, "session_id": "cs_test_" + row["id"], **changes}

    def process(self, event, timestamp=None):
        with database.transaction(write=True) as db:
            return finance.process(db, event, timestamp or now())

    def financial(self, order):
        with database.transaction() as db:
            return finance.finances(db, finance.get_order(db, order["id"]), now())

    def action(self, callback, order, *args):
        with database.transaction(write=True) as db:
            return callback(db, finance.get_order(db, order["id"]), *args, now())

    def confirmed(self, **values):
        order = self.order(**values)
        self.assertEqual(self.process(self.event(self.open_attempt(order))), "applied")
        self.action(finance.transition, order, "confirmed")
        return order

    def test_deposit_attempt_and_event_deduplication(self):
        order = self.order()
        with ThreadPoolExecutor(max_workers=4) as pool:
            ids = list(pool.map(lambda _: self.open_attempt(order)["id"], range(4)))
        self.assertEqual(len(set(ids)), 1)
        event = self.event(self.open_attempt(order))
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(list(pool.map(lambda _: self.process(event), range(4))), ["applied"] * 4)
        self.assertEqual(self.process({**event, "event_id": "evt_replay"}), "duplicate")
        state = self.financial(order)
        self.assertEqual((state["booking"], state["payment"], state["deposits"], len(state["entries"])),
                         ("reserved", "deposit_paid", order["deposit"], 1))
        with database.transaction() as db:
            kinds = [row["kind"] for row in db.execute("SELECT kind FROM business_events")]
        self.assertCountEqual(kinds, ["order_created", "deposit_verified", "reservation_confirmed", "order_status_changed"])

    def test_concurrent_admin_refunds_cannot_exceed_deposit(self):
        order = self.confirmed()
        payment = self.financial(order)["entries"][0]
        amount = payment["amount"]

        def refund(index):
            try:
                self.action(finance.refund, order, payment["id"], f"refund-{index}", amount, "admin", "fixture")
                return "applied"
            except Rejected as error:
                return str(error)

        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertCountEqual(pool.map(refund, range(4)), ["applied", "payment_state", "payment_state", "payment_state"])
        state = self.financial(order)
        self.assertEqual(state["refunds"], amount)
        self.assertEqual(len(state["entries"]), 2)

    def test_amount_currency_and_unknown_verified_events_are_retained(self):
        order = self.order()
        row = self.open_attempt(order)
        cases = [
            ("underpayment", self.event(row, "evt_under", "pi_under", amount=1)),
            ("currency_mismatch", self.event(row, "evt_currency", "pi_currency", currency="eur")),
            ("unmatched", self.event(row, "evt_unknown", "pi_unknown", attempt_id="unrecognized")),
        ]
        for expected, event in cases:
            self.assertEqual(self.process(event), expected)
        self.assertEqual(self.financial(order)["booking"], "released")
        self.assertEqual(self.financial(order)["received"], 1)
        with database.transaction() as db:
            self.assertEqual(len(db.execute("SELECT * FROM verified_payment_events").fetchall()), 3)
            self.assertEqual(len(db.execute("SELECT * FROM payment_exceptions").fetchall()), 3)

    def test_delayed_success_after_recorded_failure_is_applied_once(self):
        order = self.order()
        row = self.open_attempt(order)
        self.assertEqual(self.process(self.event(row, "evt_failed", kind="failed")), "recorded")
        self.assertEqual(self.financial(order)["payment"], "payment_failed")
        self.assertEqual(self.process(self.event(row), order["expires"] + 1), "applied")
        self.assertEqual(self.process(self.event(row, "evt_old_failure", kind="expired")), "recorded")
        self.assertEqual(self.financial(order)["payment"], "deposit_paid")

    def test_expired_hold_cannot_oversell_reallocated_capacity(self):
        order = self.order()
        event = self.event(self.open_attempt(order))
        with database.transaction(write=True) as db:
            db.execute("UPDATE orders SET expires=? WHERE id=?", (now() - 1, order["id"]))
        for _ in range(3):
            create_booking(test_order(date=order["event_date"]))
        self.assertEqual(self.process(event), "reservation_conflict")
        self.assertEqual(self.financial(order)["booking"], "released")

    def test_closed_date_exception_can_be_resolved_after_reopening(self):
        order = self.order()
        row = self.open_attempt(order)
        with database.transaction(write=True) as db:
            db.execute("INSERT INTO date_overrides VALUES (?,0)", (order["event_date"],))
        self.assertEqual(self.process(self.event(row)), "reservation_conflict")
        problem = self.financial(order)["exceptions"][0]
        with database.transaction(write=True) as db, self.assertRaises(Rejected):
            finance.resolve(db, problem["id"], "retry", "admin", "Verified settlement", now())
        with database.transaction(write=True) as db:
            db.execute("DELETE FROM date_overrides WHERE event_date=?", (order["event_date"],))
            finance.resolve(db, problem["id"], "retry", "admin", "Date reopened", now())
        self.assertEqual(self.financial(order)["booking"], "reserved")
        with database.transaction() as db:
            audit = db.execute("SELECT * FROM financial_audit WHERE exception_id=?", (problem["id"],)).fetchone()
        self.assertEqual((audit["actor"], audit["previous"], audit["current"], audit["reason"]),
                         ("admin", "open", "resolved", "Date reopened"))

    def test_cancelled_and_outdated_payments_leave_financial_evidence(self):
        order = self.order()
        row = self.open_attempt(order)
        self.action(finance.revise, order, 14000, 1400, "admin", "Change quantities")
        self.assertEqual(self.process(self.event(row)), "outdated_price")
        self.assertEqual((self.financial(order)["total"], self.financial(order)["received"]), (14000, 1300))
        other = self.order()
        attempt = self.open_attempt(other)
        self.action(finance.transition, other, "cancelled")
        self.assertEqual(self.process(self.event(attempt, "evt_cancelled", "pi_cancelled")), "cancelled_order")
        self.assertEqual(self.financial(other)["booking"], "released")

    def test_additional_deposit_balance_and_duplicate_balance(self):
        order = self.confirmed()
        self.action(finance.revise, order, 16000, 1600, "admin", "Approved revision")
        extra = self.open_attempt(order, "additional_deposit")
        self.assertEqual(extra["amount"], 300)
        self.assertEqual(self.process(self.event(extra, "evt_extra", "pi_extra")), "applied")
        balance = self.open_attempt(order, "balance")
        self.assertEqual(balance["amount"], 14400)
        self.assertEqual(self.process(self.event(balance, "evt_balance", "pi_balance")), "applied")
        self.assertEqual(self.financial(order)["payment"], "paid_in_full")
        self.assertEqual(self.process(self.event(balance, "evt_duplicate", "pi_extra_balance")), "overpayment")
        self.assertEqual(self.financial(order)["outstanding"], -14400)

    def test_partial_and_full_refund_preserve_original_payment(self):
        order = self.confirmed()
        original = self.financial(order)["entries"][0]
        self.action(finance.refund, order, original["id"], "refund-one", 500, "admin", "Verified refund")
        first = self.financial(order)
        self.assertEqual((first["outstanding"], first["payment"]), (12200, "partially_refunded"))
        self.action(finance.refund, order, original["id"], "refund-two", 800, "admin", "Verified refund")
        state = self.financial(order)
        self.assertEqual((state["outstanding"], state["payment"]), (13000, "refunded"))
        self.assertEqual(next(row["amount"] for row in state["entries"] if row["id"] == original["id"]), 1300)
        with self.assertRaises(Rejected):
            self.action(finance.refund, order, original["id"], "refund-three", 1, "admin", "Duplicate allocation")

    def test_cash_balance_is_recorded_by_admin_after_fulfillment_starts(self):
        order = self.confirmed(payment="cash")
        outstanding = self.financial(order)["outstanding"]
        with self.assertRaises(Rejected):
            self.action(finance.manual_cash, order, "balance", outstanding, "cash-1", "admin", "Cash received")
        for status in ("preparing", "ready", "delivered"):
            self.action(finance.transition, order, status)
        self.action(finance.manual_cash, order, "balance", outstanding, "cash-1", "admin", "Cash received")
        self.assertEqual((self.financial(order)["payment"], self.financial(order)["booking"]), ("paid_in_full", "fulfilled"))

    def test_financial_roles(self):
        for method in ("GET", "POST"):
            self.assertFalse(admin_allowed("staff", method, "/admin/payments/reconciliation"))
            self.assertTrue(admin_allowed("admin", method, "/admin/payments/reconciliation"))
            self.assertTrue(admin_allowed("super_admin", method, "/admin/payments/reconciliation"))

    def test_link_requires_matching_persisted_provider_session(self):
        order = self.order()
        row = self.open_attempt(order)
        event = self.event(row, attempt_id=None, purpose=None, revision=None)
        self.assertEqual(self.process(event), "unmatched")
        with database.transaction(write=True) as db:
            issue = db.execute("SELECT id FROM payment_exceptions").fetchone()["id"]
        with database.transaction(write=True) as db, self.assertRaises(Rejected):
            finance.resolve(db, issue, "link", "admin", "Verified session", now(), row["id"])
        with database.transaction(write=True) as db:
            db.execute("UPDATE payment_attempts SET session_id=? WHERE id=?", (event["session_id"], row["id"]))
            finance.resolve(db, issue, "link", "admin", "Verified session", now(), row["id"])
        self.assertEqual(self.financial(order)["booking"], "reserved")
        self.assertEqual(len(self.financial(order)["entries"]), 1)

    def test_configured_deposit_is_frozen_per_order(self):
        order = self.order()
        with database.transaction(write=True) as db:
            db.execute("UPDATE deposit_settings SET basis_points=1250 WHERE method='online'")
        self.assertEqual(self.open_attempt(order)["amount"], 1300)
        with self.assertRaisesRegex(Rejected, "price_changed"):
            self.order(expected_deposit=1300)
        self.assertEqual(self.order(expected_deposit=1625)["deposit"], 1625)

    def test_remote_checkout_allows_concurrent_write_and_rechecks_cancelled_state(self):
        from unittest.mock import patch
        import server

        order = self.order()

        def checkout(order, token, row):
            self.action(finance.transition, order, "cancelled")
            return "cs_test_123", "https://checkout.stripe.com/test"

        with patch.object(server.stripe_test, "enabled", return_value=True), patch.object(server.stripe_test, "checkout", side_effect=checkout):
            result = server.Handler.start_payment(None, "en", self.token, "deposit", "1")
        self.assertEqual(result, "/en/order/" + self.token)
        attempt = self.financial(order)["attempts"][0]
        self.assertEqual((attempt["status"], attempt["session_id"]), ("invalidated", "cs_test_123"))

    def test_private_receipt_uses_current_verified_amounts_and_revision(self):
        from unittest.mock import Mock
        from server import Handler

        order = self.confirmed()
        self.action(finance.revise, order, 16000, 1300, "admin", "Private revision note")
        handler = Mock()
        handler.order_status.side_effect = Handler.order_status
        Handler.receipt(handler, "en", self.token)
        status, page = handler.respond.call_args.args
        self.assertEqual(status, 200)
        for value in ("USD 160.00", "USD 13.00", "USD 147.00", "Online balance due", "Reserved"):
            self.assertIn(value, page)
        for private_value in ("Private revision note", "pi_one", "test@example.test"):
            self.assertNotIn(private_value, page)

    def test_lower_revised_price_routes_overpayment_to_admin(self):
        order = self.confirmed()
        self.action(finance.revise, order, 1000, 100, "admin", "Reduced services")
        state = self.financial(order)
        self.assertEqual((state["outstanding"], state["received"]), (-300, 1300))
        self.assertEqual(state["exceptions"][0]["code"], "overpayment")

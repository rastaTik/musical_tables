import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest.mock import Mock

import database
from booking_calendar import Availability, change
from business import CATALOG, Rejected
from operations import create_booking, lookup, now, settle, verify_payment_date
from server import Handler, admin_allowed
from test_core import DatabaseCase, test_order
from test_seasonal import SeasonalFixture


class BookingCalendarTests(SeasonalFixture, DatabaseCase):
    def change(self, operation, service="all", **data):
        with database.transaction(write=True) as db:
            change(db, {"operation": operation, "service": service, "date": self.day.isoformat(), **data}, "test-admin", now())

    def available(self, flow, suffix=""):
        handler = Mock()
        handler.path = f"/api/availability?flow={flow}&month={self.day:%Y-%m}{suffix}"
        Handler.availability(handler)
        status, data = handler.json.call_args.args
        self.assertEqual(status, 200)
        return data

    def request_for(self, service):
        body = test_order(key=service, date=self.day.isoformat(), guests=8)
        if service == "custom":
            body["order"] = {next(iter(CATALOG["custom"])): {"size": 0, "qty": 1}}
        elif service == "weddings":
            body["package"] = "basic"
        elif service == "seasonal":
            body.update(key="boards", items=[{"sku": "new-year~kufta", "variant": "small", "quantity": 1}])
        return body

    def public_by_service(self):
        day = self.day.isoformat()
        return {**{flow: self.available(flow)[day] for flow in ("custom", "boards", "weddings")},
                "seasonal": self.available("boards", "&campaign=new-year&with_boards=0")[day]}

    def test_global_closure_reopen_and_private_reason(self):
        self.assertTrue(all(self.public_by_service().values()))
        self.change("block", reason="private", message_ru="Закрыто на праздник")
        self.assertFalse(any(self.public_by_service().values()))
        for flow in ("custom", "boards", "seasonal", "weddings"):
            with self.subTest(flow=flow), self.assertRaisesRegex(Rejected, "capacity"):
                create_booking(self.request_for(flow))
        data = self.available("custom", "&details=1&locale=ru")
        self.assertEqual(data["messages"], {self.day.isoformat(): "Закрыто на праздник"})
        self.assertNotIn("private", json.dumps(data))
        database.migrate()
        self.assertFalse(any(self.public_by_service().values()))
        self.change("reopen")
        self.assertTrue(all(self.public_by_service().values()))

    def test_range_and_nonconsecutive_dates_change_only_intended_days(self):
        end = self.day + timedelta(days=2)
        self.change("block", end=end.isoformat())
        with database.transaction() as db:
            rules = db.execute("SELECT event_date FROM calendar_rules WHERE closed=1 ORDER BY event_date").fetchall()
            self.assertEqual([row["event_date"] for row in rules],
                             [(self.day + timedelta(days=i)).isoformat() for i in range(3)])
        self.change("reopen", end=end.isoformat())
        self.change("block", selected=f"{self.day.isoformat()},{end.isoformat()}")
        with database.transaction() as db:
            rules = db.execute("SELECT event_date FROM calendar_rules WHERE closed=1 ORDER BY event_date").fetchall()
            self.assertEqual([row["event_date"] for row in rules], [self.day.isoformat(), end.isoformat()])

    def test_service_closure_and_mixed_cart(self):
        self.change("block", "weddings")
        self.assertEqual(self.public_by_service(), {"custom": True, "boards": True, "seasonal": True, "weddings": False})
        self.change("block", "seasonal")
        self.assertTrue(self.available("boards")[self.day.isoformat()])
        self.assertFalse(self.available("boards", "&campaign=new-year&with_boards=1")[self.day.isoformat()])
        with self.assertRaisesRegex(Rejected, "capacity"):
            create_booking(self.request({"sku": "new-year~kufta", "variant": "small", "quantity": 1},
                                        {"sku": "fruit", "variant": "small", "quantity": 1}))

    def test_global_and_service_capacity_concurrent_last_slot(self):
        self.change("defaults", limit="2")
        self.change("defaults", "weddings", limit="1")
        request = self.request_for("weddings")

        def attempt(_):
            try:
                return create_booking(request)["status"]
            except Rejected as exc:
                return str(exc)

        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(attempt, range(6)))
        self.assertEqual(results.count("held"), 1)
        self.assertEqual(results.count("capacity"), 5)
        self.assertTrue(self.public_by_service()["boards"])
        create_booking(self.request_for("boards"))
        self.assertFalse(any(self.public_by_service().values()))

    def test_closure_preserves_existing_orders_and_late_payment(self):
        bookings = [lookup(create_booking(self.request_for("boards"))["token"]) for _ in range(2)]
        paid, hold = bookings
        self.assertTrue(settle(paid["id"], "mock-paid", paid["deposit"], "usd", now()))
        with self.assertRaisesRegex(Rejected, "calendar_review"):
            self.change("block")
        self.change("block", acknowledged="1")
        with database.transaction() as db:
            with self.assertRaisesRegex(Rejected, "capacity"):
                verify_payment_date(db, hold)
            statuses = {row["id"]: row["status"] for row in db.execute("SELECT id,status FROM orders")}
            self.assertEqual(statuses, {paid["id"]: "awaiting_confirmation", hold["id"]: "held"})
        self.assertTrue(settle(hold["id"], "mock-in-flight", hold["deposit"], "usd", now()))
        with database.transaction() as db:
            self.assertEqual(db.execute("SELECT status FROM orders WHERE id=?", (hold["id"],)).fetchone()["status"],
                             "payment_review")
            self.assertEqual(db.execute("SELECT COUNT(*) AS count FROM payments").fetchone()["count"], 2)

    def test_cancellation_releases_capacity_only_when_open(self):
        day = self.day.isoformat()
        self.change("capacity", limit="1")
        order = lookup(create_booking(self.request_for("boards"))["token"])
        self.assertFalse(self.public_by_service()["boards"])
        handler = Mock(admin_user={"id": "test-admin"})
        Handler.admin_post(handler, "/admin/cancel", {"id": order["id"], "acknowledged": "1"})
        handler.redirect.assert_called_once()
        self.assertTrue(self.public_by_service()["boards"])
        self.change("block")
        with database.transaction() as db:
            snapshot = Availability(db, day, day, now())
            self.assertEqual(snapshot.remaining(day, ("boards",)), 0)
        self.assertTrue(admin_allowed("staff", "GET", "/admin/calendar"))
        self.assertFalse(admin_allowed("staff", "POST", "/admin/calendar"))

    def test_legacy_closure_and_capacity_survive_migration(self):
        day = self.day.isoformat()
        with database.transaction(write=True) as db:
            db.execute("INSERT INTO date_overrides VALUES (?,?)", (day, 0))
        database.migrate()
        self.assertFalse(any(self.public_by_service().values()))
        self.change("reopen")
        self.assertTrue(all(self.public_by_service().values()))

import csv
import json
from datetime import date
from io import StringIO
from unittest.mock import Mock

import admin_auth
import business_admin
import business_reports as reports
import database
import reconciliation as finance
from business import Rejected, la_today
from operations import create_booking, lookup, now, settle
from server import Handler, admin_allowed
from test_core import DatabaseCase, test_order


class BusinessManagementTests(DatabaseCase):
    def data(self, query=None):
        today = la_today()
        period = reports.window(query or {"period":"year"}, today)
        with database.transaction() as db:
            return reports.report(reports.orders(db), reports.ledger(db), period, now())

    def booking(self, **values):
        token = create_booking(test_order(**values))["token"]
        return lookup(token)

    def pay(self, order):
        with database.transaction(write=True) as db:
            attempt = finance.attempt(db, order, "mock", "deposit", now())
            ref = "mock-fixture-" + attempt["id"]
            result = finance.process(db, finance.attempt_event(attempt, ref, ref, now()), now())
            self.assertEqual(result, "applied")
            finance.transition(db, finance.get_order(db, order["id"]), "confirmed", now())

    def test_metrics_separate_confirmed_value_payments_cancelled_and_unpaid(self):
        held, paid, cancelled = (self.booking() for _ in range(3))
        self.pay(paid)
        with database.transaction(write=True) as db:
            finance.transition(db, cancelled, "cancelled", now())
            finance.revise(db, finance.get_order(db, paid["id"]), 14500, 1300, "qa", "Test revision", now())
        data = self.data({"period":"custom","start":la_today().isoformat(),"end":paid["event_date"]})
        self.assertEqual(data["metrics"], {
            "orders":3,"confirmed":1,"upcoming":1,"completed":0,"cancelled":1,
            "customers":3,"returning":0,"order_value":40500,"confirmed_value":14500,"cancelled_value":13000,
            "gross":1300,"refunds":0,"net":1300,"recorded_cash":0,"recorded_test":1300,
            "outstanding":13200,"average":13500,
        })
        self.assertNotIn(held["id"], data["balances"])
        self.assertNotIn(cancelled["id"], data["balances"])

    def test_legacy_payment_refund_is_counted_once_and_reopens_current_balance(self):
        order = self.booking()
        self.assertTrue(settle(order["id"], "mock-legacy-fixture", 1300, "usd", now()))
        with database.transaction(write=True) as db:
            finance.transition(db, finance.get_order(db, order["id"]), "confirmed", now())
            finance.refund(db, finance.get_order(db, order["id"]), "mock-legacy-fixture", "fixture-refund", 200,
                           "qa", "Externally confirmed fixture refund", now())
            reconciliation = finance.finances(db, finance.get_order(db, order["id"]), now())
        data = self.data()
        self.assertEqual(len(data["entries"]), 2)
        self.assertEqual(data["metrics"]["gross"], reconciliation["received"])
        self.assertEqual(data["metrics"]["refunds"], reconciliation["refunds"])
        self.assertEqual(data["metrics"]["net"], 1100)
        self.assertEqual(data["metrics"]["outstanding"], reconciliation["outstanding"])

    def test_window_uses_inclusive_la_dates_and_dst(self):
        spring = reports.window({"period": "day", "on": "2026-03-08"}, la_today())
        fall = reports.window({"period": "day", "on": "2026-11-01"}, la_today())
        self.assertEqual(spring.upper - spring.lower, 23 * 3600)
        self.assertEqual(fall.upper - fall.lower, 25 * 3600)
        week = reports.window({"period":"week","on":"2026-01-01"}, la_today())
        self.assertEqual((week.start.isoformat(),week.end.isoformat()), ("2025-12-29","2026-01-04"))
        month = reports.window({"period":"month","on":"2028-02-20"}, la_today())
        self.assertEqual(month.end, date(2028,2,29))
        custom = reports.window({"period":"custom","start":"2026-03-07","end":"2026-03-08"},la_today())
        self.assertTrue(custom.contains(spring.upper - 1))
        self.assertFalse(custom.contains(spring.upper))
        with self.assertRaises(ValueError):
            reports.window({"period":"custom","start":"2026-03-08","end":"2026-03-07"},la_today())
        old = self.booking()
        with database.transaction(write=True) as db:
            db.execute("UPDATE orders SET created=? WHERE id=?", (spring.lower - 1,old["id"]))
            db.execute("INSERT INTO payments VALUES (?,?,?,?,?)",("dated-fixture",old["id"],1300,"usd",spring.lower))
        data = self.data({"period":"day","on":"2026-03-08"})
        self.assertEqual(data["metrics"]["orders"],0)
        self.assertEqual(data["metrics"]["gross"],1300)

    def test_customer_history_requires_explicit_link_and_unlink(self):
        first, second, unrelated = (self.booking() for _ in range(3))
        admin_auth.bootstrap("admin@example.test","isolated management password")
        before = self.data()
        self.assertEqual(before["metrics"]["customers"],3)
        self.assertEqual(before["metrics"]["returning"],0)
        with database.transaction(write=True) as db:
            actor = db.execute("SELECT id FROM administrator_accounts").fetchone()["id"]
            reports.link_order(db, first["id"], second["id"], actor, "Confirmed customer identity", now())
            reports.add_note(db, first["id"], actor, "Internal fixture note", now())
        with database.transaction() as db:
            groups = reports.profiles(reports.orders(db))
            self.assertEqual({row["id"] for row in groups[first["id"]]}, {first["id"],second["id"]})
            self.assertEqual(len(groups[unrelated["id"]]),1)
            self.assertIn("Internal fixture note", business_admin.profile(db,"en",first["id"],groups[first["id"]],reports.ledger(db),now()))
            self.assertEqual(len(list(business_admin.matching_profiles(reports.orders(db), {"q":"test@example.test","repeat":"returning"}))),1)
        after = self.data()
        self.assertEqual((after["metrics"]["customers"],after["metrics"]["returning"]),(2,1))
        with database.transaction(write=True) as db:
            with self.assertRaises(Rejected):
                reports.link_order(db, unrelated["id"], first["id"], actor, "Prevent nested link", now())
            reports.unlink_order(db, first["id"], second["id"], actor, "Restore independent order", now())
        self.assertEqual(self.data()["metrics"]["customers"],3)
        with database.transaction() as db:
            self.assertEqual([row["operation"] for row in db.execute("SELECT operation FROM audits ORDER BY created,operation")],
                             ["customer_link","customer_unlink"])
            self.assert_database_integrity(db)

    def test_mixed_order_allocates_value_once_and_counts_services(self):
        order = {"flow":"boards","services":("boards","seasonal"),"value":10501,
                 "snapshot":{"items":[{"sku":"cheese","unit":6500,"quantity":1},
                                      {"sku":"holiday~fruit","unit":3500,"quantity":1,"campaign":"holiday"}]}}
        allocation = reports.service_values(order)
        self.assertEqual(allocation, {"boards":6825,"seasonal":3676})
        self.assertEqual(sum(allocation.values()), order["value"])

    def test_empty_view_and_authorized_formula_safe_exports(self):
        data = self.data()
        self.assertTrue(all(value == 0 for value in data["metrics"].values()))
        self.assertIn("Business dashboard", business_admin.label("en","business"))
        for route in ("/admin/business","/admin/analytics","/admin/customers","/admin/payments/overview",
                      "/admin/customers/"+"a"*24,"/admin/business/export/customers.csv"):
            self.assertFalse(admin_allowed("staff","GET",route))
            self.assertFalse(admin_allowed("staff","POST",route))
            self.assertTrue(admin_allowed("admin","GET",route))
            self.assertTrue(admin_allowed("super_admin","GET",route))
        candidates = ("=sample"," +sample","\tplain","\ufeff@sample","＝sample","Comma, text",-10)
        text = reports.csv_text(("column",), ((value,) for value in candidates))
        rows = list(csv.reader(StringIO(text.lstrip("\ufeff"))))
        self.assertEqual([row[0] for row in rows[1:]], ["'"+value for value in candidates[:5]]+["Comma, text","-10"])

    def test_export_handler_uses_persisted_contact_and_numeric_minor_units(self):
        order = self.booking(contacts={"name":"=Sample","email":"fixture@example.test","phone":"+15550100","address":"90012"})
        handler = Mock(admin_locale="en")
        Handler.business_get(handler,"/admin/business/export/customers.csv",{"scope":["all"]})
        code, body, media = handler.respond.call_args.args
        self.assertEqual((code,media),(200,"text/csv; charset=utf-8"))
        self.assertIn("'=Sample",body)
        self.assertIn("'+15550100",body)
        Handler.business_get(handler,"/admin/business/export/orders.csv",{})
        body = handler.respond.call_args.args[1]
        self.assertIn("minor units",body)
        self.assertIn(order["id"],body)
        self.assertIn(",USD,13000",body)

from hashlib import sha256
from unittest.mock import Mock, patch

import customer_portal as portal
import database
import portal_access
import reconciliation as finance
from notifications import order_url
from operations import create_booking, lookup, now
from server import Handler, admin_allowed
from test_core import DatabaseCase, test_order
from test_invoices import drain as invoices_drain


class PortalTests(DatabaseCase):
    def book(self, **options):
        token = create_booking(test_order(**options))["token"]
        return token, lookup(token)["id"]

    def model(self, token, locale="en", timestamp=None):
        with database.transaction() as db:
            return portal.render(db, lookup(token, db), locale, token, timestamp or now())

    def pay(self, order_id, purpose="deposit"):
        with database.transaction(write=True) as db:
            row = finance.attempt(db, finance.get_order(db, order_id), "mock", purpose, now())
            key = "portal-fixture-" + row["id"]
            return finance.process(db, finance.attempt_event(row, key, key, now()), now())

    def transition(self, identifier, status):
        with database.transaction(write=True) as db:
            finance.transition(db, finance.get_order(db, identifier), status, now(), "fixture-admin", "Private transition reason")

    def sync(self, token, revision=""):
        handler = Mock(path="/en/order/" + token + "/sync?revision=" + revision)
        Handler.portal_sync(handler, "en", token)
        return handler.json.call_args.args

    def test_receipt_and_sync_validate_and_update_from_persisted_financial_data(self):
        token, order = self.book()
        status, initial = self.sync(token)
        self.assertEqual(status, 200)
        self.assertIn("USD 130.00", initial["html"])
        self.assertIn("90012", initial["html"])
        self.assertIn("Cheese Board", initial["html"])
        self.assertIn("Պանրի տախտակ", self.model(token, "hy")[0])
        self.assertEqual(initial["status"], "held")
        self.assertNotIn("html", self.sync(token, initial["revision"])[1])
        self.assertEqual(self.sync("x" * 43)[0], 404)
        self.pay(order)
        newer = self.sync(token, initial["revision"])[1]
        self.assertNotEqual(initial["revision"], newer["revision"])
        self.assertIn("Awaiting phone confirmation", newer["html"])
        self.assertIn("USD 117.00", newer["html"])
        self.assertNotIn("Download latest invoice", newer["html"])
        invoices_drain()
        final = self.sync(token, newer["revision"])[1]
        self.assertIn("Download latest invoice", final["html"])
        self.assertIn("Version 1", final["html"])
        self.assertNotIn("portal-fixture-", final["html"])

    def test_revoke_legacy_email_and_invoice_links_and_rotate_order_only(self):
        token, order = self.book()
        other_token, other = self.book()
        invoice_token = "e" * 43
        with patch.dict("os.environ", {"CUSTOMER_PUBLIC_URL":"http://127.0.0.1:8000"}):
            self.pay(order)
            invoices_drain()
            with database.transaction(write=True) as db:
                uid = db.execute("SELECT id FROM invoices WHERE order_id=?", (order,)).fetchone()["id"]
                db.execute("INSERT INTO invoice_receipt_grants VALUES (?,?,0)", (uid, sha256(invoice_token.encode()).hexdigest()))
                email = order_url(db, order, "en").rsplit("/",1)[1]
            self.assertEqual(lookup(email)["id"], order)
            self.assertEqual(lookup(invoice_token)["id"], order)
            with database.transaction(write=True) as db:
                portal_access.change(db, order, "revoke", "fixture-admin", "Link disclosed", now())
            for value in (token, email, invoice_token):
                self.assertEqual(self.sync(value)[0],404)
            self.assertEqual(lookup(other_token)["id"], other)
            attempt = Mock()
            Handler.invoice_download(attempt,"en",uid,other_token)
            attempt.error_page.assert_called_once()
            with database.transaction(write=True) as db:
                replacement = portal_access.change(db, order, "rotate", "fixture-admin", "New private link", now())
                new_email = order_url(db, order, "en").rsplit("/",1)[1]
            self.assertEqual(lookup(replacement)["id"], order)
            self.assertEqual(lookup(new_email)["id"], order)
            self.assertIsNone(lookup(email))
            attempt = Mock()
            Handler.invoice_download(attempt,"en",uid,replacement)
            self.assertEqual(attempt.respond.call_args.args[2],"application/pdf")

    def test_timeline_skip_and_cancellation_are_never_fabricated(self):
        token, order = self.book()
        from business import Rejected
        with self.assertRaises(Rejected):
            self.transition(order,"preparing")
        self.pay(order)
        for stage in ("confirmed","preparing","ready","delivered","completed"):
            self.transition(order,stage)
        html, _ = self.model(token)
        self.assertIn('data-stage="out_for_delivery" data-stage-state="unrecorded"',html)
        self.assertIn('data-stage="delivered" data-stage-state="recorded"',html)
        self.assertNotIn("Private transition reason",html)
        self.assertIn("Online balance due",html)
        second, cancelled = self.book()
        self.transition(cancelled,"cancelled")
        html, _ = self.model(second)
        self.assertIn("Your order was cancelled",html)
        self.assertIn('data-stage="delivered" data-stage-state="unrecorded"',html)
        self.assertNotIn("balance-payment",html)

    def test_delivery_and_wedding_setup_are_service_specific_and_queue_once(self):
        from business import Rejected
        token, order = self.book(key="weddings",guests=12,package="basic",locale="hy")
        self.pay(order)
        for stage in ("confirmed","preparing","ready"):
            self.transition(order,stage)
        with self.assertRaises(Rejected):
            self.transition(order,"out_for_delivery")
        self.transition(order,"setting_up")
        html,_ = self.model(token,"hy")
        self.assertIn("Տեղում ձևավորվում է",html)
        self.assertNotIn('data-stage="out_for_delivery"',html)
        with self.assertRaises(Rejected):
            self.transition(order,"setting_up")
        with database.transaction() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) AS count FROM notification_jobs WHERE order_id=? AND kind='setting_up'",(order,)).fetchone()["count"],1)

    def test_only_public_updates_and_customer_action_are_shown(self):
        token, order = self.book()
        with database.transaction(write=True) as db:
            row = finance.get_order(db, order)
            portal.add_update(db,row,"internal","SECRET STAFF COMMENT","fixture-admin",now())
            portal.add_update(db,row,"action_required","<b>Confirm access</b>","fixture-admin",now())
        for language, heading in (("hy","Անհրաժեշտ է ձեր գործողությունը"),("en","Awaiting customer action"),("ru","Ожидается действие клиента")):
            html,_ = self.model(token,language)
            self.assertIn(heading,html)
            self.assertIn("&lt;b&gt;Confirm access&lt;/b&gt;",html)
            self.assertNotIn("SECRET STAFF COMMENT",html)
            self.assertNotIn("fixture-admin",html)
        with database.transaction(write=True) as db:
            portal.add_update(db,finance.get_order(db,order),"action_resolved","Confirmed","fixture-admin",now())
        self.assertNotIn('<aside class="portal-alert">',self.model(token)[0])
        self.assertFalse(admin_allowed("staff","POST","/admin/orders/"+order+"/portal"))

    def test_refund_sync_and_cash_balance(self):
        token, order = self.book(payment="cash")
        self.pay(order)
        self.transition(order,"confirmed")
        invoices_drain()
        html,_ = self.model(token)
        self.assertIn("Cash due on delivery · USD 91.00",html)
        self.assertNotIn('id="balance-payment"',html)
        with database.transaction(write=True) as db:
            entry = db.execute("SELECT id FROM financial_entries WHERE order_id=?", (order,)).fetchone()["id"]
            finance.refund(db,finance.get_order(db,order),entry,"fixture-refund",500,"fixture-admin","Private refund reason",now())
        invoices_drain()
        html,_ = self.model(token)
        self.assertIn("USD 96.00",html)
        self.assertIn("Refund processed",html)
        self.assertIn("Invoice correction",html)
        self.assertNotIn("fixture-refund",html)
        with database.transaction() as db:
            self.assert_database_integrity(db)

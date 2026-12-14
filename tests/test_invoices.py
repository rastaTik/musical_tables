from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from hashlib import sha256
import json
from unittest.mock import Mock, patch

from pypdf import PdfReader

import database
import invoices
import reconciliation as finance
from operations import create_booking, lookup, now
from server import Handler, admin_allowed
from test_core import DatabaseCase, test_order


def drain():
    while invoices.render_next():
        pass


def extract(pdf):
    reader = PdfReader(BytesIO(pdf))
    return reader, "\n".join(page.extract_text() for page in reader.pages)


class InvoiceTests(DatabaseCase):
    def book(self, **values):
        token = create_booking(test_order(**values))["token"]
        return token, lookup(token)["id"]

    def receive(self, order_id, purpose="deposit", failure=None, **facts):
        timestamp = now()
        with database.transaction(write=True) as db:
            row = finance.attempt(db, finance.get_order(db, order_id), "mock", purpose, timestamp)
            ref = "fixture-" + row["id"]
            event = finance.attempt_event(row, ref, ref, timestamp)
            event.update(facts)
            if failure:
                event["kind"] = failure
            return finance.process(db, event, timestamp)

    def confirm(self, order_id):
        with database.transaction(write=True) as db:
            finance.transition(db, finance.get_order(db, order_id), "confirmed", now(), "fixture-admin", "Phone confirmation")

    def revisions(self, order_id):
        with database.transaction() as db:
            return db.execute("SELECT invoices.*,pdf FROM invoices LEFT JOIN invoice_documents ON invoices.id=invoice_id "
                              "WHERE order_id=? ORDER BY version", (order_id,)).fetchall()

    def test_verified_deposit_generates_preliminary_with_a4_and_actual_amount(self):
        _, order = self.book(locale="en")
        self.assertEqual(self.receive(order), "applied")
        self.assertEqual(self.revisions(order)[0]["status"], "queued")
        drain()
        row = self.revisions(order)[0]
        reader, text = extract(row["pdf"])
        self.assertEqual(row["kind"], "preliminary")
        self.assertEqual(sha256(row["pdf"]).hexdigest(), row["checksum"])
        self.assertAlmostEqual(float(reader.pages[0].mediabox.width), 595.28, places=1)
        for value in ("Preliminary invoice", "DEVELOPMENT", "Awaiting phone confirmation", "USD 13.00", "USD 117.00"):
            self.assertIn(value, text)

    def test_attempt_failure_redirect_and_unresolved_exception_do_not_issue(self):
        token, order = self.book()
        handler = Mock()
        handler.order_status.side_effect = Handler.order_status
        Handler.receipt(handler, "en", token)
        self.receive(order, failure="failed")
        self.assertEqual(self.revisions(order), [])
        self.assertEqual(self.receive(order, amount=2), "underpayment")
        drain()
        self.assertEqual(self.revisions(order), [])

    def test_final_revised_paid_and_refund_preserve_history_and_actual_deposit(self):
        _, order = self.book(locale="en")
        self.receive(order)
        self.confirm(order)
        drain()
        previous = self.revisions(order)
        self.assertEqual([row["kind"] for row in previous], ["preliminary", "final"])
        with database.transaction(write=True) as db:
            finance.revise(db, finance.get_order(db, order), 14000, 1300, "fixture-admin", "Approved change", now())
        self.receive(order, "balance")
        with database.transaction(write=True) as db:
            original = db.execute("SELECT id FROM financial_entries WHERE order_id=? AND purpose='balance'", (order,)).fetchone()["id"]
            finance.refund(db, finance.get_order(db, order), original, "refund-fixture", 500, "fixture-admin", "Confirmed externally", now())
        drain()
        rows = self.revisions(order)
        self.assertEqual([row["kind"] for row in rows], ["preliminary", "final", "final", "paid", "correction"])
        self.assertEqual([row["pdf"] for row in rows[:2]], [row["pdf"] for row in previous])
        revised = json.loads(rows[2]["snapshot"])
        self.assertEqual((revised["deposits"], revised["outstanding"], revised["revision"]), (1300, 12700, 2))
        self.assertIn("Paid in full invoice", extract(rows[3]["pdf"])[1])
        corrected = json.loads(rows[4]["snapshot"])
        self.assertEqual((corrected["refunds"], corrected["outstanding"], corrected["reason"]), (500, 500, "Confirmed externally"))
        self.assertIn("USD 5.00", extract(rows[4]["pdf"])[1])

    def test_confirmed_cash_generates_paid_invoice(self):
        _, order = self.book(payment="cash", locale="ru")
        self.receive(order)
        self.confirm(order)
        with database.transaction(write=True) as db:
            for status in ("preparing", "ready"):
                finance.transition(db, finance.get_order(db, order), status, now())
            finance.manual_cash(db, finance.get_order(db, order), "balance", 9100, "cash-fixture", "fixture-admin", "Cash received", now())
        drain()
        row = self.revisions(order)[-1]
        text = extract(row["pdf"])[1]
        self.assertEqual(row["kind"], "paid")
        self.assertIn("Счёт полностью оплачен", text)
        self.assertIn("Наличными при доставке", text)
        self.assertIn("USD 0.00", text)

    def test_armenian_pdf_and_language_immutable_on_receipt_switch(self):
        token, order = self.book(locale="hy")
        self.receive(order)
        drain()
        row = self.revisions(order)[0]
        reader, text = extract(row["pdf"])
        self.assertIn("Նախնական հաշիվ", text)
        self.assertIn("Պանրի տախտակ", text)
        fonts = reader.pages[0]["/Resources"]["/Font"]
        self.assertTrue(any("/ToUnicode" in font.get_object() for font in fonts.values()))
        handler = Mock()
        handler.order_status.side_effect = Handler.order_status
        Handler.receipt(handler, "ru", token)
        self.assertIn("Скачать последний счёт", handler.respond.call_args.args[1])
        self.assertEqual(self.revisions(order)[0]["locale"], "hy")

    def test_deduplication_failure_retry_and_unique_number(self):
        _, first = self.book()
        _, second = self.book()
        self.receive(first)
        self.receive(second)
        initial = self.revisions(first)[0]
        event_id = initial["event_id"]
        with database.transaction(write=True) as db:
            event = db.execute("SELECT * FROM business_events WHERE id=?", (event_id,)).fetchone()
            finance.emit(db, first, event["kind"], event_id.split(":", 1)[1], now(), **json.loads(event["data"]))
        with patch("invoice_pdf.render", side_effect=ValueError("Synthetic rendering failure")):
            with self.assertLogs(level="WARNING"):
                drain()
        failed = self.revisions(first)[0]
        self.assertEqual((failed["status"], failed["failure"], failed["pdf"]), ("failed", "ValueError", None))
        with database.transaction() as db:
            self.assertEqual(db.execute("SELECT status FROM orders WHERE id=?", (first,)).fetchone()["status"], "awaiting_confirmation")
        handler = Mock(admin_user={"id": "fixture-admin"}, admin_locale="en")
        Handler.admin_post(handler, f'/admin/invoices/{failed["id"]}/retry', {"retry": "1"})
        drain()
        row = self.revisions(first)[0]
        self.assertEqual((row["id"], row["number"], row["status"]), (initial["id"], initial["number"], "ready"))
        self.assertNotEqual(row["number"], self.revisions(second)[0]["number"])
        self.assertFalse(invoices.render_next())
        with database.transaction() as db:
            events = db.execute("SELECT data FROM business_events WHERE kind='invoice_generated'").fetchall()
        self.assertEqual(len(events), 1)
        self.assertEqual(json.loads(events[0]["data"])["access_reference"], row["id"])

    def test_same_job_claimed_once_and_many_lines_repeat_headings(self):
        _, order = self.book(locale="en")
        # A synthetic long ordered menu preserves authoritative totals while exercising page breaks.
        with database.transaction(write=True) as db:
            row = finance.get_order(db, order)
            snapshot = json.loads(row["snapshot"])
            snapshot["items"] = [{**snapshot["items"][0], "quantity": 1, "unit": 130,
                                  "name": f"Chef selection {i:03} · Seasonal garnish"} for i in range(100)]
            db.execute("UPDATE orders SET snapshot=? WHERE id=?", (json.dumps(snapshot), order))
        self.receive(order)
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: invoices.render_next(), range(4)))
        self.assertEqual(results.count(True), 1)
        reader, text = extract(self.revisions(order)[0]["pdf"])
        self.assertGreater(len(reader.pages), 2)
        self.assertGreater(text.count("Item or package"), 2)
        self.assertIn("Chef selection 099", text)

    def test_download_scope_and_admin_history(self):
        token, order = self.book(locale="en")
        other_token, _ = self.book()
        self.receive(order)
        drain()
        row = self.revisions(order)[0]
        handler = Mock()
        Handler.invoice_download(handler, "en", row["id"], other_token)
        handler.error_page.assert_called_once()
        handler.respond.assert_not_called()
        Handler.invoice_download(handler, "en", row["id"], token)
        self.assertEqual(handler.respond.call_args.args[1], row["pdf"])
        self.assertEqual(handler.respond.call_args.args[2], "application/pdf")
        self.assertFalse(admin_allowed("staff", "GET", "/admin/invoices"))
        self.assertFalse(admin_allowed("staff", "POST", "/admin/invoices/" + row["id"] + "/retry"))
        self.assertTrue(admin_allowed("admin", "GET", "/admin/invoices"))
        with database.transaction() as db:
            from invoice_admin import details, listing

            self.assertIn(row["number"], details(db, "en", row))
            self.assertIn(row["number"], listing(db, "en", {"q": [order], "status": ["ready"], "kind": ["preliminary"]}))
            self.assertNotIn(row["number"], listing(db, "en", {"payment_status": ["paid_in_full"]}))
            self.assert_database_integrity(db)

    def test_https_grant_embedded_and_scoped_to_correct_order(self):
        with patch.dict("os.environ", {"INVOICE_PUBLIC_URL": "https://orders.example.test", "INVOICE_LINK_SECRET": "x" * 40}):
            _, order = self.book(locale="en")
            self.receive(order)
            drain()
            row = self.revisions(order)[0]
            reader, _ = extract(row["pdf"])
            links = [annot.get_object()["/A"]["/URI"] for page in reader.pages for annot in page.get("/Annots", [])]
            self.assertEqual(len(links), 1)
            self.assertTrue(links[0].startswith("https://orders.example.test/en/order/"))
            token = links[0].rsplit("/", 1)[1]
            self.assertEqual(lookup(token)["id"], order)
        with patch.dict("os.environ", {"INVOICE_PUBLIC_URL": "http://127.0.0.1:8000", "INVOICE_LINK_SECRET": "x" * 40}):
            self.assertEqual(invoices.origin(), "")

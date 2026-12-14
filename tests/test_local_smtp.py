"""Regression checks for the one-shot SMTP relay and its receipt verification."""
from contextlib import contextmanager
from datetime import timedelta
from hashlib import sha256
import json
from pathlib import Path
import tempfile
from unittest.mock import Mock, patch

import database
import invoices
import local_smtp_test as mail
import notifications
from business import eligible_date, la_today
from operations import create_booking
from server import Handler
from test_core import DatabaseCase, test_order

APPROVED = "approved@example.test"


class LocalSmtpTests(DatabaseCase):
    def invoice(self, locale):
        today = la_today()
        day = next(today + timedelta(days=i) for i in range(1, 8)
                   if eligible_date("boards", (today + timedelta(days=i)).isoformat(), today))
        config = test_order(date=day.isoformat(), locale=locale)
        config["contacts"]["email"] = f"fixture-{locale}@example.test"
        token = create_booking(config)["token"]
        with patch.multiple("stripe_test", SECRET="", SIGNING_SECRET=""):
            Handler.start_payment(Mock(), locale, token, "deposit", "1")
        while invoices.render_next():
            pass
        while notifications.process_next():
            pass
        return mail.wait_for_invoice(config["contacts"]["email"], locale, timeout=1)

    def test_three_locales_use_worker_pdf_and_send_to_exact_envelope(self):
        for locale in ("hy", "en", "ru"):
            with self.subTest(locale=locale):
                message, row, state = self.invoice(locale)
                original_pdf = mail.extracted_pdf(message)
                self.assertEqual(state["payment"], "deposit_paid")
                self.assertEqual(sha256(original_pdf).hexdigest(), row["checksum"])
                message["Cc"] = "never@example.test"
                mail.envelope(message, APPROVED, locale + "-fixture")
                self.assertNotIn("Cc", message)
                self.assertEqual(str(message["To"]), APPROVED)
                self.assertEqual(mail.extracted_pdf(message), original_pdf)
                smtp = Mock()
                smtp.sock.version.return_value = "TLSv1.2"
                smtp.send_message.return_value = {}

                @contextmanager
                def mock_connect(*args):
                    self.assertEqual(args[:5], (mail.HOST, "tls", 465, 15, mail.MAILBOX))
                    yield smtp

                with patch.object(mail, "connect", mock_connect):
                    self.assertEqual(mail.relay(message, APPROVED, "fake-password"), "TLSv1.2")
                smtp.send_message.assert_called_once_with(message, from_addr=mail.MAILBOX, to_addrs=[APPROVED])

    def test_received_source_requires_exact_test_pdf_and_an_accepted_send(self):
        message, row, _ = self.invoice("en")
        mail.envelope(message, APPROVED, "fixture")
        facts = {"smtp_status": "submission_started", "message_id": str(message["Message-ID"]),
                 "recipient": APPROVED, "invoice": row["number"], "pdf_sha256": row["checksum"]}
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        report, received = directory / "report.json", directory / "received.eml"
        report.write_text(json.dumps(facts))
        received.write_bytes(message.as_bytes())
        with self.assertRaisesRegex(mail.Blocked, "accepted SMTP"):
            mail.verify(report, received)
        facts["smtp_status"] = "accepted"
        report.write_text(json.dumps(facts))
        with self.assertRaisesRegex(mail.Blocked, "recipient's inbox"):
            mail.verify(report, received)
        message["Received"] = "from sender.example.test by recipient.example.test; Wed, 25 Nov 2026 00:00:00 +0000"
        received.write_bytes(message.as_bytes())
        report.write_text(json.dumps({**facts, "pdf_sha256": "mismatch"}))
        with self.assertRaisesRegex(mail.Blocked, "does not match"):
            mail.verify(report, received)
        report.write_text(json.dumps(facts))
        with patch("builtins.print"):
            mail.verify(report, received)
        self.assertTrue(json.loads(report.read_text())["received_pdf_verified"])

    def test_order_received_job_is_not_eligible_even_for_expected_recipient(self):
        mail_address = "only-received@example.test"
        config = test_order(locale="en")
        config["contacts"]["email"] = mail_address
        create_booking(config)
        while notifications.process_next():
            pass
        with self.assertRaisesRegex(mail.Blocked, "No matching mock deposit"):
            mail.wait_for_invoice(mail_address, "en", timeout=.05)

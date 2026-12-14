import secrets
from unittest.mock import patch

import customer_smtp
import database
import notifications
from notification_admin import configuration_health
from operations import create_booking, now
from test_core import DatabaseCase, test_order


def approved_fixture():
    return {
        "CUSTOMER_SMTP_ENABLED": "1", "CUSTOMER_SMTP_APPROVED": "1",
        "CUSTOMER_SMTP_HOST": "smtp.example.com", "CUSTOMER_SMTP_FROM": "orders@example.com",
        "CUSTOMER_SMTP_USER": "fixture-user", "CUSTOMER_SMTP_PASSWORD": secrets.token_urlsafe(24),
        "CUSTOMER_PUBLIC_URL": "https://orders.example.com", "CUSTOMER_LINK_SECRET": secrets.token_urlsafe(48),
    }


class CustomerSmtpTests(DatabaseCase):
    def test_requires_approval_and_safe_configuration(self):
        config = approved_fixture()
        settings = customer_smtp.approved_settings(False, config)
        self.assertEqual((settings.port, settings.mode), (587, "starttls"))
        self.assertNotIn(config["CUSTOMER_SMTP_PASSWORD"], repr(settings))
        self.assertIsNone(customer_smtp.approved_settings(True, config))
        for overrides, issue in (
            ({"CUSTOMER_SMTP_APPROVED":"0"}, None),
            ({"CUSTOMER_SMTP_SECURITY":"plain"}, "smtp_tls"),
            ({"CUSTOMER_SMTP_PORT":"70000"}, "smtp_connection_settings"),
            ({"CUSTOMER_SMTP_USER":""}, "smtp_auth"),
            ({"CUSTOMER_SMTP_NAME":"Broken\r\nHeader"}, "smtp_sender"),
            ({"CUSTOMER_PUBLIC_URL":"https://localhost"}, "smtp_public_url"),
            ({"CUSTOMER_PUBLIC_URL":"https://orders.example.com:99999"}, "smtp_public_url"),
            ({"CUSTOMER_LINK_SECRET":"a"*64}, "smtp_signing"),
            ({"CUSTOMER_SMTP_MAX_ATTEMPTS":"11"}, "smtp_retry"),
        ):
            with self.subTest(fields=tuple(overrides)):
                updated = {**config, **overrides}
                self.assertIsNone(customer_smtp.approved_settings(False, updated))
                if issue:
                    self.assertIn(issue, customer_smtp.inspect(updated)[1])

    def test_health_view_never_includes_settings_values(self):
        config = approved_fixture()
        with patch.dict("os.environ", config, clear=True):
            body = configuration_health("en")
        for key in ("CUSTOMER_SMTP_HOST","CUSTOMER_SMTP_FROM","CUSTOMER_SMTP_USER",
                    "CUSTOMER_SMTP_PASSWORD","CUSTOMER_LINK_SECRET","CUSTOMER_PUBLIC_URL"):
            self.assertNotIn(config[key], body)
        self.assertIn("Local capture mode", body)
        self.assertIn("does not contact the SMTP server", body)

    def test_development_jobs_cannot_be_claimed_in_production(self):
        create_booking(test_order())
        config = approved_fixture()
        with patch.dict("os.environ", config, clear=True), patch.object(notifications,"DEVELOPMENT",False), patch.object(
                notifications,"connect") as connect:
            self.assertFalse(notifications.process_next())
            create_booking(test_order())
            with patch.dict("os.environ", {"CUSTOMER_SMTP_APPROVED":"0"}):
                self.assertFalse(notifications.process_next())
            connect.assert_not_called()
        with database.transaction() as db:
            self.assertCountEqual([(row["delivery_scope"],row["status"],row["attempts"]) for row in db.execute(
                "SELECT * FROM notification_jobs")], [("development","pending",0),("production","pending",0)])

    def test_retry_budget_and_backoff_are_configurable(self):
        with patch.dict("os.environ", {"CUSTOMER_SMTP_MAX_ATTEMPTS":"2","CUSTOMER_SMTP_RETRY_INITIAL_SECONDS":"3",
                                       "CUSTOMER_SMTP_RETRY_MAX_SECONDS":"5"}):
            create_booking(test_order())
            stamp = now()
            with patch.object(notifications, "prepare", side_effect=notifications.Retry("missing_pdf")):
                self.assertTrue(notifications.process_next(stamp))
                self.assertFalse(notifications.process_next(stamp+2))
                self.assertTrue(notifications.process_next(stamp+3))
            self.assertEqual(notifications.retry_policy().delay(3), 5)
        with database.transaction() as db:
            result = db.execute("SELECT attempts,max_attempts,status FROM notification_jobs").fetchone()
            self.assertEqual(tuple(dict(result).values()), (2, 2, "failed"))

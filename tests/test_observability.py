import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import time
from unittest.mock import Mock, patch

import admin_policy
import database
import invoices
import observability as obs
from operations import create_booking, now
from server import Handler
import system_admin
from test_core import DatabaseCase, test_order


class LogTests(DatabaseCase):
    def setUp(self):
        super().setUp()
        self.directory = Path(self.enterContext(TemporaryDirectory()))

    def test_structured_log_allowlist_correlation_and_date_filter(self):
        monitor = obs.Monitor(self.directory)
        reference = "cd" * 16
        sensitive = "synthetic private value"
        monitor.request("/en/order/" + sensitive + "?email=fixture@example.test", 403, 7.25, reference)
        monitor.event("invoice", "error", "job_failed", error=sensitive, exception=sensitive, job_id="ab"*16)
        raw = monitor.logs.path("web").read_text()
        self.assertNotIn(sensitive, raw)
        self.assertNotIn("example.test", raw)
        found, pages = monitor.logs.search(request_id=reference, severity="warning", component="web")
        self.assertEqual(pages, 1)
        row, = found
        self.assertEqual(row["route"], "/:locale/private/:token")
        self.assertEqual((row["status"], row["duration_ms"], row["error"]), (403, 7.25, "client"))
        self.assertEqual(monitor.logs.search(since=now()+10)[0], [])
        self.assertEqual(monitor.logs.search(before=now()-10)[0], [])
        self.assertEqual(monitor.logs.path("web").stat().st_mode & 0o777, 0o600)
        html, _ = system_admin.logs("en", monitor, {"request_id":[sensitive]})
        self.assertNotIn(sensitive, html)

    def test_size_rotation_date_retention_and_pagination(self):
        book = obs.LogBook(self.directory, "web", size=1024, copies=2, days=1)
        oldest = book.path("web", 2)
        oldest.write_text("discard")
        former = time.time() - 90000
        os.utime(oldest, (former, former))
        book.emit("web", "info", "request", route="/api/bookings", request_id="ab"*16)
        self.assertFalse(oldest.exists())
        for _ in range(30):
            book.emit("web", "warning", "request", route="/api/bookings", request_id="cd"*16)
        paths = list(self.directory.glob("web.jsonl*"))
        self.assertEqual(len(paths), 3)
        self.assertTrue(all(path.stat().st_size <= 1024 for path in paths))
        rows, pages = book.search(severity="warning", page=1, count=2)
        self.assertEqual(len(rows), 2)
        self.assertGreater(pages, 1)
        self.assertEqual(len(book.search(page=2, count=2)[0]), 2)

    def test_unknown_resources_and_database_failure_do_not_report_fake_values(self):
        monitor = obs.Monitor(self.directory)
        with patch("observability.os.getloadavg", side_effect=OSError), patch(
                "observability.shutil.disk_usage", side_effect=OSError), patch(
                "observability.database.transaction", side_effect=sqlite3.OperationalError("fixture")):
            state = monitor.snapshot(force=True)
        self.assertEqual(state["database"], "unavailable")
        self.assertIsNone(state["resources"]["disk"])
        self.assertIsNone(state["resources"]["load"])
        self.assertIn("database_unavailable", state["alerts"])
        self.assertEqual(state["workers"]["invoice"]["state"], "unknown")
        self.assertNotIn("pending", state["workers"]["invoice"])
        self.assertIn("Unknown", system_admin.health("en", state))

    def test_worker_stall_queue_aging_leases_failures_and_alert_dedup(self):
        monitor = obs.Monitor(self.directory)
        monitor.limits["invoice"] = 1
        monitor.limits["disk"] = 10**30
        monitor.limits["samples"] = 1
        monitor.request("/healthz", 500, 10, "ab"*16)
        stamp = now()
        obs.atomic_json(self.directory/"invoice.heartbeat.json",
                        {"timestamp":stamp-100, "running":True, "scope":obs.database_scope()})
        monitor.pulse("notification")
        token = create_booking(test_order(locale="en"))["token"]
        with patch.multiple("stripe_test", SECRET="", SIGNING_SECRET=""):
            Handler.start_payment(Mock(), "en", token, "deposit", "1")
        with patch("invoice_pdf.render", side_effect=RuntimeError("isolated renderer fixture")):
            with patch.object(obs, "ACTIVE", monitor):
                self.assertTrue(invoices.render_next())
        with database.transaction(write=True) as db:
            db.execute("UPDATE notification_jobs SET created=?,status='processing',lease_until=?", (stamp-600, stamp-1))
        first = monitor.snapshot(force=True)
        self.assertEqual(first["workers"]["invoice"]["state"], "failed")
        self.assertFalse(first["workers"]["invoice"]["running"])
        self.assertEqual(first["workers"]["invoice"]["failed"], 1)
        self.assertEqual(first["workers"]["notification"]["state"], "degraded")
        for expected in ("invoice_worker", "invoice_failure", "email_age", "expired_lease", "low_disk", "http_errors"):
            self.assertIn(expected, first["alerts"])
        monitor.snapshot(force=True)
        rows, _ = monitor.logs.search()
        opened = [row["alert"] for row in rows if row["event"] == "alert_open"]
        self.assertEqual(len(opened), len(set(opened)))
        restarted = obs.Monitor(self.directory)
        self.assertEqual(restarted.active_alerts, set(first["alerts"]))
        with database.transaction(write=True) as db:
            db.execute("UPDATE notification_jobs SET status='uncertain',lease_until=NULL")
        updated = monitor.snapshot(force=True)
        self.assertIn("email_uncertain", updated["alerts"])
        self.assertNotIn("expired_lease", updated["alerts"])
        self.assertTrue(any(row["event"] == "alert_clear" for row in monitor.logs.search()[0]))

    def test_worker_configuration_freshness_and_scope_determine_running_state(self):
        stamp = now()
        marker = self.directory / "backup.heartbeat.json"
        obs.atomic_json(marker, {"timestamp":stamp, "running":True, "scope":"other-database"})
        self.assertEqual(obs.worker_status(self.directory, "backup", True, stamp)["state"], "unknown")
        self.assertEqual(obs.worker_status(self.directory, "backup", True, stamp, grace=False)["state"], "failed")
        obs.atomic_json(marker, {"timestamp":stamp, "running":True, "scope":obs.database_scope()})
        for enabled, age, expected, running in ((False, 0, "disabled", None), (True, 0, "healthy", True),
                                                (True, 31, "failed", False)):
            status = obs.worker_status(self.directory, "backup", enabled, stamp+age)
            self.assertEqual((status["state"], status["running"]), (expected, running))
        monitor = obs.Monitor(self.directory, expected_workers=())
        for locale in ("hy", "en", "ru"):
            html = system_admin.health(locale, monitor.snapshot(force=True))
            self.assertEqual(html.count('system-status disabled'), 3)

    def test_staging_evidence_remains_separate_from_operational_evidence(self):
        stamp = now()
        with patch.object(obs, "root_directory", return_value=self.directory):
            obs.staging_recovery_verified("backup", stamp, "a"*64)
            obs.staging_recovery_verified("restore", stamp+1, "b"*64)
        obs.atomic_json(self.directory/"backup.json", {"timestamp":stamp+2})
        obs.atomic_json(self.directory/"recovery.json", {"scope":"another-source", "latest":stamp+3,
                                                       "evidence":{"backup":{"timestamp":stamp+3}}})
        monitor = obs.Monitor(self.directory, expected_workers=())
        state = monitor.snapshot(force=True)
        self.assertIsNone(state["backup"])
        self.assertIsNone(state["restore"])
        self.assertEqual(state["staging_evidence"]["backup"]["timestamp"], stamp)
        self.assertEqual(state["staging_evidence"]["restore"]["timestamp"], stamp+1)
        html = system_admin.health("en", state)
        self.assertIn("Staging export verification", html)
        self.assertIn("Staging restore verification", html)
        self.assertNotIn("Operational backup · current database", html)

    def test_technical_routes_are_read_only_for_super_admin(self):
        for path in admin_policy.SYSTEM:
            self.assertFalse(admin_policy.allows("admin", "GET", path))
            self.assertFalse(admin_policy.allows("staff", "GET", path))
            self.assertFalse(admin_policy.allows("super_admin", "POST", path))
            self.assertTrue(admin_policy.allows("super_admin", "GET", path))

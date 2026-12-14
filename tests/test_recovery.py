"""Backup and restore isolation tests using disposable SQLite and synthetic keys."""
from contextlib import closing
from datetime import datetime, UTC
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

import database
import observability
from operations import create_booking
import recovery
import recovery_archive as archive
from test_core import test_order
from tools.phase066_backup_frozen_launcher import validate_catalog


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.source = self.folder / "active.db"
        self.enterContext(patch.multiple(database, DATABASE_URL=None, DB_PATH=str(self.source)))
        key = self.folder / "key"
        key.touch(mode=0o600)
        key.write_bytes(bytes(range(32)))
        self.enterContext(patch.dict("os.environ", {"BACKUP_KEY_FILE": str(key), "BACKUP_MIN_FREE_MB":"1"}))
        self.runner = recovery.Recovery(self.folder / "backups", self.folder, version="fixture-version")
        database.migrate()
        timestamp = 1800000000
        self.timestamp = timestamp
        with database.transaction(write=True) as db:
            db.execute("INSERT INTO notification_local_settings VALUES(1,'fixture-plaintext-signing-key')")
            db.execute("UPDATE local_smtp_settings SET enabled=1,approval='fixture-approval' WHERE id=1")
        create_booking(test_order(locale="en"))

    def backup(self, now=None):
        stamp = self.timestamp if now is None else now
        identifier = self.runner.queue("backup", now=stamp)
        self.assertTrue(self.runner.tick(stamp))
        with self.runner.state() as state:
            row = state["history"][0]
        self.assertEqual(row.get("error"), None)
        self.assertEqual(row["outcome"], "success")
        return identifier

    def test_online_snapshot_restores_after_missing_or_corrupt_source(self):
        with closing(sqlite3.connect(self.source)) as writer:
            writer.execute("PRAGMA journal_mode=WAL")
            writer.execute("BEGIN IMMEDIATE")
            writer.execute("UPDATE deposit_settings SET basis_points=9999 WHERE method='online'")
            identifier = self.backup()
            writer.rollback()
        path = self.runner.bundle(identifier)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        source_before = archive.digest(self.source)
        self.assertTrue(self.runner.queue("restore", identifier, now=self.timestamp))
        self.assertTrue(self.runner.tick(self.timestamp))
        self.assertEqual(source_before, archive.digest(self.source))
        with self.runner.state() as state:
            self.assertEqual(state["history"][0]["outcome"], "success")
        ciphertext = path.read_bytes()
        self.assertNotIn(b"fixture-plaintext-signing-key", ciphertext)
        metadata, result = archive.verify(self.folder/"open", path, archive.key())
        self.assertEqual(set(metadata["files"]), {archive.PAYLOAD["sqlite"], *archive.assets(archive.ROOT)})
        self.assertNotIn(b"fixture-plaintext-signing-key", (result / archive.PAYLOAD["sqlite"]).read_bytes())
        self.assertEqual(metadata["facts"]["tables"]["orders"][0], 1)
        self.assertEqual(metadata["facts"]["financial"]["orders"][0]["records"], 1)
        with closing(sqlite3.connect(result / archive.PAYLOAD["sqlite"])) as snapshot:
            self.assertNotEqual(snapshot.execute("SELECT basis_points FROM deposit_settings WHERE method='online'").fetchone()[0], 9999)
        for damaged in ("missing", "corrupt"):
            self.source.unlink(missing_ok=True)
            if damaged == "corrupt":
                self.source.write_bytes(b"isolated corrupt database")
            export = self.folder/damaged
            export.mkdir(mode=0o700)
            archive.restore(self.folder/("verify-" + damaged), path, archive.key(), "a"*32, export=export)
            with closing(sqlite3.connect(export / archive.PAYLOAD["sqlite"])) as restored:
                self.assertEqual(restored.execute("SELECT enabled,approval FROM local_smtp_settings").fetchone(), (0, ""))
                self.assertEqual(restored.execute("SELECT COUNT(*) FROM orders").fetchone(), (1,))
                self.assertIsNone(restored.execute("PRAGMA foreign_key_check").fetchone())
            self.assertTrue((export / "public/hero.jpg").is_file())
        self.assertEqual(self.source.read_bytes(), b"isolated corrupt database")

    def test_ciphertext_schema_media_and_storage_failures(self):
        identifier = self.backup()
        bundle = self.runner.bundle(identifier)
        value = bundle.read_bytes()
        with self.assertRaisesRegex(archive.RecoveryError, "^integrity$"):
            archive.verify(self.folder/"wrong-key", bundle, b"0"*32)
        bundle.write_bytes(value[:99] + bytes([value[99]^1]) + value[100:])
        with self.assertRaisesRegex(archive.RecoveryError, "^integrity$"):
            archive.verify(self.folder/"corrupt", bundle, archive.key())
        bundle.write_bytes(value)
        with patch("recovery_archive.migrations", return_value={"999_never_applied.sql":"0"*64}):
            with self.assertRaisesRegex(archive.RecoveryError, "^schema$"):
                archive.verify(self.folder/"incompatible", bundle, archive.key())
        media_source = self.folder / "missing-media"
        media_source.mkdir()
        shutil.copyfile(archive.ROOT/"IMAGE_MANIFEST.json", media_source/"IMAGE_MANIFEST.json")
        with self.assertRaisesRegex(archive.RecoveryError, "^media$"):
            archive.copy_assets(media_source, self.folder/"assets")
        self.runner.queue("backup", now=self.timestamp)
        with patch.object(self.runner, "space", return_value=False):
            self.assertTrue(self.runner.tick(self.timestamp))
        with self.runner.state() as state:
            self.assertEqual(state["history"][0]["error"], "storage")
            self.assertEqual(state["job"]["phase"], "retry")
        self.assertTrue(self.runner.available(identifier))

    def test_schedule_lock_retry_restart_and_retention(self):
        now = int(datetime(2026, 11, 27, 12, tzinfo=UTC).timestamp())
        schedule = {"enabled":"1","interval":"1","time":"13:00","timezone":"UTC","retention":"1"}
        self.assertFalse(self.runner.tick(now))
        self.runner.settings(schedule, now)
        self.assertFalse(self.runner.tick(now+3599))
        with recovery.lock(self.runner.folder/"execution.lock"):
            self.assertFalse(self.runner.tick(now+3600))
        self.assertTrue(self.runner.tick(now+3600))
        with self.runner.state() as state:
            first = state["history"][0]["id"]
        self.runner.queue("restore", first, now=now+3600)
        self.assertTrue(self.runner.tick(now+3600))
        second = self.backup(now+3700)
        corrupt = self.runner.bundles / "owner-backup.mtdump"
        corrupt.write_bytes(b"fixture owner file")
        self.assertTrue(self.runner.tick(now+86400+3600))
        self.assertTrue(self.runner.tick(now+2*86400+3600))
        self.assertFalse(self.runner.available(second))
        self.assertTrue(self.runner.available(first))
        self.assertEqual(corrupt.read_bytes(), b"fixture owner file")

        for action in ("backup", "restore"):
            failure = now+2*86400+4000
            identifier = self.runner.queue(action, first if action == "restore" else None, now=failure)
            child_source = """
import os
from pathlib import Path
import sys
import recovery

root, folder = map(Path, sys.argv[1:3])
runner = recovery.Recovery(root, folder, version="interruption fixture")

def crash(job, estimate):
    partial = runner.work / job["id"]
    partial.mkdir()
    (partial / "incomplete").write_bytes(b"interrupted fixture output")
    os._exit(73)

runner.execute = crash
runner.tick(int(sys.argv[3]))
"""
            child = subprocess.run([sys.executable, "-c", child_source, str(self.runner.folder), str(self.folder),
                                    str(failure)], env={**os.environ, "APP_ENV":"development", "SQLITE_PATH":str(self.source)},
                                   check=False, timeout=10)
            self.assertEqual(child.returncode, 73)
            partial = self.runner.work / identifier
            self.assertTrue((partial/"incomplete").is_file())
            restarted = recovery.Recovery(self.runner.folder, self.folder)
            self.assertFalse(restarted.tick(failure))
            self.assertFalse(partial.exists())
            with restarted.state() as state:
                self.assertEqual(state["history"][0]["error"], "interrupted")
            self.assertTrue(restarted.tick(failure+60))
            with restarted.state() as state:
                self.assertEqual(state["history"][0]["outcome"], "success")

    def test_populated_catalog_is_verified_without_rewriting_and_rejects_invalid_state(self):
        scope = observability.database_scope()
        identifier = self.backup()
        restore_id = self.runner.queue("restore", identifier, now=self.timestamp)
        self.assertTrue(self.runner.tick(self.timestamp))
        catalog = self.runner.state_file
        bundle = self.runner.bundle(identifier)
        original_state, original_archive = catalog.read_bytes(), bundle.read_bytes()
        self.assertEqual(validate_catalog(self.runner, archive, scope), 2)
        self.assertEqual(validate_catalog(recovery.Recovery(self.runner.folder, self.folder), archive, scope), 2)
        self.assertEqual(catalog.read_bytes(), original_state)
        self.assertEqual(bundle.read_bytes(), original_archive)
        for tamper in ("restore_reference", "wrong_scope", "invalid_history", "schedule"):
            with self.subTest(tamper=tamper):
                data = json.loads(original_state)
                if tamper == "restore_reference":
                    self.assertEqual(data["history"][0]["id"], restore_id)
                    data["history"][0]["archive"] = "a" * 32
                elif tamper == "wrong_scope":
                    data["history"][1]["scope"] = "other"
                elif tamper == "invalid_history":
                    data["history"].append(data["history"][0])
                else:
                    data["settings"]["enabled"] = True
                catalog.write_text(json.dumps(data))
                with self.assertRaises(RuntimeError):
                    validate_catalog(self.runner, archive, scope)
        catalog.write_bytes(original_state)
        bundle.write_bytes(original_archive[:-1] + bytes([original_archive[-1] ^ 1]))
        with self.assertRaisesRegex(archive.RecoveryError, "^integrity$"):
            validate_catalog(self.runner, archive, scope)
        bundle.write_bytes(original_archive)
        pending = self.runner.queue("backup", now=self.timestamp)
        with self.assertRaises(RuntimeError):
            validate_catalog(self.runner, archive, scope)
        self.assertEqual(validate_catalog(self.runner, archive, scope, allow_pending=True), 2)
        self.assertTrue(self.runner.tick(self.timestamp, manual_only=True))
        with self.runner.state() as data:
            self.assertEqual(data["history"][0]["id"], pending)

    def test_los_angeles_daily_schedule_dst_sleep_and_manual_competition(self):
        zone = ZoneInfo("America/Los_Angeles")
        local = lambda month, day, hour, fold=0: int(datetime(2026, month, day, hour, tzinfo=zone, fold=fold).timestamp())
        schedule = {"enabled":"1","interval":"1","time":"03:00","timezone":zone.key,"retention":"30"}
        self.runner.settings(schedule, local(3, 6, 0))
        with self.runner.state() as state:
            settings = state["settings"]
        self.assertEqual(recovery.next_schedule(settings, local(3,7,3)), local(3,8,3))
        self.assertEqual(local(3,8,3)-local(3,7,3), 23 * 3600)
        self.assertEqual(recovery.next_schedule(settings, local(10,31,3)), local(11,1,3))
        self.assertEqual(local(11,1,3)-local(10,31,3), 25 * 3600)
        self.assertEqual(recovery.scheduled_at(dict(settings,time="01:00"), local(11,1,1,fold=1)),
                         local(11,1,1,fold=0))
        self.assertEqual(recovery.scheduled_at(dict(settings,time="02:00"), local(3,8,3)), local(3,8,3))
        wake = local(3,10,8)
        with self.assertRaisesRegex(archive.RecoveryError, "^schedule$"):
            self.runner.tick(wake, manual_only=True)
        manual = self.runner.queue("backup", now=wake)
        self.assertTrue(self.runner.tick(wake))
        self.assertTrue(self.runner.tick(wake))
        self.assertFalse(self.runner.tick(wake))
        with self.runner.state() as state:
            scheduled, manual_record = state["history"]
            self.assertEqual((scheduled["slot"], manual_record["id"]), (local(3,10,3), manual))
        restarted = recovery.Recovery(self.runner.folder, self.folder)
        self.assertFalse(restarted.tick(wake))

    def test_temporary_key_unavailability_retries_without_archive_fallback(self):
        identifier = self.runner.queue("backup", now=self.timestamp)
        with patch.dict("os.environ", {"BACKUP_KEY_FILE": str(self.folder / "unmounted-key")}):
            self.assertTrue(self.runner.tick(self.timestamp, manual_only=True))
            self.assertFalse(self.runner.available(identifier))
        restarted = recovery.Recovery(self.runner.folder, self.folder)
        self.assertTrue(restarted.tick(self.timestamp+60, manual_only=True))
        with restarted.state() as state:
            success, failure = state["history"]
            self.assertEqual((success["id"], failure["id"], failure["error"]), (identifier, identifier, "key"))
        self.assertTrue(restarted.available(identifier))

    def test_alert_episodes_deduplicate_and_clear(self):
        now = int(datetime(2026, 11, 27, 12, tzinfo=UTC).timestamp())
        identifier = self.backup(now)
        self.runner.settings({"enabled":"1", "interval":1, "time":"13:00", "timezone":"UTC", "retention":30}, now)
        with patch.object(self.runner, "space", return_value=False):
            self.runner.tick(now+3600)
            self.runner.publish_health(now+3*86400+7200)
        monitor = observability.Monitor(self.folder, expected_workers=())
        state = monitor.snapshot(force=True)
        for alert in ("backup_failed", "backup_missed", "backup_stale", "backup_storage"):
            self.assertIn(alert, state["alerts"])
        self.assertEqual(state["backup"], now)
        monitor.snapshot(force=True)
        records, _ = monitor.logs.search(component="monitor")
        self.assertEqual(sum(row.get("alert") == "backup_failed" and row["event"] == "alert_open"
                             for row in records), 1)
        self.runner.tick(now+3*86400+7200)
        self.assertNotIn("backup_failed", monitor.snapshot(force=True)["alerts"])

        bundle = self.runner.bundle(identifier)
        bundle.write_bytes(b"corrupt isolated bundle")
        self.runner.queue("restore", identifier, now=now+3*86400+7201)
        self.runner.tick(now+3*86400+7201)
        self.assertTrue({"backup_integrity", "backup_restore"} <= set(monitor.snapshot(force=True)["alerts"]))

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import secrets
from tempfile import TemporaryDirectory
from unittest.mock import patch

import admin_auth as auth
import admin_mfa as mfa
import admin_policy
import admin_security as security
import database
from test_core import DatabaseCase


class AdminSecurityTests(DatabaseCase):
    email = "security-owner@example.test"
    password = "isolated security fixture password"
    ip = "127.0.0.1"

    def setUp(self):
        super().setUp()
        directory = Path(self.enterContext(TemporaryDirectory()))
        self.key = directory / "mfa.key"
        mfa.create_key(self.key)
        self.enterContext(patch.dict(os.environ, {"ADMIN_MFA_KEY_FILE": str(self.key)}))
        self.tick = auth.clock()
        self.enterContext(patch.object(auth, "clock", side_effect=lambda: self.tick))
        auth.bootstrap(self.email, self.password)
        self.token = self.login()
        self.actor = auth.account_for(self.token)["id"]

    def login(self, factor="", **values):
        return auth.login(self.email, self.password, self.ip, factor=factor, **values)

    def factor(self, pending=False):
        table = "administrator_mfa_pending" if pending else "administrator_mfa"
        with database.transaction() as db:
            seed = db.execute(f"SELECT encrypted_seed FROM {table} WHERE account_id=?", (self.actor,)).fetchone()
            return mfa.authenticator(self.actor, seed["encrypted_seed"]).at(self.tick)

    def enroll(self):
        security.change(self.token, "enroll", {}, self.ip)
        code = self.factor(pending=True)
        token, _, codes = security.change(self.token, "activate", {"factor": code}, self.ip)
        self.assertIsNone(auth.account_for(self.token))
        self.token = token
        return codes

    def test_enrollment_is_bound_to_session_and_recovery_output_once(self):
        other = self.login()
        security.change(self.token, "enroll", {}, self.ip)
        self.assertTrue(security.qr(self.token).startswith(b"\x89PNG"))
        with self.assertRaisesRegex(auth.AuthError, "mfa_invalid"):
            security.qr(other)
        codes = self.enroll()
        self.assertEqual(len(set(codes)), 10)
        self.assertIsNone(auth.account_for(other))
        with self.assertRaisesRegex(auth.AuthError, "mfa_invalid"):
            security.qr(self.token)
        with database.transaction() as db:
            account, enabled, _, events, pending, count = security.overview(db, self.token)
            self.assertEqual((account["id"], enabled, pending, count), (self.actor, True, False, 10))
            self.assertNotIn("token_hash", account.keys())
            stored = str([dict(row) for row in db.execute("SELECT * FROM administrator_mfa")])
            audit = str([dict(row) for row in events])
            for secret in (self.token, self.password, codes[0], self.email):
                self.assertNotIn(secret, stored + audit)
            self.assertTrue(any(row["event"] == "mfa_enrolled" for row in events))

    def test_replay_and_concurrent_recovery_are_single_use(self):
        codes = self.enroll()
        with self.assertRaisesRegex(auth.AuthError, "mfa_invalid"):
            self.login(self.factor())
        self.tick += 30
        def try_login(code):
            try:
                return bool(self.login(code))
            except auth.AuthError:
                return False
        for code in (self.factor(), codes[0]):
            with ThreadPoolExecutor(max_workers=2) as pool:
                self.assertCountEqual(pool.map(try_login, (code, code)), [True, False])
        self.assertIsNone(auth.account_for(self.token))
        with database.transaction() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) AS n FROM administrator_recovery_codes").fetchone()["n"], 9)
            self.assertEqual(db.execute("SELECT COUNT(*) AS n FROM administrator_security_events "
                                        "WHERE event='recovery_used'").fetchone()["n"], 1)

    def test_factor_brute_force_uses_account_bucket_across_addresses(self):
        self.enroll()
        for index in range(5):
            with self.assertRaisesRegex(auth.AuthError, "mfa_invalid"):
                auth.login(self.email, self.password, f"127.0.0.{index+2}", factor="")
        with self.assertRaisesRegex(auth.AuthError, "rate_limit"):
            auth.login(self.email, self.password, "127.0.0.99", factor=self.factor())

    def test_lost_device_recovery_password_reset_and_owner_console(self):
        self.enroll()
        password = "replacement account password"
        auth.reset_password(auth.issue_reset(self.email), password, self.ip)
        self.assertIsNone(auth.account_for(self.token))
        with self.assertRaisesRegex(auth.AuthError, "mfa_invalid"):
            auth.login(self.email, password, self.ip)
        auth.recover(self.email, self.password, clear_mfa=True)
        self.assertIsNotNone(auth.account_for(self.login()))
        with database.transaction() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM administrator_mfa").fetchone())
            self.assertEqual(db.execute("SELECT COUNT(*) AS n FROM administrator_recovery_codes").fetchone()["n"], 0)

    def test_step_up_recovery_regeneration_disable_and_absolute_expiry(self):
        codes = self.enroll()
        self.tick += auth.RECENT_SECONDS
        with self.assertRaisesRegex(auth.AuthError, "reauth_required"):
            security.change(self.token, "disable", {"factor": codes[0]}, self.ip)
        expiry = auth.account_for(self.token)["expires_at"]
        old = self.token
        self.token, _ = security.reauthenticate(old, self.password, codes[0], self.ip)
        self.assertEqual(auth.account_for(self.token)["expires_at"], expiry)
        self.assertIsNone(auth.account_for(old))
        self.token, _, updated = security.change(self.token, "codes", {"factor": codes[1]}, self.ip)
        with self.assertRaisesRegex(auth.AuthError, "mfa_invalid"):
            self.login(codes[2])
        off, _, _ = security.change(self.token, "disable", {"factor": updated[0]}, self.ip)
        self.assertIsNone(auth.account_for(self.token))
        self.assertIsNotNone(auth.account_for(off))

    def test_idle_expiry_session_fencing_and_revoke_others(self):
        remembered = self.login(remember=True)
        another = self.login()
        owner = auth.account_for(self.token)
        auth.manage_account(self.actor, "", "foreign-staff@example.test", "staff", True, self.password)
        foreign = auth.login("foreign-staff@example.test", self.password, self.ip)
        with self.assertRaisesRegex(auth.AuthError, "forbidden"):
            security.change(self.token, "revoke", {"session_ref": auth.account_for(foreign)["session_ref"]}, self.ip)
        security.change(self.token, "revoke", {"session_ref": auth.account_for(another)["session_ref"]}, self.ip)
        self.assertIsNone(auth.account_for(another))
        security.change(self.token, "revoke_others", {}, self.ip)
        self.assertIsNone(auth.account_for(remembered))
        self.assertEqual(auth.account_for(self.token)["session_ref"], owner["session_ref"])
        with patch.dict(os.environ, {"ADMIN_SESSION_IDLE_SECONDS":"120"}):
            self.tick += 90
            self.assertIsNotNone(auth.account_for(self.token))
            self.tick += 120
            self.assertIsNone(auth.account_for(self.token))
        self.assertIsNotNone(auth.account_for(foreign))

    def test_transaction_boundary_enforces_staff_role_and_recent_factor(self):
        auth.manage_account(self.actor, "", "fixture-staff@example.test", "staff", True, self.password)
        staff = auth.login("fixture-staff@example.test", self.password, self.ip)
        with database.transaction() as db:
            for method, path in (("GET","/admin/business/export/customers.csv"), ("GET","/admin/invoices"),
                                 ("POST",admin_policy.SMTP[0]), ("POST","/admin/payments"), ("GET","/admin/accounts")):
                with self.assertRaisesRegex(auth.AuthError, "forbidden"):
                    auth.require_session(db, staff, method=method, path=path)
            self.assertIsNotNone(auth.require_session(db, staff, method="GET", path="/admin/orders"))
        self.tick += auth.RECENT_SECONDS
        with database.transaction() as db, self.assertRaisesRegex(auth.AuthError, "reauth_required"):
            auth.require_session(db, self.token, recent=True, method="GET", path="/admin/business/export/customers.csv")

    def test_private_key_mode_and_missing_key_fail_closed(self):
        self.assertEqual(self.key.stat().st_mode & 0o777, 0o600)
        self.key.chmod(0o644)
        with self.assertRaisesRegex(auth.AuthError, "mfa_unavailable"):
            security.change(self.token, "enroll", {}, self.ip)
        self.key.chmod(0o600)
        self.enroll()
        self.tick += 30
        factor = self.factor()
        with patch.dict(os.environ, {"ADMIN_MFA_KEY_FILE":""}):
            with self.assertRaisesRegex(auth.AuthError, "mfa_unavailable"):
                self.login(factor)

    def test_new_sqlite_database_permission_and_existing_mode_are_preserved(self):
        path = self.key.parent / "private.sqlite3"
        with patch.multiple(database, DB_PATH=str(path), DATABASE_URL=None):
            database.migrate()
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            path.chmod(0o640)
            database.migrate()
            self.assertEqual(path.stat().st_mode & 0o777, 0o640)
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute("PRAGMA quick_check").fetchone(), ("ok",))


class AdminSecurityUpgradeTests(DatabaseCase):
    def setUp(self):
        paths = [p for p in database.migration_paths() if p.name[:3] <= "014"]
        with patch.object(database, "migration_paths", return_value=paths):
            super().setUp()

    def test_existing_credentials_and_session_survive_without_inheriting_recent_authentication(self):
        email, password = "upgrade-owner@example.test", "isolated upgrade fixture password"
        auth.bootstrap(email, password)
        token = secrets.token_urlsafe(32)
        expiration = auth.clock() + 3600
        with database.transaction(write=True) as db:
            owner = db.execute("SELECT id FROM administrator_accounts").fetchone()["id"]
            db.execute("INSERT INTO administrator_sessions VALUES (?,?,?)", (auth.token_hash(token), owner, expiration))
        database.migrate()
        row = auth.account_for(token)
        self.assertEqual((row["id"], row["expires_at"], row["authenticated_at"]), (owner, expiration, None))
        self.assertTrue(row["session_ref"])
        with database.transaction() as db, self.assertRaisesRegex(auth.AuthError, "reauth_required"):
            auth.require_session(db, token, recent=True)
        self.assertTrue(auth.login(email, password, "127.0.0.1"))

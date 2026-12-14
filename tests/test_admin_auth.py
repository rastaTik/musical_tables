from unittest.mock import patch

import admin_auth as auth
import database
from server import admin_allowed, local_admin_origin
from test_core import DatabaseCase


class AdminAuthTests(DatabaseCase):
    email = "owner@example.test"
    password = "test-only password for administrator"

    def setUp(self):
        super().setUp()
        auth.bootstrap(self.email, self.password)

    def test_login_invalid_credentials_and_throttling(self):
        with self.assertRaisesRegex(auth.AuthError, "invalid_email"):
            auth.login("invalid-email", self.password, "127.0.0.1")
        for _ in range(6):
            with self.assertRaisesRegex(auth.AuthError, "invalid_login"):
                auth.login(self.email, "wrong-password", "127.0.0.1")
        with self.assertRaisesRegex(auth.AuthError, "rate_limit"):
            auth.login(self.email, self.password, "127.0.0.2")
        with patch.object(auth, "clock", return_value=auth.clock() + auth.WINDOW + 1):
            token = auth.login(self.email.upper(), self.password, "127.0.0.1")
            self.assertEqual(auth.account_for(token)["role"], "super_admin")
        with database.transaction() as db:
            hashed = db.execute("SELECT password_hash FROM administrator_accounts").fetchone()["password_hash"]
            stored = db.execute("SELECT token_hash FROM administrator_sessions").fetchone()["token_hash"]
        self.assertTrue(hashed.startswith("$argon2id$"))
        self.assertNotEqual(stored, token)

    def test_logout_rotation_and_absolute_session_expiry(self):
        time = auth.clock()
        with patch.object(auth, "clock", return_value=time):
            normal = auth.login(self.email, self.password, "127.0.0.1")
            replaced = auth.login(self.email, self.password, "127.0.0.1", previous=normal)
            remembered = auth.login(self.email, self.password, "127.0.0.1", remember=True)
            self.assertIsNone(auth.account_for(normal))
        with patch.object(auth, "clock", return_value=time + auth.SESSION_SECONDS):
            self.assertIsNone(auth.account_for(replaced))
            self.assertIsNotNone(auth.account_for(remembered))
        with patch.object(auth, "clock", return_value=time + auth.REMEMBER_SECONDS):
            self.assertIsNone(auth.account_for(remembered))
        auth.logout(remembered)
        self.assertIsNone(auth.account_for(remembered))

    def test_password_reset_expires_is_single_use_and_revokes_sessions(self):
        original_session = auth.login(self.email, self.password, "127.0.0.1")
        expired = auth.issue_reset(self.email)
        with patch.object(auth, "clock", return_value=auth.clock() + auth.RESET_SECONDS):
            self.assertFalse(auth.can_reset(expired))
        token = auth.issue_reset(self.email)
        self.assertFalse(auth.can_reset(expired))
        self.assertIsNone(auth.issue_reset("missing@example.test"))
        self.assertTrue(auth.can_reset(token))
        changed = "new password after one-time reset"
        auth.reset_password(token, changed, "127.0.0.1")
        self.assertIsNone(auth.account_for(original_session))
        with self.assertRaisesRegex(auth.AuthError, "invalid_reset"):
            auth.reset_password(token, self.password, "127.0.0.1")
        with self.assertRaisesRegex(auth.AuthError, "invalid_login"):
            auth.login(self.email, self.password, "127.0.0.1")
        self.assertIsNotNone(auth.account_for(auth.login(self.email, changed, "127.0.0.1")))

    def test_role_changes_and_disable_revoke_sessions_and_protect_last_owner(self):
        token = auth.login(self.email, self.password, "127.0.0.1")
        owner = auth.account_for(token)["id"]
        with self.assertRaisesRegex(auth.AuthError, "already_configured"):
            auth.bootstrap("another@example.test", self.password)
        with self.assertRaisesRegex(auth.AuthError, "last_super"):
            auth.manage_account(owner, owner, self.email, "staff", True, "")
        auth.manage_account(owner, "", "staff@example.test", "staff", True, self.password)
        staff_session = auth.login("staff@example.test", self.password, "127.0.0.1")
        staff_id = auth.account_for(staff_session)["id"]
        with self.assertRaisesRegex(auth.AuthError, "forbidden"):
            auth.manage_account(staff_id, staff_id, "staff@example.test", "super_admin", True, "")
        auth.manage_account(owner, staff_id, "staff@example.test", "admin", True, "")
        self.assertIsNone(auth.account_for(staff_session))
        admin_session = auth.login("staff@example.test", self.password, "127.0.0.1")
        auth.manage_account(owner, staff_id, "staff@example.test", "admin", False, "")
        self.assertIsNone(auth.account_for(admin_session))
        with self.assertRaisesRegex(auth.AuthError, "invalid_login"):
            auth.login("staff@example.test", self.password, "127.0.0.1")


class AuthorizationTests(DatabaseCase):
    def test_portal_privileges_and_origin(self):
        self.assertTrue(admin_allowed("staff", "GET", "/admin/orders/" + "a" * 24))
        self.assertFalse(admin_allowed("staff", "POST", "/admin/confirm"))
        self.assertFalse(admin_allowed("staff", "POST", "/admin/seasonal/upload"))
        self.assertFalse(admin_allowed("admin", "POST", "/admin/accounts/new"))
        self.assertTrue(admin_allowed("admin", "POST", "/admin/seasonal/upload"))
        self.assertTrue(admin_allowed("super_admin", "POST", "/admin/accounts/new"))
        self.assertFalse(local_admin_origin("http://example.test"))
        self.assertFalse(local_admin_origin("https://example.test/untrusted"))
        self.assertTrue(local_admin_origin("http://127.0.0.1:8000"))
        self.assertTrue(local_admin_origin("https://example.test"))

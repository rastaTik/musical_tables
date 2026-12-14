from email.message import Message
import hashlib
from pathlib import Path
import secrets
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import beta_backup
import customer_beta


class BetaGateTests(unittest.TestCase):
    def test_session_tampering_expiration_and_revocation(self):
        key = secrets.token_bytes(32)
        digest = hashlib.sha256(b"fixture").hexdigest()
        body = f"{digest}.200"
        token = body + "." + customer_beta.sign(key, body)
        self.assertTrue(customer_beta.session_valid(token, key, {digest}, 100))
        self.assertFalse(customer_beta.session_valid(token, key, {digest}, 200))
        self.assertFalse(customer_beta.session_valid(token, key, set(), 100))
        self.assertFalse(customer_beta.session_valid(token.replace(".200.", ".201."), key, {digest}, 100))

    def test_proxy_and_origin_fail_closed(self):
        class Handler:
            path_only = "/admin/media"
            def respond(self, status, *args, **opts):
                self.status = status

        beta = customer_beta.handler_class(Handler, "https://beta.example.com", False, b"fixture", set())
        for headers, expected in (
            ({"Host": "beta.example.com", "X-Forwarded-Proto": "https", "Origin": "https://beta.example.com",
              "Content-Length": "10"}, True),
            ({"Host": "foreign.example.com", "X-Forwarded-Proto": "https"}, False),
            ({"Host": "beta.example.com", "X-Forwarded-Proto": "http, https"}, False),
            ({"Host": "beta.example.com", "X-Forwarded-Proto": "https", "Origin": "https://foreign.example.com"}, False),
            ({"Host": "beta.example.com", "X-Forwarded-Proto": "https", "Origin": "https://beta.example.com",
              "Transfer-Encoding": "chunked", "Content-Length": "10"}, False),
        ):
            with self.subTest(headers=headers):
                request = beta()
                request.headers = Message()
                for name, value in headers.items():
                    request.headers[name] = value
                self.assertEqual(request.admitted(write=True), expected)

    def test_external_mail_requires_explicit_approval_and_allowlist(self):
        with patch.dict("os.environ", {}, clear=True):
            self.assertIsNone(customer_beta.mail_settings())
        with patch.dict("os.environ", {"CUSTOMER_BETA_EXTERNAL_MAIL": "1"}, clear=True):
            with self.assertRaises(ValueError):
                customer_beta.mail_settings()

    def test_verified_sqlite_copy_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw).resolve()
            origin, backup, restored = [root / name for name in ("source", "backup", "restore")]
            with sqlite3.connect(origin) as db:
                db.execute("CREATE TABLE fixture (id INT)")
                db.execute("INSERT INTO fixture VALUES (42)")
            beta_backup.copy(origin, backup)
            beta_backup.copy(backup, restored)
            with sqlite3.connect(restored) as db:
                self.assertEqual(db.execute("SELECT id FROM fixture").fetchall(), [(42,)])
            with self.assertRaises(FileExistsError):
                beta_backup.copy(origin, backup)

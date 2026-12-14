"""Native macOS browser verification with a private database and synthetic factors."""
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

import admin_auth as auth
import admin_mfa as mfa
import database
from admin_security_http_check import PASSWORD
from server import Handler
from system_http_check import local_site


def run():
    with TemporaryDirectory() as directory:
        folder = Path(directory)
        key, binary = folder / "mfa.key", folder / "security-webkit"
        mfa.create_key(key)
        subprocess.run(["swiftc", "-module-cache-path", os.getenv("WEBKIT_SWIFT_CACHE", str(folder/"swift")),
                        "tests/security_webkit.swift", "-o", binary], check=True)
        stamp = auth.clock()
        original = Handler.do_GET

        def do_get(self):
            nonlocal stamp
            if self.path_only not in ("/fixture/factor", "/fixture/reset"):
                return original(self)
            locale = parse_qs(urlsplit(self.path).query)["lang"][0]
            assert locale in ("hy", "en", "ru")
            if self.path_only == "/fixture/reset":
                token = auth.issue_reset(f"browser-{locale}@example.test")
                return self.respond(200, "/admin/reset-password?token=" + token, "text/plain")
            stamp += 31
            with database.transaction() as db:
                row = db.execute("SELECT a.id,COALESCE(p.encrypted_seed,m.encrypted_seed) AS seed "
                                 "FROM administrator_accounts a LEFT JOIN administrator_mfa_pending p ON p.account_id=a.id "
                                 "LEFT JOIN administrator_mfa m ON m.account_id=a.id WHERE a.email=?",
                                 (f"browser-{locale}@example.test",)).fetchone()
                return self.respond(200, mfa.authenticator(row["id"], row["seed"]).at(stamp), "text/plain")

        with patch.multiple(database, DATABASE_URL=None, DB_PATH=str(folder / "browser.sqlite3")), patch.dict(
                os.environ, {"ADMIN_MFA_KEY_FILE":str(key)}), patch.object(auth, "clock", side_effect=lambda:stamp), patch.object(
                Handler, "do_GET", do_get):
            database.migrate()
            auth.bootstrap("browser-owner@example.test", PASSWORD)
            owner = auth.account_for(auth.login("browser-owner@example.test", PASSWORD, "127.0.0.1"))["id"]
            for locale in ("hy", "en", "ru"):
                auth.manage_account(owner, "", f"browser-{locale}@example.test", "staff", True, PASSWORD)
                auth.login(f"browser-{locale}@example.test", PASSWORD, "127.0.0.1")
            with local_site(workers=False) as origin:
                subprocess.run([binary, origin], timeout=120, check=True)
            with database.transaction() as db:
                for event in ("mfa_enrolled", "recovery_used", "mfa_failure", "reauthenticated"):
                    expected = 4 if event == "mfa_failure" else 3
                    assert db.execute("SELECT COUNT(*) AS n FROM administrator_security_events WHERE event=?", (event,)).fetchone()["n"] == expected
    print("PASS localized MFA and session activity verified in the isolated database")


if __name__ == "__main__":
    run()

"""End-to-end recovery-code authentication with the SQLite acceptance freeze."""
from concurrent.futures import ThreadPoolExecutor
from copy import copy
from http.cookiejar import CookieJar
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from urllib.error import URLError
from urllib.request import HTTPCookieProcessor, build_opener
from unittest.mock import patch

import admin_auth as auth
import admin_mfa as mfa
import admin_security as security
import database
from system_http_check import request

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = "http://127.0.0.1:18000"
PASSWORD = "isolated frozen recovery fixture password"


def client(jar=None):
    return build_opener(HTTPCookieProcessor(CookieJar() if jar is None else jar))


def enroll(email, stamp):
    auth.bootstrap(email, PASSWORD)
    with patch.object(auth, "clock", return_value=stamp - 120):
        token = auth.login(email, PASSWORD, "127.0.0.1")
        identifier = auth.account_for(token)["id"]
        security.change(token, "enroll", {}, "127.0.0.1")
        with database.transaction() as db:
            seed = db.execute("SELECT encrypted_seed FROM administrator_mfa_pending WHERE account_id=?",
                              (identifier,)).fetchone()["encrypted_seed"]
        totp = mfa.authenticator(identifier, seed)
        _, _, codes = security.change(token, "activate", {"factor":totp.at(stamp - 120)}, "127.0.0.1")
    return identifier, totp, codes


def counts(account):
    with database.transaction() as db:
        return tuple(db.execute(f"SELECT count(*) AS n FROM {table} WHERE account_id=?", (account,)).fetchone()["n"]
                     for table in ("administrator_recovery_codes", "administrator_resets", "administrator_mfa_pending",
                                   "administrator_sessions"))


def prepare_cleanup(account):
    with database.transaction(write=True) as db:
        session = db.execute("SELECT session_ref FROM administrator_sessions WHERE account_id=?",
                             (account,)).fetchone()["session_ref"]
        seed = db.execute("SELECT encrypted_seed FROM administrator_mfa WHERE account_id=?",
                          (account,)).fetchone()["encrypted_seed"]
        db.execute("INSERT INTO administrator_mfa_pending VALUES (?,?,?,?)", (account, session, seed, auth.clock()+600))


def login(browser, email, factor, *, password=PASSWORD):
    return request(ORIGIN, browser, "/admin/login?lang=en", {"email":email,"password":password,"factor":factor})[0]


def step_up(browser, factor, **options):
    return request(ORIGIN, browser, "/admin/security?lang=en",
                   {"action":"reauth","password":PASSWORD,"factor":factor}, **options)[0]


def assert_authenticated(browser):
    status, _, body = request(ORIGIN, browser, "/admin/security?lang=en")
    assert status == 200 and b"/admin/logout" in body


def run():
    with TemporaryDirectory(prefix="mt-frozen-recovery-") as folder:
        root = Path(folder).resolve()
        path = root / "fixture.sqlite3"
        key = root / "fixture.key"
        mfa.create_key(key)
        env = {"PATH":os.defpath,"APP_ENV":"development","PORT":"18000","PUBLIC_URL":ORIGIN,
               "SQLITE_PATH":str(path),"ADMIN_MFA_KEY_FILE":str(key),"CUSTOMER_MAIL_WORKER":"0",
               "SYSTEM_OBSERVABILITY_DIR":str(root/"monitor"),"BACKUP_DIR":str(root/"backups"),
               "PYTHONDONTWRITEBYTECODE":"1"}
        with patch.multiple(database, DB_PATH=str(path), DATABASE_URL=None), patch.dict("os.environ", env):
            database.migrate()
            email = "frozen-recovery@example.test"
            account, totp, codes = enroll(email, auth.clock())
            with (root/"server.log").open("xb") as output:
                child = subprocess.Popen((sys.executable,str(ROOT/"tools/phase065_acceptance_server.py"),str(ROOT),str(path)),
                                         cwd=ROOT,env=env,stdout=output,stderr=output)
            try:
                for _ in range(100):
                    try:
                        if request(ORIGIN, client(), "/healthz")[0] == 200:
                            break
                    except URLError:
                        pass
                    assert child.poll() is None
                    time.sleep(.05)
                else:
                    raise AssertionError("Frozen fixture did not start")
                jar = CookieJar()
                owner = build_opener(HTTPCookieProcessor(jar))
                assert login(owner,email,totp.now()) == 200
                assert_authenticated(owner)
                reset = auth.issue_reset(email)
                prepare_cleanup(account)
                original = counts(account)
                assert original == (10, 1, 1, 2)
                assert step_up(client(),codes[0]) == 401
                assert step_up(owner,codes[0],origin_override="https://unrelated.example.test") == 403
                assert login(client(),email,codes[0],password="incorrect fixture password") == 401
                invalid = ("f" if codes[0][0] != "f" else "e") + codes[0][1:]
                assert step_up(owner,invalid) == 400
                assert counts(account) == original and auth.can_reset(reset)
                with database.transaction(write=True) as db:
                    db.execute("CREATE TRIGGER fixture_cleanup_failure BEFORE DELETE ON administrator_resets "
                               "BEGIN SELECT RAISE(ABORT, 'fixture cleanup failure'); END")
                assert step_up(owner,codes[0]) == 500
                assert_authenticated(owner)
                assert counts(account) == original and auth.can_reset(reset)
                with database.transaction(write=True) as db:
                    db.execute("DROP TRIGGER fixture_cleanup_failure")
                    db.execute("DELETE FROM administrator_limits")
                old = CookieJar()
                for cookie in jar:
                    old.set_cookie(copy(cookie))
                assert step_up(owner,codes[0]) == 200
                assert_authenticated(owner)
                assert b'action="/admin/login"' in request(ORIGIN,client(old),"/admin/security?lang=en")[2]
                assert counts(account) == (9,0,0,1) and not auth.can_reset(reset)
                assert step_up(owner,codes[0]) == 400
                reset = auth.issue_reset(email)
                prepare_cleanup(account)
                with ThreadPoolExecutor(max_workers=2) as pool:
                    outcomes = list(pool.map(lambda _: login(client(),email,codes[1]), range(2)))
                assert sorted(outcomes) == [200,401]
                assert counts(account) == (8,0,0,1) and not auth.can_reset(reset)
                assert b'action="/admin/login"' in request(ORIGIN,owner,"/admin/security?lang=en")[2]
                with database.transaction(write=True) as db:
                    db.execute("DELETE FROM administrator_limits")
                assert login(owner,email,totp.at(auth.clock()+30)) == 200
                assert_authenticated(owner)
                for endpoint,fields in (
                    ("/admin/security",{"action":"password","password":PASSWORD}),
                    ("/admin/security",{"action":"enroll"}),
                    ("/admin/forgot-password",{"email":email}),
                    ("/admin/confirm",{"id":"fixture"}),
                    ("/api/bookings",{"action":"create"}),
                ):
                    assert request(ORIGIN,owner,endpoint,fields)[0] == 423
                with database.transaction(write=True) as db:
                    db.execute("UPDATE administrator_accounts SET role='staff' WHERE email=?", (email,))
                assert request(ORIGIN,owner,"/admin/backups")[0] == 403
            finally:
                if child.poll() is None:
                    child.terminate()
                    child.wait(timeout=10)
    print("PASS frozen recovery-code sign-in and step-up, atomic cleanup/rollback, concurrent replay, origin, sessions and write freeze")


if __name__ == "__main__":
    run()

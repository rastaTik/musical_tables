"""Database-backed administrator identities, sessions and account recovery."""
import argparse
from contextlib import contextmanager
from functools import lru_cache
from getpass import GetPassWarning, getpass
import hashlib
import os
from queue import Full, Queue
import re
import secrets
import sys
from email.message import EmailMessage
from threading import BoundedSemaphore, Thread
import time
import warnings

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

import admin_mfa
import admin_policy
from business import STAGING
from database import migrate, transaction

ROLES = ("super_admin", "admin", "staff")
SESSION_SECONDS = 8 * 3600
REMEMBER_SECONDS = 30 * 86400
RECENT_SECONDS = 600
RESET_SECONDS = 30 * 60
WINDOW = 15 * 60
COOKIE = "mt_admin_session"
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
EMAIL = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
HASHER = PasswordHasher()
HASH_SLOTS = BoundedSemaphore(3)


class AuthError(ValueError):
    pass


def clock():
    return int(time.time())


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def token_hash(token):
    return digest(token) if isinstance(token, str) and TOKEN.fullmatch(token) else ""


def normalize_email(value):
    email = value.strip().lower()
    if len(email) > 254 or not EMAIL.fullmatch(email):
        raise AuthError("invalid_email")
    local, host = email.split("@")
    if len(local) > 64 or local.startswith(".") or local.endswith(".") or ".." in local or any(
            len(label) > 63 or label.startswith("-") or label.endswith("-") for label in host.split(".")):
        raise AuthError("invalid_email")
    return email


def validate_password(password):
    if not 12 <= len(password) <= 128 or not password.strip():
        raise AuthError("password_length")


@contextmanager
def hash_slot():
    if not HASH_SLOTS.acquire(blocking=False):
        raise AuthError("rate_limit")
    try:
        yield
    finally:
        HASH_SLOTS.release()


def hash_password(password):
    validate_password(password)
    with hash_slot():
        return HASHER.hash(password)


@lru_cache(maxsize=1)
def dummy_hash():
    return HASHER.hash(secrets.token_urlsafe(32))


def charge(purpose, ip, email="", limit=6, window=WINDOW):
    now = clock()
    scopes = [(f"{purpose}:ip:{digest(ip)}", limit * 5)]
    if email:
        scopes.append((f"{purpose}:account:{digest(email)}", limit))
    with transaction(write=True) as db:
        db.execute("DELETE FROM administrator_limits WHERE expires_at <= ?", (now,))
        for key, maximum in scopes:
            row = db.execute("SELECT attempts FROM administrator_limits WHERE bucket = ?", (key,)).fetchone()
            if row and row["attempts"] >= maximum:
                raise AuthError("rate_limit")
        for key, _ in scopes:
            db.execute("INSERT INTO administrator_limits VALUES (?,?,?) ON CONFLICT(bucket) DO UPDATE "
                       "SET attempts=administrator_limits.attempts+1", (key, 1, now + window))


def audit_security(db, account, event, timestamp):
    db.execute("INSERT INTO administrator_security_events VALUES (?,?,?,?)",
               (secrets.token_hex(16), account, event, timestamp))


def record_security(account, event):
    with transaction(write=True) as db:
        audit_security(db, account, event, clock())


def idle_seconds():
    value = int(os.getenv("ADMIN_SESSION_IDLE_SECONDS", "43200"))
    if not 60 <= value <= REMEMBER_SECONDS:
        raise ValueError("ADMIN_SESSION_IDLE_SECONDS must be between 60 and 2592000.")
    return value


def check_password(row, password):
    if not 1 <= len(password) <= 128:
        raise AuthError("invalid_login")
    with hash_slot():
        hashed = row["password_hash"] if row and row["enabled"] else dummy_hash()
        try:
            if not HASHER.verify(hashed, password) or not row or not row["enabled"]:
                raise AuthError("invalid_login")
        except (VerificationError, InvalidHashError):
            raise AuthError("invalid_login") from None
        return HASHER.hash(password) if HASHER.check_needs_rehash(hashed) else hashed


def issue_session(db, account, remembered, timestamp, expires=None):
    token = secrets.token_urlsafe(32)
    expiration = expires or timestamp + (REMEMBER_SECONDS if remembered else SESSION_SECONDS)
    db.execute("INSERT INTO administrator_sessions "
               "(token_hash,account_id,expires_at,session_ref,issued_at,last_seen,authenticated_at,remembered) "
               "VALUES (?,?,?,?,?,?,?,?)",
               (digest(token), account, expiration, secrets.token_hex(16), timestamp, timestamp, timestamp, int(remembered)))
    return token


def login(email, password, ip, remember=False, previous="", factor=""):
    account = None
    try:
        email = normalize_email(email)
        charge("login", ip, email)
        with transaction() as db:
            row = db.execute("SELECT * FROM administrator_accounts WHERE email=?", (email,)).fetchone()
            account = row["id"] if row else None
            enrolled = account and db.execute("SELECT 1 FROM administrator_mfa WHERE account_id=?", (account,)).fetchone()
        upgraded = check_password(row, password)
        if enrolled:
            charge("mfa", ip, account)
        timestamp = clock()
        with transaction(write=True) as db:
            latest = db.execute("SELECT enabled,password_hash FROM administrator_accounts WHERE id=?", (account,)).fetchone()
            if not latest or not latest["enabled"] or latest["password_hash"] != row["password_hash"]:
                raise AuthError("invalid_login")
            if not enrolled and db.execute("SELECT 1 FROM administrator_mfa WHERE account_id=?", (account,)).fetchone():
                raise AuthError("mfa_invalid")
            verified = admin_mfa.verify(db, account, factor, timestamp)
            if verified:
                revoke(db, account)
                audit_security(db, account, verified, timestamp)
            if upgraded != row["password_hash"]:
                db.execute("UPDATE administrator_accounts SET password_hash=? WHERE id=?", (upgraded, account))
            db.execute("DELETE FROM administrator_limits WHERE bucket=?", (f"login:account:{digest(email)}",))
            db.execute("DELETE FROM administrator_sessions WHERE expires_at<=? OR token_hash=?", (timestamp, token_hash(previous)))
            token = issue_session(db, account, remember, timestamp)
            audit_security(db, account, "login_success", timestamp)
            return token
    except admin_mfa.FactorError as error:
        record_security(account, "mfa_failure")
        raise AuthError(str(error)) from None
    except AuthError as error:
        record_security(account, "mfa_failure" if str(error).startswith("mfa_") else "login_failure")
        raise


def session_for(db, token, timestamp):
    hashed = token_hash(token)
    if not hashed:
        return None
    return db.execute("SELECT a.id,a.email,a.role,s.session_ref,s.issued_at,s.last_seen,s.authenticated_at,s.remembered,s.expires_at "
                      "FROM administrator_sessions s JOIN administrator_accounts a ON a.id=s.account_id "
                      "WHERE s.token_hash=? AND s.expires_at>? AND a.enabled=1 AND "
                      "(s.last_seen IS NULL OR s.last_seen>?)",
                      (hashed, timestamp, timestamp-idle_seconds())).fetchone()


def account_for(token):
    if not token_hash(token):
        return None
    timestamp = clock()
    with transaction() as db:
        row = session_for(db, token, timestamp)
    if row and (not row["session_ref"] or timestamp - row["last_seen"] >= min(60, idle_seconds()//4)):
        with transaction(write=True) as db:
            timestamp = clock()
            row = session_for(db, token, timestamp)
            if row:
                db.execute("UPDATE administrator_sessions SET session_ref=?,last_seen=? WHERE token_hash=?",
                           (row["session_ref"] or secrets.token_hex(16), timestamp, token_hash(token)))
                row = session_for(db, token, timestamp)
    return dict(row) if row else None


def require_session(db, token, *, recent=False, method="", path=""):
    timestamp = clock()
    row = session_for(db, token, timestamp)
    if not row or path and not admin_policy.allows(row["role"], method, path):
        raise AuthError("forbidden")
    if recent and (row["authenticated_at"] is None or timestamp - row["authenticated_at"] >= RECENT_SECONDS):
        raise AuthError("reauth_required")
    return row


def logout(token):
    hashed = token_hash(token)
    if hashed:
        with transaction(write=True) as db:
            session = db.execute("SELECT account_id FROM administrator_sessions WHERE token_hash=?", (hashed,)).fetchone()
            if session:
                db.execute("DELETE FROM administrator_sessions WHERE token_hash=?", (hashed,))
                audit_security(db, session["account_id"], "session_revoked", clock())


def issue_reset(email):
    token = secrets.token_urlsafe(32)
    now = clock()
    with transaction(write=True) as db:
        row = db.execute("SELECT id FROM administrator_accounts WHERE email=? AND enabled=1", (email,)).fetchone()
        if not row:
            return None
        db.execute("DELETE FROM administrator_resets WHERE expires_at <= ? OR account_id = ?", (now, row["id"]))
        db.execute("INSERT INTO administrator_resets VALUES (?,?,?)", (digest(token), row["id"], now + RESET_SECONDS))
    return token


def valid_reset(db, token):
    return db.execute("SELECT r.account_id FROM administrator_resets r JOIN administrator_accounts a ON a.id=r.account_id "
                      "WHERE r.token_hash=? AND r.expires_at>? AND a.enabled=1",
                      (token_hash(token), clock())).fetchone()


def can_reset(token):
    with transaction() as db:
        return bool(valid_reset(db, token))


def revoke(db, account_id):
    db.execute("DELETE FROM administrator_sessions WHERE account_id=?", (account_id,))
    db.execute("DELETE FROM administrator_resets WHERE account_id=?", (account_id,))
    db.execute("DELETE FROM administrator_mfa_pending WHERE account_id=?", (account_id,))


def reset_password(token, password, ip):
    charge("reset-submit", ip, limit=5)
    if not can_reset(token):
        raise AuthError("invalid_reset")
    hashed = hash_password(password)
    with transaction(write=True) as db:
        row = valid_reset(db, token)
        if not row:
            raise AuthError("invalid_reset")
        db.execute("UPDATE administrator_accounts SET password_hash=? WHERE id=?", (hashed, row["account_id"]))
        revoke(db, row["account_id"])
        audit_security(db, row["account_id"], "password_changed", clock())


def bootstrap(email, password):
    email, hashed = normalize_email(email), hash_password(password)
    with transaction(write=True) as db:
        if db.execute("SELECT id FROM administrator_accounts LIMIT 1").fetchone():
            raise AuthError("already_configured")
        db.execute("INSERT INTO administrator_accounts VALUES (?,?,?,?,?,?)",
                   (secrets.token_hex(16), email, hashed, "super_admin", 1, clock()))


def manage_account(actor, target, email, role, enabled, password, session=None):
    email = normalize_email(email)
    if role not in ROLES:
        raise AuthError("invalid_role")
    hashed = hash_password(password) if password or not target else ""
    with transaction(write=True) as db:
        if session is not None and require_session(db, session, recent=True, method="POST", path="/admin/accounts/edit")["id"] != actor:
            raise AuthError("forbidden")
        current = db.execute("SELECT role FROM administrator_accounts WHERE id=? AND enabled=1", (actor,)).fetchone()
        if not current or current["role"] != "super_admin":
            raise AuthError("forbidden")
        match = db.execute("SELECT id FROM administrator_accounts WHERE email=?", (email,)).fetchone()
        if match and match["id"] != target:
            raise AuthError("duplicate_email")
        if target:
            account = db.execute("SELECT * FROM administrator_accounts WHERE id=?", (target,)).fetchone()
            if not account:
                raise AuthError("missing_account")
            if account["role"] == "super_admin" and account["enabled"] and (not enabled or role != "super_admin"):
                total = db.execute("SELECT COUNT(*) AS count FROM administrator_accounts WHERE enabled=1 AND role='super_admin'").fetchone()["count"]
                if total < 2:
                    raise AuthError("last_super")
            db.execute("UPDATE administrator_accounts SET email=?,password_hash=?,role=?,enabled=? WHERE id=?",
                       (email, hashed or account["password_hash"], role, int(enabled), target))
            if hashed or email != account["email"] or role != account["role"] or int(enabled) != account["enabled"]:
                revoke(db, target)
            if hashed:
                audit_security(db, target, "password_changed", clock())
            if role != account["role"] or enabled != account["enabled"]:
                audit_security(db, target, "role_changed", clock())
        else:
            target = secrets.token_hex(16)
            db.execute("INSERT INTO administrator_accounts VALUES (?,?,?,?,?,?)",
                       (target, email, hashed, role, int(enabled), clock()))
        audit_security(db, actor, "account_changed", clock())
        db.execute("INSERT INTO audits VALUES (?,?,?,?)", (secrets.token_hex(12), "administrator_account", target, clock()))


def mail_configured():
    return not STAGING and bool(os.getenv("ADMIN_SMTP_HOST") and os.getenv("ADMIN_SMTP_FROM"))


def send_reset(email, url, subject, body):
    if STAGING:
        raise RuntimeError("Administrator SMTP is disabled in staging.")
    mode = os.getenv("ADMIN_SMTP_SECURITY", "starttls")
    if mode not in ("starttls", "tls"):
        raise ValueError("ADMIN_SMTP_SECURITY must be starttls or tls")
    host = os.environ["ADMIN_SMTP_HOST"]
    port = int(os.getenv("ADMIN_SMTP_PORT") or ("465" if mode == "tls" else "587"))
    from mail_transport import connect

    message = EmailMessage()
    message["From"] = os.environ["ADMIN_SMTP_FROM"]
    message["To"] = email
    message["Subject"] = subject
    message.set_content(body + "\n\n" + url)
    with connect(host, mode, port, 8, os.getenv("ADMIN_SMTP_USER", ""), os.getenv("ADMIN_SMTP_PASSWORD", "")) as connection:
        connection.send_message(message)


def run_mailer(queue):
    import observability
    while True:
        email, url, subject, body = queue.get()
        try:
            token = issue_reset(email)
            if token:
                send_reset(email, url + token, subject, body)
        except Exception as error:
            observability.event("notification", "error", "worker_failure", error=observability.error_category(error))
        finally:
            queue.task_done()


@lru_cache(maxsize=1)
def mail_queue():
    queue = Queue(maxsize=24)
    Thread(target=run_mailer, args=(queue,), daemon=True).start()
    return queue


def request_reset(email, ip, url, subject, body):
    email = normalize_email(email)
    charge("reset", ip, email, limit=4, window=3600)
    if not mail_configured():
        raise AuthError("mail_unavailable")
    try:
        mail_queue().put_nowait((email, url, subject, body))
    except Full:
        raise AuthError("rate_limit") from None


def recover(email, password, clear_mfa=False):
    email, hashed = normalize_email(email), hash_password(password)
    with transaction(write=True) as db:
        account = db.execute("SELECT id FROM administrator_accounts WHERE email=? AND enabled=1 AND role='super_admin'", (email,)).fetchone()
        if not account:
            raise AuthError("missing_account")
        db.execute("UPDATE administrator_accounts SET password_hash=? WHERE id=?", (hashed, account["id"]))
        revoke(db, account["id"])
        if clear_mfa:
            admin_mfa.clear(db, account["id"])
            audit_security(db, account["id"], "mfa_recovered", clock())
        audit_security(db, account["id"], "password_changed", clock())
        db.execute("INSERT INTO audits VALUES (?,?,?,?)",
                   (secrets.token_hex(12), "administrator_recovery", account["id"], clock()))


def main():
    parser = argparse.ArgumentParser(description="Musical Tables administrator provisioning")
    parser.add_argument("action", choices=("bootstrap", "recover", "recover-mfa", "init-mfa-key"))
    args = parser.parse_args()
    if not sys.stdin.isatty():
        parser.exit(1, "Run this command in an interactive terminal.\n")
    try:
        if args.action == "init-mfa-key":
            admin_mfa.create_key(input("New private MFA key file path: ").strip())
            print("Owner-only MFA key created.")
            return
        if args.action == "recover-mfa" and input("Type RESET MFA to confirm local Super Admin recovery: ") != "RESET MFA":
            raise AuthError("confirmation_required")
        email = input("Administrator email: ")
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            password = getpass("New password (at least 12 characters): ")
            if password != getpass("Confirm password: "):
                raise AuthError("password_mismatch")
        migrate()
        if args.action == "bootstrap":
            bootstrap(email, password)
        else:
            recover(email, password, clear_mfa=args.action == "recover-mfa")
    except (AuthError, EOFError, GetPassWarning, OSError) as error:
        reason = str(error) if isinstance(error, AuthError) else type(error).__name__
        parser.exit(1, f"Administrator setup failed ({reason}).\n")
    print("Super Admin account is ready.")


if __name__ == "__main__":
    main()

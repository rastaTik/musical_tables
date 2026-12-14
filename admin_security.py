"""Self-service administrator security operations."""
import re

import admin_auth as auth
import admin_mfa as mfa
from database import transaction


def overview(db, token):
    actor = auth.require_session(db, token)
    account = actor["id"]
    stamp = auth.clock()
    enabled = bool(db.execute("SELECT 1 FROM administrator_mfa WHERE account_id=?", (account,)).fetchone())
    sessions = db.execute("SELECT session_ref,issued_at,last_seen,expires_at,remembered FROM administrator_sessions "
                          "WHERE account_id=? AND expires_at>? AND session_ref IS NOT NULL "
                          "AND (last_seen IS NULL OR last_seen>?) ORDER BY issued_at DESC",
                          (account, stamp, stamp-auth.idle_seconds())).fetchall()
    events = db.execute("SELECT event,created_at FROM administrator_security_events WHERE account_id=? "
                        "ORDER BY created_at DESC,id DESC LIMIT 20", (account,)).fetchall()
    pending = bool(pending_for(db, actor, stamp))
    codes = db.execute("SELECT COUNT(*) AS n FROM administrator_recovery_codes WHERE account_id=?", (account,)).fetchone()["n"]
    return actor, enabled, sessions, events, pending, codes


def pending_for(db, actor, timestamp):
    return db.execute("SELECT encrypted_seed FROM administrator_mfa_pending WHERE account_id=? AND session_ref=? AND expires_at>?",
                      (actor["id"], actor["session_ref"], timestamp)).fetchone()


def qr(token):
    with transaction() as db:
        actor = auth.require_session(db, token, recent=True)
        row = pending_for(db, actor, auth.clock())
        if not row:
            raise auth.AuthError("mfa_invalid")
        return mfa.qr_png(actor["id"], actor["email"], row["encrypted_seed"])


def reauthenticate(token, password, factor, ip):
    with transaction() as db:
        actor = auth.require_session(db, token)
        account = actor["id"]
        row = db.execute("SELECT * FROM administrator_accounts WHERE id=?", (account,)).fetchone()
    auth.charge("reauth", ip, account)
    auth.check_password(row, password)
    auth.charge("mfa", ip, account)
    try:
        with transaction(write=True) as db:
            actor = auth.require_session(db, token)
            current = db.execute("SELECT password_hash FROM administrator_accounts WHERE id=?", (account,)).fetchone()
            if current["password_hash"] != row["password_hash"]:
                raise auth.AuthError("invalid_login")
            stamp = auth.clock()
            verified = mfa.verify(db, account, factor, stamp)
            if verified:
                auth.revoke(db, account)
                auth.audit_security(db, account, verified, stamp)
            else:
                db.execute("DELETE FROM administrator_sessions WHERE token_hash=?", (auth.token_hash(token),))
                db.execute("DELETE FROM administrator_mfa_pending WHERE account_id=? AND session_ref=?",
                           (account, actor["session_ref"]))
            auth.audit_security(db, account, "reauthenticated", stamp)
            return auth.issue_session(db, account, actor["remembered"], stamp, actor["expires_at"]), actor["expires_at"] if actor["remembered"] else None
    except mfa.FactorError as error:
        auth.record_security(account, "mfa_failure")
        raise auth.AuthError(str(error)) from None


def change(token, action, data, ip):
    if action not in ("enroll", "activate", "disable", "codes", "password", "revoke", "revoke_others"):
        raise auth.AuthError("forbidden")
    with transaction() as db:
        actor = auth.require_session(db, token, recent=True)
        account = actor["id"]
    if action in ("activate", "disable", "codes"):
        auth.charge("mfa", ip, account)
    new_password = ""
    if action == "password":
        if data.get("password") != data.get("confirm"):
            raise auth.AuthError("password_mismatch")
        new_password = auth.hash_password(data.get("password", ""))
    try:
        with transaction(write=True) as db:
            actor = auth.require_session(db, token, recent=True)
            stamp = auth.clock()
            enabled = db.execute("SELECT 1 FROM administrator_mfa WHERE account_id=?", (account,)).fetchone()
            codes = []
            if action == "enroll":
                if enabled:
                    raise auth.AuthError("mfa_invalid")
                encrypted = mfa.encrypted_seed(account)
                db.execute("INSERT INTO administrator_mfa_pending VALUES (?,?,?,?) ON CONFLICT(account_id) DO UPDATE "
                           "SET session_ref=excluded.session_ref,encrypted_seed=excluded.encrypted_seed,expires_at=excluded.expires_at",
                           (account, actor["session_ref"], encrypted, stamp+600))
                return None, None, codes
            if action == "activate":
                stage = pending_for(db, actor, stamp)
                if enabled or not stage:
                    raise mfa.FactorError("mfa_invalid")
                seed = stage["encrypted_seed"]
                step = mfa.time_step(account, seed, data.get("factor", ""), stamp)
                db.execute("INSERT INTO administrator_mfa VALUES (?,?,?)", (account, seed, step))
                codes = mfa.recovery_codes(db, account)
                event = "mfa_enrolled"
            elif action in ("disable", "codes"):
                if not enabled:
                    raise mfa.FactorError("mfa_invalid")
                verified = mfa.verify(db, account, data.get("factor", ""), stamp)
                if verified:
                    auth.audit_security(db, account, verified, stamp)
                if action == "disable":
                    mfa.clear(db, account)
                    event = "mfa_disabled"
                else:
                    codes = mfa.recovery_codes(db, account)
                    event = "codes_regenerated"
            elif action == "password":
                db.execute("UPDATE administrator_accounts SET password_hash=? WHERE id=?", (new_password, account))
                event = "password_changed"
            else:
                if action == "revoke":
                    reference = data.get("session_ref", "")
                    if not re.fullmatch(r"[0-9a-f]{32}", reference) or reference == actor["session_ref"]:
                        raise auth.AuthError("forbidden")
                    changed = db.execute("DELETE FROM administrator_sessions WHERE account_id=? AND session_ref=?",
                                         (account, reference)).rowcount
                    if not changed:
                        raise auth.AuthError("forbidden")
                else:
                    db.execute("DELETE FROM administrator_sessions WHERE account_id=? AND token_hash<>?",
                               (account, auth.token_hash(token)))
                auth.audit_security(db, account, "session_revoked", stamp)
                return None, None, codes
            auth.revoke(db, account)
            auth.audit_security(db, account, event, stamp)
            fresh = auth.issue_session(db, account, actor["remembered"], stamp, actor["expires_at"])
            return fresh, actor["expires_at"] if actor["remembered"] else None, codes
    except mfa.FactorError as error:
        auth.record_security(account, "mfa_failure")
        raise auth.AuthError(str(error)) from None

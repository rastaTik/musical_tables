"""Browser-bound use of the existing booking retry records."""

from hashlib import sha256
import re
import secrets

from business import Rejected
from database import transaction
from portal_access import access

COOKIE = "mt_checkout"
COOKIE_AGE = 7 * 86400
ATTEMPT_AGE = 86400
BROWSER = re.compile(r"[A-Za-z0-9_-]{43}")
ATTEMPT = re.compile(r"[0-9a-f]{32}")
ORDER = re.compile(r"[0-9a-f]{24}")


def browser_hash(browser):
    if not BROWSER.fullmatch(browser):
        raise Rejected("checkout_attempt")
    return sha256(browser.encode()).hexdigest()


def key(browser, attempt):
    return sha256(f"checkout:{browser}:{attempt}".encode()).hexdigest()


def current(db, owner):
    return db.execute("SELECT * FROM booking_retries WHERE browser_hash=? AND active=1", (owner,)).fetchone()


def state(row, timestamp):
    if not row:
        return {"state": "none"}
    value = "expired" if timestamp >= row["expires"] else "completed" if row["request_hash"] else "pending"
    return {"attempt": row["attempt"], "state": value}


def begin(db, browser, owner, timestamp):
    attempt = secrets.token_hex(16)
    db.execute("INSERT INTO booking_retries (key_hash,request_hash,status,browser_hash,attempt,expires,active) "
               "VALUES (?,?,'pending',?,?,?,1)",
               (sha256(key(browser, attempt).encode()).hexdigest(), "", owner, attempt, timestamp + ATTEMPT_AGE))
    return {"attempt": attempt, "state": "pending"}


def control(action, browser, reference, timestamp):
    from operations import booking_result, verify_payment_date
    if action not in ("current", "prepare", "new", "recover", "recover_order", "status"):
        raise Rejected("invalid")
    issued = not BROWSER.fullmatch(browser) and action == "prepare"
    if issued:
        browser = secrets.token_urlsafe(32)
    if not BROWSER.fullmatch(browser):
        if action == "current":
            return {"state": "none"}, ""
        raise Rejected("checkout_attempt")
    owner = browser_hash(browser)
    with transaction(write=action in ("prepare", "new")) as db:
        if action in ("status", "recover_order"):
            if not ORDER.fullmatch(reference):
                raise Rejected("checkout_attempt")
            order = db.execute("SELECT o.* FROM orders o JOIN booking_retries r ON r.order_id=o.id "
                               "WHERE r.browser_hash=? AND r.order_id=? AND r.expires>? AND o.flow='boards'",
                               (owner, reference, timestamp)).fetchone()
            if not order or access(db, order["id"]) != (0, True):
                raise Rejected("checkout_attempt")
            if action == "recover_order":
                row = db.execute("SELECT * FROM booking_retries WHERE browser_hash=? AND order_id=? AND expires>?",
                                 (owner, reference, timestamp)).fetchone()
                return booking_result(db, row, key(browser, row["attempt"]), browser_scoped=True), ""
            value = "expired" if order["status"] == "held" and order["expires"] <= timestamp else order["status"]
            if value == "held":
                try:
                    verify_payment_date(db, order)
                except Rejected:
                    value = "unavailable"
            return {"status": value}, ""
        row = current(db, owner)
        result = state(row, timestamp)
        if action in ("prepare", "new"):
            if action == "new" and (not row or result["attempt"] != reference):
                raise Rejected("checkout_attempt")
            if action == "new":
                db.execute("UPDATE booking_retries SET active=0 WHERE key_hash=?", (row["key_hash"],))
            if action == "new" or not row:
                db.execute("DELETE FROM booking_retries WHERE expires<=?", (timestamp - COOKIE_AGE,))
                result = begin(db, browser, owner, timestamp)
        elif action == "recover":
            if result["state"] != "completed" or result["attempt"] != reference:
                raise Rejected("checkout_attempt")
            result.update(booking_result(db, row, key(browser, reference), browser_scoped=True))
    return result, browser if issued else ""

"""Approval and order provenance for the local-only restricted SMTP worker."""
from contextlib import contextmanager
from copy import deepcopy
from email import policy
from email.message import EmailMessage
from email.headerregistry import Address
from email.utils import formatdate
from hashlib import sha256
import os
import re
import secrets
import time

from business import APP_ENV, LOCALES, ROOT, Rejected
from customer_smtp import SmtpSettings, RetryPolicy
from database import transaction
import smtp_keychain

SETTINGS = "/admin/notifications/settings"
CHECKOUT = "/admin/notifications/test-checkout"
COOKIE = "mt_smtp_test_checkout"
SENDER = "legacy-sender@example.test"
def local_recipient():
    path = ROOT / "var" / "phase02-private" / "restricted-smtp-recipient"
    return path.read_text().strip() if path.is_file() else "recipient@example.test"


RECIPIENT = local_recipient()
KIND_FLAGS = ("received", "deposit")
TEST_CONTACTS = {"email": RECIPIENT, "name": "Musical Tables TEST", "phone": "213-555-0100",
                 "address": "100 Test Street, Los Angeles, CA 90012", "notes": ""}
_keychain_health = "unchecked"


class Suppressed(Exception):
    """Approval expired, was disabled, or does not cover this message."""


def available():
    import stripe_test
    return (APP_ENV == "development" and os.getenv("CUSTOMER_MAIL_LOCAL_CAPTURE_ONLY") != "1"
            and os.getenv("PORT", "8000") == "8000"
            and stripe_test.BASE_URL == "http://127.0.0.1:8000"
            and not (stripe_test.SECRET or stripe_test.SIGNING_SECRET))


def settings(db):
    return db.execute("SELECT * FROM local_smtp_settings WHERE id=1").fetchone()


def update(db, enabled, received, deposit, approved, actor, timestamp):
    old = settings(db)
    if (enabled, received, deposit) == (old["enabled"], old["received"], old["deposit"]):
        return
    if enabled and (not available() or not approved or not (received or deposit)):
        raise Rejected("smtp_approval")
    db.execute("UPDATE local_smtp_settings SET enabled=?,received=?,deposit=?,approval=?,changed=? WHERE id=1",
               (enabled, received, deposit, secrets.token_hex(16) if enabled else "", timestamp))
    db.execute("INSERT INTO audits VALUES (?,?,?,?)", (secrets.token_hex(12), "/admin/notifications/settings", actor, timestamp))


def active(cfg):
    return available() and cfg["enabled"] == 1 and bool(cfg["approval"]) and (
        cfg["recipient"], cfg["sender_email"], cfg["sender_name"]) == (RECIPIENT, SENDER, "Musical Tables")


def issue(db, timestamp):
    cfg = settings(db)
    if not active(cfg):
        raise Rejected("smtp_approval")
    db.execute("DELETE FROM local_smtp_checkout_tokens WHERE expires<=? OR approval<>?", (timestamp, cfg["approval"]))
    token = secrets.token_urlsafe(32)
    db.execute("INSERT INTO local_smtp_checkout_tokens VALUES (?,?,?)", (digest(token), cfg["approval"], timestamp + 1200))
    return token


def digest(token):
    return sha256(token.encode("ascii")).hexdigest()


def mark_checkout(db, token, order_id, contacts, flow, method, timestamp):
    if (not re.fullmatch(r"[A-Za-z0-9_-]{43}", token) or flow != "boards" or method != "online"
            or any(contacts[key] != TEST_CONTACTS[key] for key in ("email", "name", "phone"))
            or contacts["address"] not in (TEST_CONTACTS["address"], "90012")
            or contacts["notes"] not in ("", "Automatic SMTP TEST")):
        raise Rejected("smtp_test_checkout")
    cfg = settings(db)
    if not active(cfg):
        raise Rejected("smtp_test_checkout")
    consumed = db.execute("DELETE FROM local_smtp_checkout_tokens WHERE token_hash=? AND approval=? AND expires>?",
                          (digest(token), cfg["approval"], timestamp))
    if consumed.rowcount != 1:
        raise Rejected("smtp_test_checkout")
    db.execute("INSERT INTO local_smtp_orders VALUES (?,?)", (order_id, cfg["approval"]))


def eligible(db, job, mode):
    cfg = settings(db)
    kind = job["kind"]
    if (not active(cfg) or kind not in KIND_FLAGS or not cfg[kind] or job["resend_of"]
            or job["recipient"] != RECIPIENT or job["created"] < cfg["changed"]):
        return False
    order = db.execute("SELECT approval FROM local_smtp_orders WHERE order_id=?", (job["order_id"],)).fetchone()
    if not order or order["approval"] != cfg["approval"]:
        return False
    if kind == "received":
        return True
    return bool(mode == "attachment" and db.execute(
        "SELECT 1 FROM invoices i JOIN financial_entries f ON f.order_id=i.order_id "
        "WHERE i.id=? AND i.order_id=? AND i.kind='preliminary' AND i.number LIKE ? "
        "AND f.provider='mock' AND f.kind='payment' AND f.purpose='deposit'",
        (job["invoice_id"], job["order_id"], "MT-TEST-%")).fetchone())


def external_message(original, identifier):
    message = deepcopy(original)
    for header in ("From", "Sender", "Reply-To", "Message-ID"):
        del message[header]
    message["From"] = Address(display_name="Musical Tables", addr_spec=SENDER)
    message["Message-ID"] = f"<{identifier}@mail.ru>"
    return message


def check_envelope(message):
    if (len(message.get_all("From", [])) != 1 or len(message.get_all("To", [])) != 1
            or any(name.lower().startswith("resent-") for name in message.keys())):
        raise Suppressed()
    from_addresses = [address.addr_spec for address in message["From"].addresses]
    to_addresses = [address.addr_spec for address in message["To"].addresses]
    if (from_addresses != [SENDER] or to_addresses != [RECIPIENT] or
            any(name in message for name in ("Cc", "Bcc", "Sender", "Reply-To"))
            or not str(message["Subject"]).startswith("[TEST] ")):
        raise Suppressed()


def read_credential():
    global _keychain_health
    try:
        password = smtp_keychain.credential()
    except smtp_keychain.KeychainError as error:
        _keychain_health = "missing" if error.args == ("missing",) else "unavailable"
        return None
    except (OSError, ValueError):
        _keychain_health = "unavailable"
        return None
    _keychain_health = "ready"
    return password


def credential_status():
    return _keychain_health


def smtp_settings(password):
    return SmtpSettings("smtp.mail.ru", 465, "tls", 8, SENDER, "Musical Tables", "", SENDER, password, RetryPolicy())


@contextmanager
def final_guard(job, mode, message):
    check_envelope(message)
    # Serialize the final authorization and SMTP DATA submission with settings changes.
    with transaction(write=True) as db:
        row = db.execute("SELECT * FROM notification_jobs WHERE id=? AND claim=? AND dispatching=1",
                         (job["id"], job["claim"])).fetchone()
        if not row or not eligible(db, row, mode):
            raise Suppressed()
        yield


def queue_test(db, identifier, locale, approved, timestamp):
    cfg = settings(db)
    if not active(cfg) or not approved or locale not in LOCALES or not re.fullmatch(r"[a-f0-9]{32}", identifier):
        raise Rejected("smtp_approval")
    db.execute("INSERT INTO local_smtp_tests VALUES (?,?,?,'queued',?,'') ON CONFLICT(id) DO NOTHING",
               (identifier, cfg["approval"], locale, timestamp))


def run_test():
    from notifications import smtp_deliver, Retry, Permanent, Uncertain
    with transaction(write=True) as db:
        db.execute("UPDATE local_smtp_tests SET status='uncertain',failure='smtp_outcome_unknown' "
                   "WHERE status='sending' AND created<?", (int(time.time()) - 180,))
        job = db.execute("SELECT * FROM local_smtp_tests WHERE status='queued' ORDER BY created,id LIMIT 1").fetchone()
        if not job:
            return False
        cfg = settings(db)
        if not active(cfg) or cfg["approval"] != job["approval"]:
            db.execute("UPDATE local_smtp_tests SET status='cancelled' WHERE id=?", (job["id"],))
            return True
        db.execute("UPDATE local_smtp_tests SET status='sending',created=? WHERE id=?",
                   (int(time.time()), job["id"]))
    labels = ("Փորձնական նամակ", "Test email", "Проверочное письмо")
    label = labels[LOCALES.index(job["locale"])]
    message = EmailMessage(policy=policy.SMTP)
    message["From"] = Address(display_name="Musical Tables", addr_spec=SENDER)
    message["To"] = RECIPIENT
    message["Subject"] = "[TEST] " + label + " · Musical Tables"
    message["Date"] = formatdate(usegmt=True)
    message["Message-ID"] = f"<{job['id']}@mail.ru>"
    message.set_content("[TEST] " + label + " · Musical Tables")

    @contextmanager
    def guard():
        check_envelope(message)
        with transaction(write=True) as db:
            cfg = settings(db)
            current = db.execute("SELECT status FROM local_smtp_tests WHERE id=?", (job["id"],)).fetchone()
            if not current or current["status"] != "sending" or not active(cfg) or cfg["approval"] != job["approval"]:
                raise Suppressed()
            yield

    status, failure = "sent", ""
    try:
        password = read_credential()
        if not password:
            raise Retry("keychain_unavailable")
        smtp_deliver(message, smtp_settings(password), guard=guard, recipient=RECIPIENT)
    except Suppressed:
        status = "cancelled"
    except (Retry, Permanent, Uncertain) as error:
        status, failure = ("uncertain" if isinstance(error, Uncertain) else "failed"), str(error)
    with transaction(write=True) as db:
        db.execute("UPDATE local_smtp_tests SET status=?,failure=? WHERE id=? AND status='sending'",
                   (status, failure, job["id"]))
    return True

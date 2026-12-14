"""Transactional outbox with a durable local mailbox and conservative SMTP recovery."""

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import smtplib
import ssl
import threading
import time
from contextlib import nullcontext
from email import policy
from email.utils import formatdate
from email.message import EmailMessage
from email.headerregistry import Address
from html import escape

from booking_calendar import order_services
from business import BETA, DEVELOPMENT, LOCALES, Rejected
from database import transaction
import observability
import customer_smtp
import restricted_smtp
from customer_smtp import valid_recipient
from mail_transport import connect
from notification_templates import ATTACHMENT_TEXT, BALANCE_URL, COPY, INVOICE_URL, MESSAGES, ORDER_URL, content

LEASE = 180
FULFILLMENT = ("preparing", "ready", "out_for_delivery", "setting_up", "delivered", "completed")


def delivery_scope():
    return "development" if DEVELOPMENT else "production"


def retry_policy():
    try:
        return customer_smtp.retry_policy(os.environ)
    except ValueError:
        return customer_smtp.RetryPolicy()


def invoice_kind(db, row, snapshot):
    if row["kind"] == "preliminary":
        return "deposit"
    if row["kind"] == "correction":
        return "refund"
    if snapshot["event"] == "order_confirmed":
        if row["kind"] == "paid":
            return "paid"
        sibling = db.execute("SELECT 1 FROM invoices WHERE event_id=? AND kind='paid'", (row["event_id"],)).fetchone()
        return None if sibling else "confirmed"
    if snapshot["event"] == "order_price_revised":
        return "updated"
    return "paid" if row["kind"] == "paid" else "updated"


def capture(db, order_id, event_id, event, timestamp, data):
    from reconciliation import finances, get_order

    invoice = None
    if event == "invoice_generated":
        invoice = db.execute("SELECT * FROM invoices WHERE id=? AND order_id=? AND version=? AND status='ready'",
                             (data.get("invoice_id"), order_id, data.get("version"))).fetchone()
        if not invoice or invoice["locale"] != data.get("language"):
            return
        snapshot = json.loads(invoice["snapshot"])
        kind = invoice_kind(db, invoice, snapshot)
    elif event in ("order_created", "order_cancelled", "order_status_changed"):
        if event == "order_status_changed" and data.get("status") not in FULFILLMENT:
            return
        kind = {"order_created": "received", "order_cancelled": "cancelled"}.get(event, data.get("status"))
        order = get_order(db, order_id)
        financial = finances(db, order, timestamp)
        stored = json.loads(order["snapshot"])
        snapshot = {**{key: financial[key] for key in ("total", "received", "refunds", "outstanding", "payment", "booking")},
                    "order": order_id, "locale": order["locale"], "event_date": order["event_date"], "method": order["method"],
                    "services": order_services(order), "customer": stored["contacts"], "items": stored["items"],
                    "order_status": order["status"], "currency": order["currency"]}
    else:
        return
    if not kind:
        return
    if kind == "paid":
        snapshot["payment"] = "paid_in_full"
    recipient = snapshot["customer"].get("email", "")
    locale = snapshot["locale"] if snapshot["locale"] in LOCALES else "en"
    subject, plain, html = content(kind, locale, snapshot, invoice["number"] if invoice else "", DEVELOPMENT,
                                   os.getenv("INVOICE_BUSINESS_CONTACT", "")[:800])
    body = json.dumps({"plain": plain, "html": html}, ensure_ascii=False)
    valid = valid_recipient(recipient)
    db.execute("INSERT INTO notification_jobs (id,event_id,order_id,invoice_id,invoice_version,kind,recipient,locale,subject,"
               "snapshot,idempotency_key,status,attempts,max_attempts,next_retry,created,failure,delivery_scope) "
               "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,0,?,?,?,?,?) ON CONFLICT(idempotency_key) DO NOTHING",
               (secrets.token_hex(16), event_id, order_id, invoice["id"] if invoice else None, invoice["version"] if invoice else None,
                kind, recipient, locale, subject, body, event_id + ":" + kind, "pending" if valid else "failed",
                retry_policy().attempts, timestamp, timestamp, None if valid else "invalid_recipient", delivery_scope()))


def base_url():
    try:
        return os.environ["PUBLIC_URL"] if BETA else customer_smtp.configured_origin(DEVELOPMENT, os.environ)
    except ValueError:
        raise Retry("configuration") from None


def order_url(db, order, locale):
    base = base_url()
    if DEVELOPMENT:
        row = db.execute("SELECT signing_key FROM notification_local_settings WHERE id=1").fetchone()
        if row:
            secret = row["signing_key"]
        else:
            secret = secrets.token_hex(32)
            db.execute("INSERT INTO notification_local_settings VALUES (1,?)", (secret,))
    else:
        secret = os.getenv("CUSTOMER_LINK_SECRET", "")
        if len(secret) < 32:
            raise Retry("configuration")
    from portal_access import access
    generation, enabled = access(db, order)
    if not enabled:
        raise Retry("access_revoked")
    scope = "customer-mail:" + order + (f":{generation}" if generation else "")
    digest = hmac.digest(secret.encode(), scope.encode(), "sha256")
    token = base64.urlsafe_b64encode(digest).decode().rstrip("=")
    db.execute("INSERT INTO notification_grants VALUES (?,?,?) ON CONFLICT(token_hash) DO NOTHING",
               (hashlib.sha256(token.encode()).hexdigest(), order, generation))
    return f"{base}/{locale}/order/{token}"


class Retry(Exception):
    pass


class Permanent(Exception):
    pass


class Uncertain(Exception):
    pass


class Obsolete(Exception):
    pass


def prepare(db, job):
    from reconciliation import finances, get_order
    from payment_admin import tr
    import stripe_test

    if not valid_recipient(job["recipient"]):
        raise Permanent("invalid_recipient")
    order = get_order(db, job["order_id"])
    state = finances(db, order, int(time.time()))
    if job["kind"] == "paid" and (state["outstanding"] != 0 or state["payment"] == "requires_review"
                                  or order["status"] == "cancelled"):
        raise Obsolete("payment_changed")
    attachment, filename, uri = None, None, ""
    mode = "none"
    if job["invoice_id"]:
        row = db.execute("SELECT invoices.*,pdf FROM invoices JOIN invoice_documents ON invoices.id=invoice_id "
                         "WHERE invoices.id=? AND order_id=? AND version=? AND locale=? AND status='ready'",
                         (job["invoice_id"], job["order_id"], job["invoice_version"], job["locale"])).fetchone()
        if not row:
            raise Retry("missing_pdf")
        pdf = bytes(row["pdf"])
        if not pdf.startswith(b"%PDF-") or hashlib.sha256(pdf).hexdigest() != row["checksum"]:
            raise Retry("invalid_pdf")
        filename = "Musical-Tables-" + row["number"] + ".pdf"
        limit = max(0, int(os.getenv("CUSTOMER_PDF_MAX_BYTES", "4000000")))
        # Account for MIME encoding overhead before deciding whether to attach.
        mode = "attachment" if len(pdf) * 14 <= limit * 10 else "link"
        if mode == "attachment":
            attachment = pdf
        uri = "/invoices/" + row["id"] + ".pdf"
    link = order_url(db, job["order_id"], job["locale"])
    snapshot = json.loads(job["snapshot"])
    idx = LOCALES.index(job["locale"])
    localized_attach = COPY["attached"][idx] if mode == "attachment" else ""
    balance_available = (
        DEVELOPMENT and stripe_test.configuration_valid() and order["method"] == "online"
        and order["status"] in ("confirmed", *FULFILLMENT)
        and state["outstanding"] > 0 and state["net_deposit"] >= state["deposit"]
        and state["payment"] != "requires_review"
    )
    balance = link + "#balance-payment"
    payment_label = tr(job["locale"], "pay_balance")
    plain = (snapshot["plain"].replace(ORDER_URL, link).replace(INVOICE_URL, link + uri)
             .replace(ATTACHMENT_TEXT, localized_attach)
             .replace("[MT::BALANCE_TEXT]", f"{payment_label} — {balance}" if balance_available else ""))
    html = (snapshot["html"].replace(ORDER_URL, escape(link, quote=True)).replace(INVOICE_URL, escape(link + uri, quote=True))
            .replace(ATTACHMENT_TEXT, escape(localized_attach))
            .replace("[MT::BALANCE_HTML]", f'<p><a href="{escape(balance, quote=True)}">{escape(payment_label)}</a></p>' if balance_available else ""))
    message = EmailMessage(policy=policy.SMTP)
    beta_mail = None
    if BETA:
        from customer_beta import mail_settings
        beta_mail = mail_settings()
    sender = (beta_mail[0].sender if beta_mail else
              "mailbox@example.test" if DEVELOPMENT else os.getenv("CUSTOMER_SMTP_FROM", ""))
    if not valid_recipient(sender):
        raise Retry("configuration")
    message["From"] = Address(display_name="Musical Tables" if DEVELOPMENT else os.getenv("CUSTOMER_SMTP_NAME", "Musical Tables"), addr_spec=sender)
    message["To"] = job["recipient"]
    message["Subject"] = ("[BETA] " if BETA else "") + job["subject"]
    message["Date"] = formatdate(usegmt=True)
    previous_id = job["provider_reference"]
    message["Message-ID"] = (previous_id if previous_id and previous_id.startswith(f'<{job["id"]}@')
                             else f'<{job["id"]}@{sender.rsplit("@", 1)[1]}>')
    reply = "" if DEVELOPMENT else os.getenv("CUSTOMER_SMTP_REPLY_TO", "")
    if reply:
        if not valid_recipient(reply):
            raise Retry("configuration")
        message["Reply-To"] = reply
    message.set_content(plain)
    message.add_alternative(html, subtype="html")
    if attachment:
        message.add_attachment(attachment, maintype="application", subtype="pdf", filename=filename)
    return message, mode


def smtp_deliver(message, settings=None, *, guard=nullcontext, recipient=None):
    settings = settings or customer_smtp.approved_settings(DEVELOPMENT)
    if not settings:
        raise Retry("configuration")
    try:
        with connect(settings.host, settings.mode, settings.port, settings.timeout,
                     settings.username, settings.password) as connection:
            try:
                with guard():
                    refused = (connection.send_message(message, from_addr=settings.sender, to_addrs=[recipient])
                               if recipient else connection.send_message(message))
                    if refused:
                        raise Permanent("smtp_rejected")
            except smtplib.SMTPRecipientsRefused as error:
                code = next(iter(error.recipients.values()))[0]
                raise smtp_rejection(code) from None
            except (smtplib.SMTPDataError, smtplib.SMTPSenderRefused) as error:
                raise smtp_rejection(error.smtp_code) from None
            except (OSError, smtplib.SMTPException):
                raise Uncertain("smtp_outcome_unknown") from None
    except ssl.SSLCertVerificationError:
        raise Permanent("smtp_tls_verification") from None
    except (KeyError, ValueError):
        raise Retry("configuration") from None
    except smtplib.SMTPAuthenticationError as error:
        if 400 <= error.smtp_code < 500:
            raise Retry("smtp_temporary") from None
        raise Permanent("smtp_auth_rejected") from None
    except smtplib.SMTPNotSupportedError:
        raise Permanent("smtp_security_unavailable") from None
    except (OSError, smtplib.SMTPException):
        raise Retry("smtp_connection") from None


def smtp_rejection(code):
    return Retry("smtp_temporary") if 400 <= code < 500 else Permanent("smtp_rejected")


def claim_job(timestamp):
    claim = secrets.token_hex(16)
    with transaction(write=True) as db:
        stale = db.execute("SELECT id,claim,dispatching,attempts,max_attempts FROM notification_jobs "
                           "WHERE delivery_scope=? AND status='processing' AND lease_until<=?", (delivery_scope(), timestamp)).fetchall()
        for row in stale:
            status = "uncertain" if row["dispatching"] else "retry" if row["attempts"] < row["max_attempts"] else "failed"
            failure = "smtp_outcome_unknown" if row["dispatching"] else "abandoned"
            finish(db, row["id"], row["claim"], timestamp, status, failure)
        row = db.execute("SELECT * FROM notification_jobs WHERE delivery_scope=? AND status IN ('pending','retry') AND next_retry<=? "
                         "ORDER BY next_retry,created,CASE WHEN kind='received' THEN 0 ELSE 1 END,invoice_version,id LIMIT 1", (delivery_scope(), timestamp)).fetchone()
        if not row:
            return None
        job = dict(row)
        job.update(claim=claim, attempts=row["attempts"] + 1)
        db.execute("UPDATE notification_jobs SET status='processing',attempts=attempts+1,last_attempt=?,"
                   "claim=?,lease_until=?,dispatching=0 WHERE id=?", (timestamp, claim, timestamp + LEASE, row["id"]))
        db.execute("INSERT INTO notification_attempts (id,job_id,started,outcome) VALUES (?,?,?,'processing')", (claim, row["id"], timestamp))
    return job


def finish(db, job_id, claim, timestamp, status, failure=None, reference=None, mode=None, backoff=0):
    changed = db.execute("UPDATE notification_jobs SET status=?,failure=?,claim=NULL,lease_until=NULL,dispatching=0,next_retry=?,"
                         "sent=?,provider_reference=COALESCE(?,provider_reference),attachment_mode=COALESCE(?,attachment_mode) WHERE id=? AND claim=?",
                         (status, failure, timestamp + backoff, timestamp if status == "sent" else None,
                          reference, mode, job_id, claim))
    if changed.rowcount:
        db.execute("UPDATE notification_attempts SET finished=?,outcome=?,failure=? WHERE id=?", (timestamp, status, failure, claim))
    return bool(changed.rowcount)


def process_next(timestamp=None):
    if not DEVELOPMENT and customer_smtp.approved_settings(False) is None:
        return False
    clock = lambda: int(time.time()) if timestamp is None else timestamp
    job = claim_job(clock())
    if not job:
        return False
    job_id, claim = job["id"], job["claim"]
    try:
        if DEVELOPMENT and job["simulate_failure"]:
            with transaction(write=True) as db:
                db.execute("UPDATE notification_jobs SET simulate_failure=0 WHERE id=? AND claim=?", (job_id, claim))
            raise Retry("simulated_failure")
        with transaction(write=True) as db:
            message, mode = prepare(db, job)
            db.execute("UPDATE notification_attempts SET plain=?,html=? WHERE id=?",
                       (message.get_body(preferencelist=("plain",)).get_content(),
                        message.get_body(preferencelist=("html",)).get_content(), claim))
            restricted = DEVELOPMENT and restricted_smtp.eligible(db, job, mode)
            beta_mail = None
            if BETA:
                from customer_beta import mail_settings
                beta_mail = mail_settings()
                if beta_mail and job["recipient"].lower() not in beta_mail[1]:
                    raise Permanent("beta_recipient_not_approved")
            if DEVELOPMENT and not restricted and not beta_mail:
                capture_local(db, job_id, claim, clock(), message, mode)
                return True
            outgoing = restricted_smtp.external_message(message, job_id) if restricted else message
            changed = db.execute("UPDATE notification_jobs SET dispatching=1,lease_until=?,provider_reference=?,attachment_mode=? "
                                 "WHERE id=? AND claim=?", (clock() + LEASE, str(outgoing["Message-ID"]), mode, job_id, claim))
            if not changed.rowcount:
                return True
        if restricted:
            password = restricted_smtp.read_credential()
            if not password:
                raise Retry("keychain_unavailable")
            smtp_deliver(outgoing, restricted_smtp.smtp_settings(password),
                         guard=lambda: restricted_smtp.final_guard(job, mode, outgoing),
                         recipient=restricted_smtp.RECIPIENT)
        else:
            if beta_mail:
                smtp_deliver(message, beta_mail[0])
            else:
                smtp_deliver(message)
    except restricted_smtp.Suppressed:
        with transaction(write=True) as db:
            capture_local(db, job_id, claim, clock(), message, mode)
        return True
    except (Retry, Permanent, Uncertain, Obsolete) as error:
        status = ("uncertain" if isinstance(error, Uncertain) else "cancelled" if isinstance(error, Obsolete)
                  else "retry" if isinstance(error, Retry) and job["attempts"] < job["max_attempts"] else "failed")
        if status in ("uncertain", "retry", "failed"):
            observability.event("notification", "warning" if status == "retry" else "error",
                                "job_" + status, job_id=job_id)
        with transaction(write=True) as db:
            finish(db, job_id, claim, clock(), status, str(error), backoff=retry_policy().delay(job["attempts"]) if status == "retry" else 0)
        return True
    except (ValueError, TypeError):
        with transaction(write=True) as db:
            finish(db, job_id, claim, clock(), "failed", "configuration")
        return True
    with transaction(write=True) as db:
        finish(db, job_id, claim, clock(), "sent", reference=str(outgoing["Message-ID"]), mode=mode)
    return True


def capture_local(db, job_id, claim, timestamp, message, mode):
    if finish(db, job_id, claim, timestamp, "sent", reference="local_capture", mode=mode):
        db.execute("INSERT INTO notification_messages VALUES (?,?)", (job_id, message.as_bytes()))


def run(stop):
    observability.event("notification", "info", "worker_started")
    try:
        next_probe = 0
        while not stop.is_set():
            observability.pulse("notification")
            try:
                if DEVELOPMENT and restricted_smtp.available():
                    if time.monotonic() >= next_probe:
                        restricted_smtp.read_credential()
                        next_probe = time.monotonic() + 15
                    if restricted_smtp.run_test():
                        continue
                if process_next():
                    continue
            except Exception as error:
                observability.event("notification", "error", "worker_failure", error=observability.error_category(error))
            stop.wait(1)
    finally:
        observability.pulse("notification", False)
        observability.event("notification", "info", "worker_stopped")


def start_worker():
    stop = threading.Event()
    thread = threading.Thread(target=run, args=(stop,), daemon=True)
    thread.start()
    return stop, thread


def admin_action(db, row, action, actor, reason, timestamp):
    if row["delivery_scope"] != delivery_scope() or not 1 <= len(reason) <= 500 or action not in ("retry", "resend", "accepted", "not_accepted", "cancel", "simulate"):
        raise Rejected("notification")
    recent = db.execute("SELECT COUNT(*) AS count FROM notification_jobs WHERE order_id=? AND resend_of IS NOT NULL AND created>=?",
                        (row["order_id"], timestamp - 3600)).fetchone()["count"]
    target = row["id"]
    old = row["status"]
    if action == "resend" and old == "sent" and recent < 3:
        target = secrets.token_hex(16)
        db.execute("INSERT INTO notification_jobs (id,event_id,order_id,invoice_id,invoice_version,kind,recipient,locale,subject,"
                   "snapshot,idempotency_key,resend_of,status,attempts,max_attempts,next_retry,created,delivery_scope) "
                   "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,'pending',0,?,?,?,?)",
                   (target, *[row[key] for key in ("event_id", "order_id", "invoice_id", "invoice_version", "kind", "recipient",
                                                  "locale", "subject", "snapshot")],
                    "resend:" + target, row["id"], retry_policy().attempts, timestamp, timestamp, delivery_scope()))
    elif action in ("retry", "not_accepted") and (old == "uncertain" if action == "not_accepted" else old in ("failed", "retry")) and valid_recipient(row["recipient"]):
        if old == "retry":
            db.execute("UPDATE notification_jobs SET status='pending',next_retry=? WHERE id=?", (timestamp, target))
        else:
            db.execute("UPDATE notification_jobs SET status='pending',next_retry=?,max_attempts=attempts+? WHERE id=?",
                       (timestamp, retry_policy().attempts, target))
    elif action == "accepted" and old == "uncertain":
        db.execute("UPDATE notification_jobs SET status='sent',sent=?,provider_reference=COALESCE(provider_reference,'operator_verified') WHERE id=?",
                   (timestamp, target))
    elif action == "simulate" and DEVELOPMENT and old in ("pending", "retry"):
        db.execute("UPDATE notification_jobs SET simulate_failure=1 WHERE id=?", (target,))
    elif action == "cancel" and old in ("pending", "retry", "failed", "uncertain"):
        db.execute("UPDATE notification_jobs SET status='cancelled' WHERE id=?", (target,))
    else:
        raise Rejected("notification")
    db.execute("INSERT INTO audits VALUES (?,?,?,?)", (secrets.token_hex(12), "notification_" + action,
               json.dumps({"actor": actor, "source": row["id"], "target": target, "previous": old, "reason": reason}), timestamp))
    return target


if __name__ == "__main__":
    import argparse
    from database import migrate

    parser = argparse.ArgumentParser(description="Run the local customer notification worker")
    parser.add_argument("--once", action="store_true", help="Process due jobs and exit")
    options = parser.parse_args()
    if not DEVELOPMENT:
        raise SystemExit("The standalone worker is enabled for local development only.")
    migrate()
    if options.once:
        while process_next():
            pass
    else:
        try:
            run(threading.Event())
        except KeyboardInterrupt:
            pass

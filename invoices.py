"""Capture invoice facts in the business transaction and render after commit."""

import base64
import hashlib
import hmac
import json
import re
import os
import secrets
import threading
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from booking_calendar import order_services
from business import DEVELOPMENT
from database import transaction
import observability

CONFIRMED = ("confirmed", "preparing", "ready", "out_for_delivery", "setting_up", "delivered", "completed")
TRIGGERS = ("deposit_verified", "order_confirmed", "order_price_revised",
            "balance_payment_verified", "order_fully_paid", "refund_confirmed")


@lru_cache(maxsize=4)
def approved_logo(path):
    try:
        with Path(path).open("rb") as file:
            data = file.read(2_000_001)
        if len(data) <= 2_000_000:
            return base64.b64encode(data).decode("ascii")
    except OSError:
        observability.event("invoice", "warning", "worker_failure", error="unexpected")
    return ""


def origin():
    value = os.getenv("INVOICE_PUBLIC_URL", "").rstrip("/")
    try:
        parsed = urlsplit(value)
        host = parsed.hostname
        if (parsed.scheme == "https" and host and "." in host and not host.endswith((".local", ".localhost"))
            and re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", host) and not any(ch.isspace() for ch in value)
            and not (parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment)
            and len(os.getenv("INVOICE_LINK_SECRET", "")) >= 32):
            return value
    except ValueError:
        pass
    return ""


def capture(db, order_id, event_id, event, timestamp, data):
    if event not in TRIGGERS:
        return
    from reconciliation import finances, get_order

    order = get_order(db, order_id)
    state = finances(db, order, timestamp)
    confirmed = order["status"] in CONFIRMED
    clear = state["payment"] != "requires_review" and state["outstanding"] >= 0
    fully_paid = clear and state["outstanding"] == 0
    kinds = ()
    if event == "deposit_verified" and data.get("purpose") == "deposit" and clear and order["status"] == "awaiting_confirmation":
        kinds = ("preliminary",)
    elif event == "order_confirmed" and clear:
        kinds = ("final", "paid") if fully_paid else ("final",)
    elif event == "order_fully_paid" and confirmed and fully_paid:
        kinds = ("paid",)
    elif event == "order_price_revised" and confirmed and clear:
        kinds = ("paid",) if fully_paid else ("final",)
    elif event in ("balance_payment_verified", "deposit_verified") and confirmed and clear and not fully_paid:
        kinds = ("final",)
    elif event == "refund_confirmed":
        kinds = ("correction",)
    if not kinds:
        return
    stored = json.loads(order["snapshot"])
    logo = os.getenv("INVOICE_LOGO_PATH", "")
    snapshot = {
        "order": order_id, "locale": order["locale"], "event_date": order["event_date"],
        "services": order_services(order), "guests": stored["guests"], "customer": {
            key: stored["contacts"].get(key, "") for key in ("name", "email", "phone", "address")
        }, "items": stored["items"], "order_status": order["status"], "method": order["method"],
        "currency": order["currency"], "estimate": order["total"], "initial_deposit": order["deposit"],
        "breakdown": stored.get("totals"), "test": DEVELOPMENT, "origin": origin(),
        "business_contact": os.getenv("INVOICE_BUSINESS_CONTACT", "")[:800],
        "logo": approved_logo(logo) if logo else "", "revision": state["revision"],
        "reason": data.get("reason", ""), "event": event,
        **{key: state[key] for key in ("total", "received", "deposits", "refunds", "outstanding", "payment", "booking")},
    }
    if event == "refund_confirmed":
        refund = db.execute("SELECT amount,currency FROM financial_entries WHERE id=? AND kind='refund'",
                            (data.get("entry"),)).fetchone()
        if refund:
            snapshot["refund_entry"] = dict(refund)
    version = db.execute("SELECT COALESCE(MAX(version),0) AS latest FROM invoices WHERE order_id=?", (order_id,)).fetchone()["latest"]
    for kind in kinds:
        if db.execute("SELECT 1 FROM invoices WHERE event_id=? AND kind=?", (event_id, kind)).fetchone():
            continue
        version += 1
        invoice_id = secrets.token_hex(16)
        number = f"MT-{'TEST-' if DEVELOPMENT else ''}{order_id.upper()}-V{version:03}"
        db.execute("INSERT INTO invoices (id,number,order_id,kind,version,revision,event_id,locale,snapshot,payment_status,status,created) "
                   "VALUES (?,?,?,?,?,?,?,?,?,?,'queued',?)",
                   (invoice_id, number, order_id, kind, version, state["revision"], event_id, order["locale"],
                    json.dumps(snapshot, ensure_ascii=False), "paid_in_full" if kind == "paid" else state["payment"], timestamp))


def grant(row, snapshot):
    secret = os.getenv("INVOICE_LINK_SECRET", "")
    if not snapshot["origin"] or len(secret) < 32:
        return "", ""
    digest = hmac.digest(secret.encode(), ("invoice-receipt:" + row["id"]).encode(), "sha256")
    token = base64.urlsafe_b64encode(digest).decode().rstrip("=")
    return f"{snapshot['origin']}/{row['locale']}/order/{token}", hashlib.sha256(token.encode()).hexdigest()


def render_next():
    from operations import now
    from reconciliation import emit

    timestamp, claim = now(), secrets.token_hex(16)
    with transaction(write=True) as db:
        row = db.execute("SELECT * FROM invoices WHERE status='queued' OR (status='rendering' AND lease_until<=?) "
                         "ORDER BY created,version,id LIMIT 1", (timestamp,)).fetchone()
        if not row:
            return False
        row = dict(row)
        db.execute("UPDATE invoices SET status='rendering',claim=?,lease_until=?,failure=NULL WHERE id=?",
                   (claim, timestamp + 180, row["id"]))
    try:
        from invoice_pdf import render

        snapshot = json.loads(row["snapshot"])
        from portal_access import access
        with transaction() as db:
            generation, enabled = access(db, row["order_id"])
        link, token_hash = grant(row, snapshot) if enabled else ("", "")
        pdf = render(row, snapshot, link)
    except Exception as error:
        observability.event("invoice", "error", "job_failed", job_id=row["id"], error=observability.error_category(error))
        with transaction(write=True) as db:
            db.execute("UPDATE invoices SET status='failed',failure=?,claim=NULL,lease_until=NULL WHERE id=? AND claim=?",
                       (type(error).__name__, row["id"], claim))
        return True
    with transaction(write=True) as db:
        changed = db.execute("UPDATE invoices SET status='ready',generated=?,checksum=?,claim=NULL,lease_until=NULL "
                             "WHERE id=? AND claim=?", (now(), hashlib.sha256(pdf).hexdigest(), row["id"], claim))
        if changed.rowcount:
            db.execute("INSERT INTO invoice_documents VALUES (?,?)", (row["id"], pdf))
            if token_hash:
                db.execute("INSERT INTO invoice_receipt_grants VALUES (?,?,?)", (row["id"], token_hash, generation))
            emit(db, row["order_id"], "invoice_generated", row["id"], now(), invoice_id=row["id"],
                 version=row["version"], invoice_type=row["kind"], language=row["locale"],
                 customer_reference=row["order_id"], access_reference=row["id"])
    if changed.rowcount:
        observability.event("invoice", "info", "job_ready", job_id=row["id"])
    return True


def worker(stop):
    observability.event("invoice", "info", "worker_started")
    try:
        while not stop.is_set():
            observability.pulse("invoice")
            try:
                if render_next():
                    continue
            except Exception as error:
                observability.event("invoice", "error", "worker_failure", error=observability.error_category(error))
            stop.wait(1)
    finally:
        observability.pulse("invoice", False)
        observability.event("invoice", "info", "worker_stopped")


def start_worker():
    stop = threading.Event()
    thread = threading.Thread(target=worker, args=(stop,), daemon=True)
    thread.start()
    return stop, thread

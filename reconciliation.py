"""Order lifecycle and verified financial records. Call mutations inside a write transaction."""

import json
import secrets

from booking_calendar import Availability, order_services
from business import Rejected

FULFILLMENT = ("preparing", "ready", "out_for_delivery", "setting_up", "delivered", "completed")
TRANSITIONS = {
    "held": ("cancelled",),
    "payment_review": ("awaiting_confirmation", "cancelled"),
    "awaiting_confirmation": ("confirmed", "cancelled"),
    "confirmed": ("preparing", "cancelled"),
    "preparing": ("ready", "cancelled"),
    "ready": ("out_for_delivery", "setting_up", "delivered", "cancelled"),
    "out_for_delivery": ("delivered", "cancelled"),
    "setting_up": ("delivered", "cancelled"),
    "delivered": ("completed",),
}
PURPOSES = ("deposit", "additional_deposit", "balance")


def identifier():
    return secrets.token_hex(16)


def emit(db, order_id, kind, key, timestamp, **data):
    event_id = kind + ":" + key
    added = db.execute("INSERT INTO business_events VALUES (?,?,?,?,?) ON CONFLICT(id) DO NOTHING",
                       (event_id, order_id, kind, json.dumps(data, sort_keys=True), timestamp))
    if added.rowcount:
        from invoices import capture

        capture(db, order_id, event_id, kind, timestamp, data)
        from notifications import capture as capture_notification

        capture_notification(db, order_id, event_id, kind, timestamp, data)


def audit(db, actor, action, order_id, exception, previous, current, reason, timestamp):
    db.execute("INSERT INTO financial_audit VALUES (?,?,?,?,?,?,?,?,?)",
               (identifier(), actor, action, order_id, exception, previous, current, reason, timestamp))


def get_order(db, order_id):
    return db.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()


def price(db, order):
    revision = db.execute("SELECT revision,total,deposit FROM order_price_revisions WHERE order_id=? ORDER BY revision DESC LIMIT 1",
                          (order["id"],)).fetchone()
    return dict(revision) if revision else {"revision": 1, "total": order["total"], "deposit": order["deposit"]}


def booking_state(order, timestamp):
    state = order["status"]
    if state == "held":
        return "temporarily_held" if timestamp < order["expires"] else "released"
    if state in ("awaiting_confirmation", "confirmed", "preparing", "ready", "out_for_delivery", "setting_up"):
        return "reserved"
    if state in ("delivered", "completed"):
        return "fulfilled"
    return "released" if state in ("cancelled", "payment_review") else "not_reserved"


def finances(db, order, timestamp):
    order_id = order["id"]
    current = price(db, order)
    entries = db.execute("SELECT * FROM financial_entries WHERE order_id=? ORDER BY created,id", (order_id,)).fetchall()
    legacy = db.execute("SELECT * FROM payments WHERE order_id=? AND NOT EXISTS (SELECT 1 FROM financial_entries WHERE provider='legacy' AND financial_entries.reference=payments.reference) ORDER BY created,reference", (order_id,)).fetchall()
    currency = order["currency"]
    deposits = sum(row["amount"] for row in legacy if row["currency"] == currency)
    deposits += sum(row["amount"] for row in entries if row["kind"] == "payment" and row["purpose"] != "balance" and row["currency"] == currency)
    additional = sum(row["amount"] for row in entries if row["kind"] == "payment" and row["purpose"] == "additional_deposit" and row["currency"] == currency)
    balance_paid = sum(row["amount"] for row in entries if row["kind"] == "payment" and row["purpose"] == "balance" and row["currency"] == currency)
    refunds = sum(row["amount"] for row in entries if row["kind"] == "refund" and row["currency"] == currency)
    deposit_refunds = sum(row["amount"] for row in entries if row["kind"] == "refund" and row["purpose"] != "balance" and row["currency"] == currency)
    outstanding = current["total"] - deposits - balance_paid + refunds
    attempts = db.execute("SELECT * FROM payment_attempts WHERE order_id=? ORDER BY created,id", (order_id,)).fetchall()
    exceptions = db.execute("SELECT * FROM payment_exceptions WHERE order_id=? ORDER BY created,id", (order_id,)).fetchall()
    if order["status"] == "payment_review" or outstanding < 0 or any(row["status"] in ("open", "escalated") for row in exceptions):
        status = "requires_review"
    elif refunds:
        status = "refunded" if deposits + balance_paid == refunds else "partially_refunded"
    elif outstanding == 0:
        status = "paid_in_full"
    elif deposits or balance_paid:
        status = ("deposit_paid" if order["status"] == "awaiting_confirmation"
                  else "cash_balance_due" if order["method"] == "cash" else "online_balance_due")
    elif any(row["status"] in ("creating", "pending") and row["expires"] > timestamp for row in attempts):
        status = "payment_pending"
    elif any(row["status"] in ("failed", "expired") or row["status"] in ("creating", "pending") and row["expires"] <= timestamp for row in attempts):
        status = "payment_failed"
    else:
        status = "unpaid"
    return {**current, "deposits": deposits, "net_deposit": deposits - deposit_refunds, "additional": additional,
            "balance_paid": balance_paid, "refunds": refunds, "received": deposits + balance_paid,
            "outstanding": outstanding, "payment": status, "booking": booking_state(order, timestamp),
            "entries": entries, "legacy": legacy, "attempts": attempts, "exceptions": exceptions}


def next_states(order):
    allowed = TRANSITIONS.get(order["status"], ())
    skipped = "out_for_delivery" if order["flow"] == "weddings" else "setting_up"
    return tuple(state for state in allowed if state != skipped)


def transition(db, order, target, timestamp, actor="", reason=""):
    old = order["status"]
    if target not in next_states(order):
        raise Rejected("transition")
    if target == "confirmed":
        state = finances(db, order, timestamp)
        if state["net_deposit"] < state["deposit"] or state["payment"] == "requires_review":
            raise Rejected("payment_state")
    db.execute("UPDATE orders SET status=? WHERE id=?", (target, order["id"]))
    event_key = identifier()
    emit(db, order["id"], "order_status_changed", event_key, timestamp, previous=old, status=target)
    kind = {"confirmed": "order_confirmed", "cancelled": "order_cancelled", "awaiting_confirmation": "reservation_confirmed"}.get(target)
    if kind:
        emit(db, order["id"], kind, event_key, timestamp)
    if actor:
        audit(db, actor, "transition", order["id"], None, old, target, reason, timestamp)
    if target == "cancelled":
        db.execute("UPDATE payment_attempts SET status='invalidated',modified=? WHERE order_id=? AND status IN ('creating','pending')",
                   (timestamp, order["id"]))


def attempt(db, order, provider, purpose, timestamp):
    state = finances(db, order, timestamp)
    lifecycle = order["status"]
    if purpose == "deposit" and lifecycle == "held" and order["expires"] > timestamp and state["net_deposit"] == 0:
        amount, expires = state["deposit"], order["expires"]
    elif purpose == "additional_deposit" and lifecycle in ("awaiting_confirmation", "confirmed"):
        amount, expires = min(state["outstanding"], state["deposit"] - state["net_deposit"]), timestamp + 3600
    elif (purpose == "balance" and lifecycle in ("confirmed", *FULFILLMENT)
          and (order["method"] == "online" or provider == "cash") and state["net_deposit"] >= state["deposit"]):
        amount, expires = state["outstanding"], timestamp + 3600
    else:
        raise Rejected("payment_state")
    if amount <= 0 or state["payment"] == "requires_review":
        raise Rejected("payment_state")
    db.execute("UPDATE payment_attempts SET status='expired',modified=? WHERE order_id=? AND expires<=? AND status IN ('creating','pending')",
               (timestamp, order["id"], timestamp))
    for row in state["attempts"]:
        if row["status"] in ("creating", "pending") and row["expires"] > timestamp:
            if (row["provider"], row["purpose"], row["revision"], row["amount"]) == (provider, purpose, state["revision"], amount):
                return row
            raise Rejected("payment_state")
    attempt_id = identifier()
    db.execute("INSERT INTO payment_attempts VALUES (?,?,?,?,?,?,?,NULL,NULL,'creating',?,?,?,'','pending')",
               (attempt_id, order["id"], provider, purpose, amount, order["currency"], state["revision"], timestamp, timestamp, expires))
    return db.execute("SELECT * FROM payment_attempts WHERE id=?", (attempt_id,)).fetchone()


def can_reserve(db, order, occurred, timestamp):
    day = order["event_date"]
    services = order_services(order)
    available = Availability(db, day, day, timestamp, order["id"])
    return (valid_fulfillment(db, order) and occurred < order["expires"]
            and (timestamp < order["expires"] or available.remaining(day, services) > 0))


def valid_fulfillment(db, order):
    from operations import verify_payment_date

    try:
        verify_payment_date(db, order)
    except Rejected:
        return False
    return True


def exception(db, event, result, order, payment_attempt, timestamp):
    exception_id = identifier()
    order_id = order["id"] if order else None
    db.execute("INSERT INTO payment_exceptions VALUES (?,?,?,?,?,?,'open',?,?)",
               (exception_id, event["provider"], event["event_id"], order_id,
                payment_attempt["id"] if payment_attempt else None, result, timestamp, timestamp))
    if order_id:
        emit(db, order_id, "payment_exception_created", exception_id, timestamp, exception=exception_id, code=result)


def process(db, event, timestamp, retry=False):
    """Persist authenticated provider facts, reconcile, and return a durable outcome."""
    provider, event_id = event["provider"], event["event_id"]
    old = db.execute("SELECT result FROM verified_payment_events WHERE provider=? AND event_id=?", (provider, event_id)).fetchone()
    if old and not retry:
        return old["result"]
    if not old:
        db.execute("INSERT INTO verified_payment_events VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,'received')",
                   tuple(event.get(key) for key in ("provider", "event_id", "kind", "attempt_id", "order_reference",
                         "session_id", "transaction_id", "purpose", "revision", "amount", "currency", "occurred")) + (timestamp,))
    row = db.execute("SELECT * FROM payment_attempts WHERE id=?", (event.get("attempt_id"),)).fetchone()
    order = get_order(db, row["order_id"]) if row else None
    association = row and row["provider"] == provider and row["order_id"] == event.get("order_reference")
    association = association and row["purpose"] == event.get("purpose") and row["revision"] == event.get("revision")
    association = association and (not row["session_id"] or row["session_id"] == event.get("session_id"))
    if provider == "stripe_test":
        association = association and bool(event.get("session_id")) and (row["session_id"] or row["status"] in ("creating", "invalidated", "expired"))
    owner = db.execute("SELECT id FROM payment_attempts WHERE provider=? AND session_id=?", (provider, event.get("session_id"))).fetchone()
    association = association and (not owner or owner["id"] == row["id"])
    if event["kind"] != "succeeded":
        if association and row["status"] in ("pending", "creating"):
            status = "expired" if event["kind"] == "expired" else "failed"
            db.execute("UPDATE payment_attempts SET session_id=COALESCE(session_id,?),status=?,modified=?,failure=? WHERE id=?",
                       (event.get("session_id"), status, timestamp, event["kind"], row["id"]))
        result = "recorded" if association else "unmatched"
    elif not association or not event.get("transaction_id") or event["amount"] <= 0:
        result = "unmatched"
    else:
        result = apply_success(db, event, timestamp, order, row)
    db.execute("UPDATE verified_payment_events SET result=?,processed=? WHERE provider=? AND event_id=?",
               (result, timestamp, provider, event_id))
    if result not in ("applied", "duplicate", "recorded") and not retry:
        exception(db, event, result, order if association else None, row if association else None, timestamp)
    return result


def apply_success(db, event, timestamp, order, row):
    provider, reference = event["provider"], event["transaction_id"]
    existing = db.execute("SELECT order_id,attempt_id,amount,currency FROM financial_entries WHERE provider=? AND reference=? AND kind='payment'",
                          (provider, reference)).fetchone()
    if existing:
        return ("duplicate" if (existing["attempt_id"], existing["amount"], existing["currency"]) ==
                (row["id"], event["amount"], event["currency"]) else "transaction_conflict")
    if db.execute("SELECT 1 FROM payments WHERE reference=?", (reference,)).fetchone():
        return "legacy_transaction"
    state = finances(db, order, timestamp)
    amount, currency = event["amount"], event["currency"]
    result = "applied"
    if currency != row["currency"]:
        result = "currency_mismatch"
    elif amount < row["amount"]:
        result = "underpayment"
    elif amount > state["outstanding"] or amount > row["amount"]:
        result = "overpayment"
    elif state["revision"] != row["revision"]:
        result = "outdated_price"
    elif order["status"] == "cancelled":
        result = "cancelled_order"
    elif row["transaction_id"]:
        result = "duplicate_payment"
    elif row["status"] == "invalidated" or event["occurred"] >= row["expires"]:
        result = "expired_attempt"
    elif row["purpose"] == "deposit" and (order["status"] != "held" or not can_reserve(db, order, event["occurred"], timestamp)):
        result = "reservation_conflict"
    entry_id = identifier()
    db.execute("INSERT INTO financial_entries VALUES (?,?,?,?,?,?,'payment',?,?,?,NULL)",
               (entry_id, order["id"], row["id"], provider, reference, row["purpose"], amount, currency, event["occurred"]))
    db.execute("UPDATE payment_attempts SET session_id=COALESCE(session_id,?),transaction_id=COALESCE(transaction_id,?),"
               "status='succeeded',reconciliation=?,modified=? WHERE id=?",
               (event.get("session_id"), reference, result, timestamp, row["id"]))
    if result != "applied":
        if order["status"] == "held" and row["purpose"] == "deposit":
            db.execute("UPDATE orders SET status='payment_review' WHERE id=?", (order["id"],))
            emit(db, order["id"], "order_status_changed", entry_id, timestamp, previous="held", status="payment_review")
        return result
    if row["purpose"] == "deposit":
        # Expired holds can only reach here if capacity was still available under the write lock.
        db.execute("UPDATE orders SET status='awaiting_confirmation' WHERE id=?", (order["id"],))
        emit(db, order["id"], "reservation_confirmed", entry_id, timestamp)
        emit(db, order["id"], "order_status_changed", entry_id, timestamp, previous="held", status="awaiting_confirmation")
    emit(db, order["id"], "balance_payment_verified" if row["purpose"] == "balance" else "deposit_verified",
         entry_id, timestamp, entry=entry_id, purpose=row["purpose"])
    if state["outstanding"] == amount:
        emit(db, order["id"], "order_fully_paid", entry_id, timestamp, entry=entry_id)
    return result


def attempt_event(row, event_id, reference, timestamp):
    return {"provider": row["provider"], "event_id": event_id, "kind": "succeeded", "attempt_id": row["id"],
            "order_reference": row["order_id"], "session_id": row["session_id"], "transaction_id": reference,
            "purpose": row["purpose"], "revision": row["revision"], "amount": row["amount"],
            "currency": row["currency"], "occurred": timestamp}


def revise(db, order, total, deposit, actor, reason, timestamp):
    previous = price(db, order)
    if order["status"] in ("cancelled", "completed", "delivered") or not 0 < deposit <= total <= 100_000_000:
        raise Rejected("payment_state")
    if (total, deposit) == (previous["total"], previous["deposit"]):
        raise Rejected("payment_state")
    revision = previous["revision"] + 1
    db.execute("INSERT INTO order_price_revisions VALUES (?,?,?,?,?,?,?)",
               (order["id"], revision, total, deposit, actor, reason, timestamp))
    db.execute("UPDATE payment_attempts SET status='invalidated',modified=? WHERE order_id=? AND status IN ('creating','pending')",
               (timestamp, order["id"]))
    key = f"{order['id']}:{revision}"
    emit(db, order["id"], "order_price_revised", key, timestamp, revision=revision, total=total, deposit=deposit, reason=reason)
    audit(db, actor, "revise", order["id"], None, json.dumps(previous), json.dumps({"revision": revision, "total": total, "deposit": deposit}), reason, timestamp)
    if finances(db, order, timestamp)["outstanding"] < 0:
        # This exception originates from the admin price revision, with a durable fact for the queue.
        event = {"provider": "administrative", "event_id": key}
        db.execute("INSERT INTO verified_payment_events VALUES (?,?, 'price_revised',NULL,?,NULL,NULL,NULL,?,0,?,?,?,'overpayment')",
                   ("administrative", key, order["id"], revision, order["currency"], timestamp, timestamp))
        exception(db, event, "overpayment", order, None, timestamp)


def manual_cash(db, order, purpose, amount, reference, actor, reason, timestamp):
    if purpose != "balance" or order["method"] != "cash" or order["status"] not in ("ready", "delivered", "completed"):
        raise Rejected("payment_state")
    if db.execute("SELECT 1 FROM verified_payment_events WHERE provider='cash' AND event_id=?", (reference,)).fetchone():
        raise Rejected("payment_state")
    row = attempt(db, order, "cash", purpose, timestamp)
    if row["amount"] != amount:
        raise Rejected("payment_state")
    event = attempt_event(row, reference, reference, timestamp)
    if process(db, event, timestamp) != "applied":
        raise Rejected("payment_state")
    audit(db, actor, "cash", order["id"], None, "due", "recorded", reason, timestamp)


def refund(db, order, original, reference, amount, actor, reason, timestamp):
    payment = db.execute("SELECT * FROM financial_entries WHERE id=? AND order_id=? AND kind='payment'",
                         (original, order["id"])).fetchone()
    if not payment:
        legacy = db.execute("SELECT * FROM payments WHERE reference=? AND order_id=?", (original, order["id"])).fetchone()
        if not legacy:
            raise Rejected("payment_state")
        original = "legacy:" + legacy["reference"]
        db.execute("INSERT INTO financial_entries VALUES (?,?,NULL,'legacy',?,'deposit','payment',?,?,?,NULL) ON CONFLICT(id) DO NOTHING",
                   (original, order["id"], legacy["reference"], legacy["amount"], legacy["currency"], legacy["created"]))
        payment = db.execute("SELECT * FROM financial_entries WHERE id=?", (original,)).fetchone()
    refunded = db.execute("SELECT COALESCE(SUM(amount),0) AS amount FROM financial_entries WHERE original_id=?", (original,)).fetchone()["amount"]
    if not 0 < amount <= payment["amount"] - refunded:
        raise Rejected("payment_state")
    if db.execute("SELECT 1 FROM financial_entries WHERE provider=? AND reference=? AND kind='refund'",
                  (payment["provider"], reference)).fetchone():
        raise Rejected("payment_state")
    entry = identifier()
    db.execute("INSERT INTO financial_entries VALUES (?,?,?,?,?,?,'refund',?,?,?,?)",
               (entry, order["id"], payment["attempt_id"], payment["provider"], reference, payment["purpose"],
                amount, payment["currency"], timestamp, original))
    emit(db, order["id"], "refund_confirmed", entry, timestamp, entry=entry, reason=reason)
    audit(db, actor, "refund", order["id"], None, str(refunded), str(refunded + amount), reason, timestamp)


def resolve(db, exception_id, action, actor, reason, timestamp, target_attempt=""):
    issue = db.execute("SELECT * FROM payment_exceptions WHERE id=?", (exception_id,)).fetchone()
    if not issue or issue["status"] not in ("open", "escalated"):
        raise Rejected("payment_state")
    event = dict(db.execute("SELECT * FROM verified_payment_events WHERE provider=? AND event_id=?",
                           (issue["provider"], issue["event_id"])).fetchone())
    order_id, attempt_id = issue["order_id"], issue["attempt_id"]
    outcome = issue["code"]
    if action == "escalate":
        status = "escalated"
    elif action == "review":
        status = "reviewed"
    elif action in ("retry", "link"):
        if action == "link":
            row = db.execute("SELECT * FROM payment_attempts WHERE id=?", (target_attempt,)).fetchone()
            if (not row or event["provider"] != "stripe_test" or not event["session_id"] or
                row["session_id"] != event["session_id"] or row["order_id"] != event["order_reference"] or
                event["attempt_id"] not in (None, row["id"])):
                raise Rejected("payment_state")
            event["attempt_id"] = row["id"]
            if event["purpose"] is None:
                event["purpose"] = row["purpose"]
            if event["revision"] is None:
                event["revision"] = row["revision"]
        if outcome == "unmatched":
            outcome = process(db, event, timestamp, retry=True)
            if outcome not in ("applied", "duplicate", "recorded"):
                raise Rejected("payment_state")
            attempt_id, order_id = event["attempt_id"], event["order_reference"]
            status = "resolved"
        elif outcome in ("reservation_conflict", "expired_attempt") and order_id:
            order = get_order(db, order_id)
            state = finances(db, order, timestamp)
            day = order["event_date"]
            if (order["status"] != "payment_review" or state["net_deposit"] < state["deposit"] or
                state["outstanding"] < 0 or not valid_fulfillment(db, order) or
                not Availability(db, day, day, timestamp).remaining(day, order_services(order)) or
                any(other["id"] != exception_id and other["status"] in ("open", "escalated") for other in state["exceptions"])):
                raise Rejected("payment_state")
            transition(db, order, "awaiting_confirmation", timestamp, actor, reason)
            entry = db.execute("SELECT id FROM financial_entries WHERE provider=? AND reference=? AND kind='payment'",
                               (event["provider"], event["transaction_id"])).fetchone()
            # Capture the invoice after closing the reconciliation exception.
            db.execute("UPDATE payment_exceptions SET status='resolved' WHERE id=?", (exception_id,))
            emit(db, order_id, "deposit_verified", entry["id"], timestamp, entry=entry["id"], purpose="deposit")
            if state["outstanding"] == 0:
                emit(db, order_id, "order_fully_paid", entry["id"], timestamp, entry=entry["id"])
            outcome = "applied"
            status = "resolved"
        else:
            raise Rejected("payment_state")
    else:
        raise Rejected("payment_state")
    db.execute("UPDATE payment_exceptions SET order_id=?,attempt_id=?,status=?,modified=? WHERE id=?",
               (order_id, attempt_id, status, timestamp, exception_id))
    if status == "resolved":
        db.execute("UPDATE payment_attempts SET reconciliation=?,modified=? WHERE id=?", (outcome, timestamp, attempt_id))
        db.execute("UPDATE verified_payment_events SET result=?,processed=? WHERE provider=? AND event_id=?",
                   (outcome, timestamp, issue["provider"], issue["event_id"]))
        if event["attempt_id"]:
            db.execute("UPDATE verified_payment_events SET attempt_id=COALESCE(attempt_id,?) WHERE provider=? AND event_id=?",
                       (event["attempt_id"], issue["provider"], issue["event_id"]))
    audit(db, actor, action, order_id, exception_id, issue["status"], status, reason, timestamp)

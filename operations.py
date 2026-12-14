import base64
import hashlib
import json
import re
import secrets
import time

from business import CITIES, DEVELOPMENT, LOCALES, SERVICE_ZIPS, Rejected, eligible_date, la_today, price_order
from database import transaction
from reconciliation import emit
from booking_calendar import Availability, order_services, services_for
from board_catalog import price_boards, read_catalog
from seasonal import campaign, campaign_ids, can_fulfill, seasonal_line
import checkout


def now():
    return int(time.time())


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def contacts_for(body, catering):
    contacts = body.get("contacts")
    if not isinstance(contacts, dict):
        raise Rejected("contacts")
    result = {}
    for name, maximum in {"name":120, "phone":50, "email":254, "address":200, "notes":500}.items():
        value = contacts.get(name, "")
        if not isinstance(value, str) or len(value) > maximum:
            raise Rejected("contacts")
        result[name] = value.strip()
    email = result["email"]
    if not result["name"] or not result["phone"] or (email or catering) and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise Rejected("contacts")
    return result


def capacity(db, day, timestamp, exclude="", services=()):
    return Availability(db, day, day, timestamp, exclude).remaining(day, services)


def receipt_token(retry_key):
    digest = hashlib.sha256(b"booking-receipt:" + retry_key.encode()).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


def booking_result(db, previous, retry_key, browser_scoped=False):
    if previous["order_id"] is None:
        return {"status": previous["status"]}
    order = db.execute("SELECT * FROM orders WHERE id=?", (previous["order_id"],)).fetchone()
    token = receipt_token(retry_key)
    result = {"status": previous["status"], "token": token, "total": order["total"], "deposit": order["deposit"]}
    if browser_scoped:
        if checkout.access(db, order["id"]) != (0, True):
            raise Rejected("checkout_attempt")
        if order["flow"] == "boards":
            items = json.loads(order["snapshot"])["items"]
            result["cart"] = {"reference": order["id"], "date": order["event_date"],
                              "items": [{"sku": i["sku"], "variant": i["variant"], "quantity": i["quantity"]}
                                        for i in items]}
    return result


def create_booking(body, retry_key=None, smtp_test_token="", browser="", attempt=None):
    if not DEVELOPMENT:
        raise Rejected("disabled")
    if retry_key is not None and not re.fullmatch(r"[a-f0-9]{64}", retry_key):
        raise Rejected("invalid")
    with transaction(write=True) as db:
        if attempt is not None:
            row = checkout.current(db, checkout.browser_hash(browser))
            if not row or row["attempt"] != attempt or row["expires"] <= now():
                raise Rejected("checkout_attempt")
            retry_key = checkout.key(browser, attempt)
            request_hash = token_hash(retry_key + json.dumps(body, sort_keys=True, separators=(",", ":")))
            if row["request_hash"]:
                if row["request_hash"] != request_hash:
                    raise Rejected("checkout_conflict")
                return booking_result(db, row, retry_key, browser_scoped=True)
            result, order_id = reserve(db, body, receipt_token(retry_key), smtp_test_token)
            db.execute("UPDATE booking_retries SET request_hash=?,status=?,order_id=? WHERE key_hash=?",
                       (request_hash, result["status"], order_id, row["key_hash"]))
            completed = dict(row, status=result["status"], order_id=order_id)
            return booking_result(db, completed, retry_key, browser_scoped=True)
        if retry_key is None:
            result, _ = reserve(db, body, secrets.token_urlsafe(32), smtp_test_token)
            return result
        key_hash = token_hash(retry_key)
        request_hash = token_hash(json.dumps(body, sort_keys=True, separators=(",", ":")))
        token = receipt_token(retry_key)
        previous = db.execute(
            "SELECT request_hash, status, order_id FROM booking_retries WHERE key_hash = ? AND browser_hash IS NULL", (key_hash,),
        ).fetchone()
        if previous:
            if previous["request_hash"] != request_hash:
                raise Rejected("invalid")
            return booking_result(db, previous, retry_key)
        result, order_id = reserve(db, body, token, smtp_test_token)
        db.execute(
            "INSERT INTO booking_retries (key_hash,request_hash,status,order_id) VALUES (?,?,?,?)",
            (key_hash, request_hash, result["status"], order_id),
        )
        return result


def reserve(db, body, token, smtp_test_token=""):
    flow, locale = body.get("key"), body.get("locale")
    if locale not in LOCALES or not isinstance(flow, str):
        raise Rejected("invalid")
    if smtp_test_token and flow != "boards":
        raise Rejected("smtp_test_checkout")
    timestamp = now()
    identifier = secrets.token_hex(12)
    if flow in CITIES:
        contacts = contacts_for(body, False)
        occupied = db.execute(
            "SELECT COUNT(*) AS count FROM class_registrations WHERE city = ? AND status IN ('pending','confirmed')",
            (flow,),
        ).fetchone()["count"]
        status = "waitlisted" if occupied >= CITIES[flow][0] else "pending"
        db.execute("INSERT INTO class_registrations VALUES (?,?,?,?,?,?)",
                   (identifier, flow, locale, status, json.dumps(contacts), timestamp))
        return {"status": status}, None
    day, method = body.get("date"), body.get("payment")
    today = la_today()
    if flow != "boards" and not eligible_date(flow, day, today):
        raise Rejected("date")
    contacts = contacts_for(body, True)
    zip_codes = re.findall(r"(?<!\d)\d{5}(?!\d)", contacts["address"])
    if not zip_codes or zip_codes[-1] not in SERVICE_ZIPS:
        raise Rejected("area")
    if body.get("accepted") is not True:
        raise Rejected("policy")
    guests = body.get("guests")
    if flow in ("custom", "weddings") and (type(guests) is not int or not 1 <= guests <= 500):
        raise Rejected("guests")
    if method not in ("online", "cash"):
        raise Rejected("payment")
    if flow == "boards":
        items, totals = price_boards(read_catalog(db), body, lambda sku: seasonal_line(db, sku, today))
        campaigns = [campaign(db, slug) for slug in campaign_ids(items)]
        if not can_fulfill(day, today, campaigns, any("campaign" not in line for line in items)):
            raise Rejected("date_conflict" if campaigns else "date")
        total = totals["total"]
    else:
        items, total = price_order(flow, body)
        totals = None
    if not capacity(db, day, timestamp, services=services_for(flow, items)):
        raise Rejected("capacity")
    rate = db.execute("SELECT basis_points FROM deposit_settings WHERE method=?", (method,)).fetchone()["basis_points"]
    deposit = max(1, (total * rate + 5000) // 10000)
    if "expected_deposit" in body and body["expected_deposit"] != deposit:
        raise Rejected("price_changed")
    snapshot = json.dumps({"items": items, "guests": guests, "contacts": contacts,
                           "demo_terms": 1, "totals": totals})
    db.execute(
        "INSERT INTO orders VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (identifier, token_hash(token), locale, flow, day, "held", "usd", total, deposit, method, snapshot, timestamp, timestamp + 2400),
    )
    if smtp_test_token:
        from restricted_smtp import mark_checkout
        mark_checkout(db, smtp_test_token, identifier, contacts, flow, method, timestamp)
    emit(db, identifier, "order_created", identifier, timestamp, revision=1)
    return {"status": "held", "token": token, "total": total, "deposit": deposit}, identifier


def lookup(token, db=None):
    if db is None:
        with transaction() as connection:
            return lookup(token, connection)
    from portal_access import lookup as authorized_order

    return authorized_order(db, token)


def settle(identifier, reference, amount, currency, paid_at):
    with transaction(write=True) as db:
        return record_payment(db, identifier, reference, amount, currency, paid_at)


def record_payment(db, identifier, reference, amount, currency, paid_at):
    previous = db.execute("SELECT order_id FROM payments WHERE reference = ?", (reference,)).fetchone()
    if previous:
        return previous["order_id"] == identifier
    order = db.execute("SELECT * FROM orders WHERE id = ?", (identifier,)).fetchone()
    if not order or order["status"] not in ("held", "cancelled") or order["deposit"] != amount or order["currency"] != currency:
        return False
    day, timestamp = order["event_date"], now()
    services = order_services(order)
    availability = Availability(db, day, day, timestamp, identifier)
    valid_hold = order["status"] == "held" and paid_at < order["expires"] and not availability.closed(day, services)
    slot = timestamp < order["expires"] or availability.remaining(day, services)
    status = "awaiting_confirmation" if valid_hold and slot else "payment_review"
    db.execute("INSERT INTO payments VALUES (?,?,?,?,?)", (reference, identifier, amount, currency, paid_at))
    db.execute("UPDATE orders SET status = ? WHERE id = ?", (status, identifier))
    emit(db, identifier, "order_status_changed", "legacy:" + reference, now(), previous=order["status"], status=status)
    return True


def verify_payment_date(db, order):
    day = order["event_date"]
    services = order_services(order)
    if Availability(db, day, day, now(), order["id"]).closed(day, services):
        raise Rejected("capacity")
    items = json.loads(order["snapshot"])["items"]
    slugs = campaign_ids(items)
    today = la_today()
    if not slugs:
        if not eligible_date(order["flow"], day, today):
            raise Rejected("date")
        return
    for line in items:
        if "campaign" in line:
            _, product = seasonal_line(db, line["sku"], today)
            if not product or not any(v["id"] == line["variant"] and v["available"] for v in product["variants"]):
                raise Rejected("items")
    campaigns = [campaign(db, slug) for slug in slugs]
    if not can_fulfill(day, today, campaigns, "boards" in services):
        raise Rejected("date_conflict")

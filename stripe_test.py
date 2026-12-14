import hashlib
import hmac
import json
import os
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from business import APP_ENV, Rejected
from operations import now
from database import transaction
from reconciliation import process

BASE_URL = os.getenv("PUBLIC_URL", "http://127.0.0.1:8000").rstrip("/")
SECRET = os.getenv("STRIPE_SECRET_KEY", "")
SIGNING_SECRET = os.getenv("STRIPE_WEBHOOK_SECRET", "")


def enabled():
    return APP_ENV == "development" and SECRET.startswith("sk_test_") and SIGNING_SECRET.startswith("whsec_")


def configuration_valid():
    return enabled() or not (SECRET or SIGNING_SECRET)


def checkout(order, token, attempt):
    if not enabled():
        raise Rejected("payment")
    receipt = f"{BASE_URL}/{order['locale']}/order/{token}"
    payload = {
        "mode": "payment",
        "payment_method_types[0]": "card",
        "success_url": receipt,
        "cancel_url": receipt,
        "expires_at": max(attempt["expires"], attempt["created"] + 1860),
        "metadata[attempt_id]": attempt["id"],
        "metadata[purpose]": attempt["purpose"],
        "metadata[revision]": attempt["revision"],
        "client_reference_id": order["id"],
        "line_items[0][quantity]": 1,
        "line_items[0][price_data][currency]": attempt["currency"],
        "line_items[0][price_data][unit_amount]": attempt["amount"],
        "line_items[0][price_data][product_data][name]": "Musical Tables · Test payment",
    }
    request = Request("https://api.stripe.com/v1/checkout/sessions", urlencode(payload).encode(), {
        "Authorization": f"Bearer {SECRET}",
        "Idempotency-Key": f"attempt-{attempt['id']}",
    })
    with urlopen(request, timeout=10) as response:
        result = json.load(response)
    url = urlsplit(result["url"])
    if url.scheme != "https" or url.netloc != "checkout.stripe.com" or not result["id"].startswith("cs_test_"):
        raise Rejected("payment")
    return result["id"], result["url"]


def webhook(raw, signature):
    if not enabled():
        raise Rejected("disabled")
    parts = [tuple(part.split("=", 1)) for part in signature.split(",") if "=" in part]
    timestamp = next((value for key, value in parts if key == "t"), "")
    if not timestamp.isascii() or not timestamp.isdecimal() or len(timestamp) > 12 or abs(now() - int(timestamp)) > 300:
        raise Rejected("signature")
    expected = hmac.new(SIGNING_SECRET.encode(), timestamp.encode() + b"." + raw, hashlib.sha256).hexdigest()
    if not any(key == "v1" and value.isascii() and hmac.compare_digest(expected, value) for key, value in parts):
        raise Rejected("signature")
    event = json.loads(raw)
    if not isinstance(event, dict):
        raise Rejected("invalid")
    if event.get("livemode") is not False:
        raise Rejected("signature")
    kinds = {"checkout.session.completed": "succeeded", "checkout.session.async_payment_succeeded": "succeeded",
             "checkout.session.async_payment_failed": "failed", "checkout.session.expired": "expired"}
    event_type = event.get("type")
    if not isinstance(event_type, str):
        raise Rejected("invalid")
    kind = kinds.get(event_type)
    if not kind:
        return True
    data = event.get("data")
    session = data.get("object") if isinstance(data, dict) else None
    if not isinstance(session, dict):
        raise Rejected("invalid")
    # A signed completion without settled funds has no financial effect.
    if session.get("mode") != "payment" or kind == "succeeded" and session.get("payment_status") != "paid":
        return True
    metadata = session.get("metadata")
    if metadata is None:
        metadata = {}
    if not isinstance(metadata, dict):
        raise Rejected("invalid")
    revision = metadata.get("revision")
    amount = session.get("amount_total")
    occurred = event.get("created")
    event_id = event.get("id")
    optional_text = (metadata.get("attempt_id"), metadata.get("purpose"), session.get("client_reference_id"),
                     session.get("id"), session.get("payment_intent"), session.get("currency"))
    if (type(amount) is not int or not 0 <= amount < 2**53 or type(occurred) is not int or not 0 < occurred < 253402300799
        or not isinstance(event_id, str) or not 1 <= len(event_id) <= 255
        or any(value is not None and (not isinstance(value, str) or len(value) > 255) for value in optional_text)):
        raise Rejected("invalid")
    facts = {"provider": "stripe_test", "event_id": event["id"], "kind": kind,
             "attempt_id": metadata.get("attempt_id"), "order_reference": session.get("client_reference_id"),
             "session_id": session.get("id"), "transaction_id": session.get("payment_intent"),
             "purpose": metadata.get("purpose"), "revision": int(revision) if isinstance(revision, str) and revision.isdecimal() and len(revision) < 10 else None,
             "amount": amount, "currency": session.get("currency") or "", "occurred": event["created"]}
    with transaction(write=True) as db:
        process(db, facts, now())
    return True

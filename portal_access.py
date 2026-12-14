"""Private receipt access shared by issued, invoice, and notification links."""

import hashlib
import json
import secrets
from collections import OrderedDict, deque
from threading import Lock
from time import monotonic

from business import Rejected


def access(db, order_id):
    row = db.execute("SELECT generation,enabled FROM portal_access WHERE order_id=?", (order_id,)).fetchone()
    return (row["generation"], bool(row["enabled"])) if row else (0, True)


def lookup(db, token):
    digest = hashlib.sha256(token.encode()).hexdigest()
    row = db.execute("SELECT orders.* FROM portal_access JOIN orders ON order_id=orders.id "
                     "WHERE portal_access.token_hash=? AND enabled=1", (digest,)).fetchone()
    if row:
        return dict(row)
    row = db.execute("SELECT orders.* FROM orders WHERE token_hash=?", (digest,)).fetchone()
    if row and access(db, row["id"]) == (0, True):
        return dict(row)
    for query in (
        "SELECT orders.*,receipt_grant.generation AS link_generation FROM invoice_receipt_grants receipt_grant "
        "JOIN invoices ON receipt_grant.invoice_id=invoices.id JOIN orders ON invoices.order_id=orders.id WHERE receipt_grant.token_hash=?",
        "SELECT orders.*,receipt_grant.generation AS link_generation FROM notification_grants receipt_grant "
        "JOIN orders ON receipt_grant.order_id=orders.id WHERE receipt_grant.token_hash=?",
    ):
        row = db.execute(query, (digest,)).fetchone()
        if row and access(db, row["id"]) == (row["link_generation"], True):
            result = dict(row)
            result.pop("link_generation")
            return result
    return None


def change(db, order_id, action, actor, reason, timestamp):
    if action not in ("revoke", "rotate") or not 1 <= len(reason) <= 500:
        raise Rejected("portal")
    generation, enabled = access(db, order_id)
    token = secrets.token_urlsafe(32) if action == "rotate" else ""
    digest = hashlib.sha256(token.encode()).hexdigest() if token else None
    db.execute("INSERT INTO portal_access VALUES (?,?,?,?) ON CONFLICT(order_id) DO UPDATE "
               "SET generation=excluded.generation,enabled=excluded.enabled,token_hash=excluded.token_hash",
               (order_id, generation + 1, int(bool(token)), digest))
    record = json.dumps({"actor": actor, "order": order_id, "previous_enabled": enabled,
                         "generation": generation + 1, "reason": reason})
    db.execute("INSERT INTO audits VALUES (?,?,?,?)", (secrets.token_hex(12), "portal_" + action, record, timestamp))
    return token


_hits = OrderedDict()
_lock = Lock()


def allowed(ip, scope="portal"):
    limit = 20 if scope == "booking" else 180
    key = (scope, ip)
    now = monotonic()
    with _lock:
        hits = _hits.setdefault(key, deque())
        _hits.move_to_end(key)
        while len(_hits) > 4096:
            _hits.popitem(last=False)
        while hits and hits[0] <= now - 60:
            hits.popleft()
        if len(hits) >= limit:
            return False
        hits.append(now)
        return True

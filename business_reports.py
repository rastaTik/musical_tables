"""Read-only reporting projections over authoritative order and ledger records."""

import csv
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from io import StringIO
from unicodedata import category, normalize
from zoneinfo import ZoneInfo

from booking_calendar import services_for
from business import Rejected
from reconciliation import FULFILLMENT, booking_state, identifier

LA = ZoneInfo("America/Los_Angeles")
CONFIRMED = ("confirmed", *FULFILLMENT)
COLLECTIBLE = ("awaiting_confirmation", *CONFIRMED)
PERIODS = ("day", "week", "month", "year", "custom")
EXPORTS = ("orders", "customers", "payments", "outstanding", "services")


def timestamp(day):
    return int(datetime.combine(day, datetime.min.time(), LA).timestamp())


def local_day(value):
    return datetime.fromtimestamp(value, LA).date()


def parse_date(value):
    day = date.fromisoformat(value)
    if not 1900 <= day.year <= 9998 or value != day.isoformat():
        raise ValueError
    return day


@dataclass(frozen=True)
class Window:
    period: str
    start: date
    end: date
    anchor: date

    def contains(self, value):
        return self.lower <= value < self.upper

    @property
    def lower(self):
        return timestamp(self.start)

    @property
    def upper(self):
        return timestamp(self.end + timedelta(days=1))

    def bucket(self, value):
        day = local_day(value) if isinstance(value, int) else value
        span = (self.end - self.start).days
        if span < 32:
            return day.isoformat()
        if span < 120:
            return (day - timedelta(days=day.weekday())).isoformat()
        if span < 1096:
            return day.strftime("%Y-%m")
        return str(day.year)

    def parameters(self):
        if self.period == "custom":
            return {"period": self.period, "start": self.start.isoformat(), "end": self.end.isoformat()}
        return {"period": self.period, "on": self.anchor.isoformat()}


def window(query, today):
    period = query.get("period", "month")
    anchor = parse_date(query["on"]) if query.get("on") else today
    if period == "day":
        first = last = anchor
    elif period == "week":
        first = anchor - timedelta(days=anchor.weekday())
        last = first + timedelta(days=6)
    elif period == "month":
        first = anchor.replace(day=1)
        following = date(first.year + 1, 1, 1) if first.month == 12 else first.replace(month=first.month + 1)
        last = following - timedelta(days=1)
    elif period == "year":
        first, last = date(anchor.year, 1, 1), date(anchor.year, 12, 31)
    elif period == "custom":
        first, last = parse_date(query.get("start", "")), parse_date(query.get("end", ""))
        if last < first:
            raise ValueError
    else:
        raise ValueError
    return Window(period, first, last, anchor)


ORDER_SQL = (
    "SELECT orders.*, COALESCE(revision.total,orders.total) AS value, "
    "COALESCE(customer_order_links.profile_id,orders.id) AS profile_id "
    "FROM orders LEFT JOIN customer_order_links ON customer_order_links.order_id=orders.id "
    "LEFT JOIN order_price_revisions revision ON revision.order_id=orders.id AND revision.revision="
    "(SELECT MAX(r.revision) FROM order_price_revisions r WHERE r.order_id=orders.id)"
)
# Legacy settlements remain authoritative until the same receipt is represented by the append-only ledger.
LEDGER_SQL = (
    "SELECT f.id,f.order_id,f.kind,f.amount,f.currency,f.created,f.provider,f.reference,f.original_id "
    "FROM financial_entries f UNION ALL "
    "SELECT p.reference,p.order_id,'payment',p.amount,p.currency,p.created,'legacy',p.reference,NULL FROM payments p "
    "WHERE NOT EXISTS (SELECT 1 FROM financial_entries f WHERE f.provider='legacy' AND f.reference=p.reference AND f.kind='payment')"
)


def orders(db):
    result = []
    for row in db.execute(ORDER_SQL + " ORDER BY orders.created DESC, orders.id"):
        snapshot = json.loads(row["snapshot"])
        result.append({**dict(row), "snapshot": snapshot, "services": services_for(row["flow"], snapshot["items"])})
    return result


def ledger(db):
    return [dict(row) for row in db.execute(LEDGER_SQL + " ORDER BY created DESC,id")]


def cash_method(entry):
    if entry["provider"] == "cash":
        return "cash"
    if entry["provider"] in ("mock", "stripe_test") or (
        entry["provider"] == "legacy" and entry["reference"].startswith(("mock-", "pi_test"))
    ):
        return "test_online"
    return "unclassified"


def balances(order_data, entries):
    """Outstanding is current collectible USD value less same-currency lifetime net funds."""
    net = Counter()
    for entry in entries:
        if entry["currency"] == "usd":
            net[entry["order_id"]] += entry["amount"] if entry["kind"] == "payment" else -entry["amount"]
    return {order["id"]: max(0, order["value"] - net[order["id"]])
            for order in order_data if order["status"] in COLLECTIBLE and order["currency"] == "usd"}


def service_values(order):
    services = order["services"]
    if len(services) == 1:
        return {services[0]: order["value"]}
    # Attribute mixed order values by booked line subtotal and allocate the rounding remainder once.
    weights = Counter()
    for item in order["snapshot"]["items"]:
        weights["seasonal" if item.get("campaign") else "boards"] += item["unit"] * item["quantity"]
    subtotal = sum(weights.values())
    first, last = services
    share = order["value"] * weights[first] // subtotal if subtotal else 0
    return {first: share, last: order["value"] - share}


def report(order_data, entries, period, now):
    lower, upper = period.lower, period.upper
    cohort = [order for order in order_data if lower <= order["created"] < upper]
    movement = [row for row in entries if row["currency"] == "usd" and lower <= row["created"] < upper]
    usd = [order for order in cohort if order["currency"] == "usd"]
    gross = sum(row["amount"] for row in movement if row["kind"] == "payment")
    refunded = sum(row["amount"] for row in movement if row["kind"] == "refund")
    due = balances(cohort, entries)
    customers = {order["profile_id"] for order in cohort}
    history = Counter(order["profile_id"] for order in order_data if order["created"] < upper)
    first, last = period.start.isoformat(), period.end.isoformat()
    today = local_day(now).isoformat()
    scheduled = [order for order in order_data if first <= order["event_date"] <= last]
    status = Counter(order["status"] for order in cohort)
    value = sum(row["value"] for row in usd)
    metrics = {
        "orders": len(cohort), "confirmed": sum(status[key] for key in CONFIRMED),
        "upcoming": sum(row["event_date"] >= today and booking_state(row, now) == "reserved" for row in scheduled),
        "completed": status["completed"], "cancelled": status["cancelled"],
        "order_value": value, "confirmed_value": sum(row["value"] for row in usd if row["status"] in CONFIRMED),
        "cancelled_value": sum(row["value"] for row in usd if row["status"] == "cancelled"),
        "gross": gross, "refunds": refunded, "net": gross - refunded, "outstanding": sum(due.values()),
        "recorded_cash": sum(row["amount"] for row in movement if row["kind"] == "payment" and cash_method(row) == "cash"),
        "recorded_test": sum(row["amount"] for row in movement if row["kind"] == "payment" and cash_method(row) == "test_online"),
        "average": (value + len(usd) // 2) // len(usd) if usd else 0,
        "customers": len(customers), "returning": sum(history[key] > 1 for key in customers),
    }
    services, methods, trends = defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
    products, activity = {}, defaultdict(Counter)
    for order in cohort:
        trend = trends[period.bucket(order["created"])]
        trend["orders"] += 1
        trend["cancelled"] += int(order["status"] == "cancelled")
        for service in order["services"]:
            services[service]["orders"] += 1
            services[service]["cancelled"] += int(order["status"] == "cancelled")
        if order["currency"] == "usd":
            for service, share in service_values(order).items():
                services[service]["order_value"] += share
                if order["status"] in CONFIRMED:
                    services[service]["confirmed_value"] += share
                    trend["confirmed_value"] += share
        if order["status"] == "cancelled":
            continue
        for line in order["snapshot"]["items"]:
            key = (order["flow"], line["sku"])
            if key not in products:
                products[key] = {"item": line, "quantity": 0}
            products[key]["quantity"] += line["quantity"]
    for row in movement:
        key = "gross" if row["kind"] == "payment" else "refunds"
        methods[cash_method(row)][key] += row["amount"]
        trends[period.bucket(row["created"])][key] += row["amount"]
    for order in scheduled:
        activity[period.bucket(date.fromisoformat(order["event_date"]))][booking_state(order, now)] += 1
    return {"metrics": metrics, "services": services, "methods": methods, "trends": trends,
            "products": sorted(products.values(), key=lambda row: -row["quantity"])[:20],
            "activity": activity, "orders": cohort, "entries": movement, "balances": due}


def profiles(order_data):
    grouped = defaultdict(list)
    for order in order_data:
        grouped[order["profile_id"]].append(order)
    return grouped


def link_order(db, profile, order, actor, reason, now):
    if profile == order or not 1 <= len(reason) <= 500:
        raise Rejected("customer_link")
    for value in (profile, order):
        if not db.execute("SELECT 1 FROM orders WHERE id=?", (value,)).fetchone():
            raise Rejected("customer_link")
    if db.execute("SELECT 1 FROM customer_order_links WHERE order_id IN (?,?) OR profile_id=?",
                  (profile, order, order)).fetchone() or db.execute("SELECT 1 FROM customer_notes WHERE profile_id=?", (order,)).fetchone():
        raise Rejected("customer_link")
    db.execute("INSERT INTO customer_order_links VALUES (?,?,?,?)", (order, profile, actor, now))
    audit(db, "customer_link", profile, order, actor, reason, now)


def unlink_order(db, profile, order, actor, reason, now):
    if not 1 <= len(reason) <= 500:
        raise Rejected("customer_link")
    row = db.execute("DELETE FROM customer_order_links WHERE profile_id=? AND order_id=?", (profile, order))
    if not row.rowcount:
        raise Rejected("customer_link")
    audit(db, "customer_unlink", profile, order, actor, reason, now)


def add_note(db, profile, actor, message, now):
    if not 1 <= len(message) <= 2000 or not db.execute(
        "SELECT 1 FROM orders WHERE id=? AND NOT EXISTS (SELECT 1 FROM customer_order_links WHERE order_id=?)",
        (profile, profile),
    ).fetchone():
        raise Rejected("customer_note")
    db.execute("INSERT INTO customer_notes VALUES (?,?,?,?,?)", (identifier(), profile, actor, message, now))


def audit(db, action, profile, order, actor, reason, now):
    subject = json.dumps({"profile": profile, "order": order, "actor": actor, "reason": reason})
    db.execute("INSERT INTO audits VALUES (?,?,?,?)", (identifier(), action, subject, now))


def csv_text(headers, records):
    def safe(value):
        if not isinstance(value, str):
            return value
        visible = normalize("NFKC", value)
        index = 0
        while index < len(visible) and (visible[index].isspace() or category(visible[index]) in ("Cc", "Cf")):
            index += 1
        if value.startswith(("\t", "\r", "\n")) or visible[index:].startswith(("=", "+", "-", "@")):
            return "'" + value
        return value

    output = StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(headers)
    writer.writerows(tuple(safe(value) for value in row) for row in records)
    return "\ufeff" + output.getvalue()

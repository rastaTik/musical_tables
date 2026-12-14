import json
import secrets
from datetime import date, timedelta

from business import LOCALES, Rejected, la_today

SERVICES = ("all", "custom", "boards", "seasonal", "weddings")
ACTIVE = ("confirmed", "awaiting_confirmation", "held")
REASONS = ("", "booked", "staff", "private", "holiday", "vacation", "other")


def services_for(flow, items):
    if flow != "boards":
        return (flow,)
    return tuple(service for service in ("boards", "seasonal") if any(
        ("campaign" in item) == (service == "seasonal") for item in items
    )) or ("boards",)


def order_services(order):
    items = json.loads(order["snapshot"])["items"] if order["flow"] == "boards" else []
    return services_for(order["flow"], items)


class Availability:
    def __init__(self, db, first, last, timestamp, exclude=""):
        bounds = (first, last)
        self.defaults = {row["service"]: row["capacity"] for row in db.execute("SELECT * FROM calendar_defaults")}
        self.legacy = {row["event_date"]: row["capacity"] for row in db.execute(
            "SELECT * FROM date_overrides WHERE event_date BETWEEN ? AND ?", bounds)}
        self.rules = {(row["event_date"], row["service"]): row for row in db.execute(
            "SELECT * FROM calendar_rules WHERE event_date BETWEEN ? AND ?", bounds)}
        self.orders = {}
        for row in db.execute(
            "SELECT id,event_date,flow,status,snapshot FROM orders WHERE event_date BETWEEN ? AND ? "
            "AND id <> ? AND (status IN ('confirmed','awaiting_confirmation','preparing','ready','out_for_delivery','setting_up','delivered','completed') OR (status='held' AND expires > ?)) "
            "ORDER BY created, id", (*bounds, exclude, timestamp),
        ):
            self.orders.setdefault(row["event_date"], []).append((row, order_services(row)))

    def summary(self, day, scope):
        rule = self.rules.get((day, scope))
        legacy = self.legacy.get(day) if scope == "all" else None
        limit = rule["capacity"] if rule and rule["capacity"] is not None else self.defaults[scope]
        if legacy is not None and legacy > 0 and (not rule or rule["capacity"] is None):
            limit = legacy
        closed = bool((rule and rule["closed"]) or legacy == 0)
        counts = dict.fromkeys(ACTIVE, 0)
        for order, services in self.orders.get(day, []):
            if scope == "all" or scope in services:
                counts[order["status"] if order["status"] in ACTIVE else "confirmed"] += 1
        return counts, limit, closed, 0 if closed else max(0, limit - sum(counts.values()))

    def remaining(self, day, services=()):
        return min(self.summary(day, scope)[3] for scope in ("all", *services))

    def closed(self, day, services):
        return any(self.summary(day, scope)[2] for scope in ("all", *services))

    def message(self, day, services, locale):
        for scope in ("all", *services):
            rule = self.rules.get((day, scope))
            if rule and rule["closed"]:
                messages = json.loads(rule["message"])
                message = messages.get(locale) or messages.get("en")
                if message:
                    return message
        return ""


def canonical_date(value):
    day = date.fromisoformat(value)
    if value != day.isoformat():
        raise Rejected("date")
    return day


def change(db, data, actor, timestamp):
    action, scope = data.get("operation"), data.get("service")
    if scope not in SERVICES or action not in ("defaults", "capacity", "block", "reopen"):
        raise Rejected("invalid")
    capacity = None
    if action == "defaults" or action == "capacity" and data.get("limit") not in ("", None):
        capacity = int(data["limit"])
        if not 0 <= capacity <= 100:
            raise Rejected("capacity")
    if action == "defaults":
        db.execute("UPDATE calendar_defaults SET capacity=?, modified=? WHERE service=?", (capacity, timestamp, scope))
        days = []
    else:
        start = canonical_date(data["date"])
        end = canonical_date(data["end"]) if data.get("end") else start
        today = la_today()
        if start <= today or not 0 <= (end - start).days <= 365:
            raise Rejected("date")
        days = {start + timedelta(days=offset) for offset in range((end - start).days + 1)}
        if data.get("selected"):
            if data.get("end") or len(data["selected"].split(",")) > 31:
                raise Rejected("date")
            days = {canonical_date(value) for value in data["selected"].split(",")}
            if min(days) <= today:
                raise Rejected("date")
        if action == "capacity" and len(days) != 1:
            raise Rejected("date")
        reason = data.get("reason", "") if action == "block" else ""
        messages = {locale: data.get("message_" + locale, "").strip() for locale in LOCALES} if action == "block" else {}
        if reason not in REASONS or any(len(value) > 250 for value in messages.values()):
            raise Rejected("invalid")
        days = [day.isoformat() for day in sorted(days)]
        if action == "block":
            current = Availability(db, days[0], days[-1], timestamp)
            if any(current.orders.get(day) for day in days) and data.get("acknowledged") != "1":
                raise Rejected("calendar_review")
        for day in days:
            if action == "capacity":
                db.execute("INSERT INTO calendar_rules VALUES (?,?,?,0,'','{}',?,?) ON CONFLICT(event_date,service) "
                           "DO UPDATE SET capacity=excluded.capacity, modified=excluded.modified",
                           (day, scope, capacity, timestamp, timestamp))
            else:
                db.execute("INSERT INTO calendar_rules VALUES (?,?,NULL,?,?,?,?,?) ON CONFLICT(event_date,service) "
                           "DO UPDATE SET closed=excluded.closed, reason=excluded.reason, message=excluded.message,"
                           " modified=excluded.modified",
                           (day, scope, int(action == "block"), reason, json.dumps(messages), timestamp, timestamp))
            if scope == "all":
                if action == "capacity":
                    db.execute("DELETE FROM date_overrides WHERE event_date=? AND capacity>0", (day,))
                elif action == "reopen":
                    db.execute("DELETE FROM date_overrides WHERE event_date=? AND capacity=0", (day,))
    subject = json.dumps({"actor": actor, "service": scope, "dates": days, "capacity": capacity})
    db.execute("INSERT INTO audits VALUES (?,?,?,?)", (secrets.token_hex(12), "calendar_" + action, subject, timestamp))

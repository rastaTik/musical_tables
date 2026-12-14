"""Install explicitly labeled fixture dates in a local development database."""

import json
import secrets
from datetime import timedelta

from booking_calendar import Availability, change
from business import DEVELOPMENT, eligible_date, la_today
import database
from database import migrate, transaction
from operations import now, record_payment, token_hash

SCENARIOS = ("global-block", "partial", "full", "wedding-only-block", "available")


def install():
    if not DEVELOPMENT or database.DATABASE_URL:
        raise SystemExit("Calendar fixtures are only available on local development SQLite.")
    migrate()
    today, timestamp = la_today(), now()
    with transaction(write=True) as db:
        previous = db.execute("SELECT * FROM calendar_fixtures ORDER BY event_date").fetchall()
        if previous:
            return {row["scenario"]: row["event_date"] for row in previous}
        first, last = today.isoformat(), (today + timedelta(days=365)).isoformat()
        availability = Availability(db, first, last, timestamp)
        occupied = {row["event_date"] for row in db.execute("SELECT DISTINCT event_date FROM orders")}
        occupied.update(availability.legacy)
        occupied.update(day for day, _ in availability.rules)
        days = [
            value for offset in range(1, 366)
            if (value := (today + timedelta(days=offset)).isoformat()) not in occupied
            and eligible_date("boards", value, today)
        ][:len(SCENARIOS)]
        if len(days) != len(SCENARIOS) or min(availability.defaults.values()) < 1:
            raise SystemExit("Fixture dates require five unused dates and positive default capacities.")
        for scenario, day in zip(SCENARIOS, days):
            db.execute("INSERT INTO calendar_fixtures VALUES (?,?)", (day, scenario))
            if scenario in ("global-block", "wedding-only-block"):
                change(db, {"date": day, "operation": "block",
                            "service": "all" if scenario == "global-block" else "weddings", "reason": "other",
                            "message_hy": "Փորձնական օրացույցի օրինակ։",
                            "message_en": "Development calendar fixture.",
                            "message_ru": "Тестовый пример календаря."}, "development-fixture", timestamp)
            elif scenario in ("partial", "full"):
                for service in ("all", "boards"):
                    change(db, {"date": day, "operation": "capacity", "service": service,
                                "limit": "2" if scenario == "partial" else "1"}, "development-fixture", timestamp)
                order_id = secrets.token_hex(12)
                snapshot = json.dumps({"items": [], "guests": None, "contacts": {
                    "name": "Development calendar fixture", "email": "calendar-fixture@example.test",
                    "phone": "555-0100", "address": "90012", "notes": "Synthetic test reservation."},
                    "demo_terms": 1, "totals": None})
                db.execute("INSERT INTO orders VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                           (order_id, token_hash(secrets.token_urlsafe(32)), "en", "boards", day, "held", "usd",
                            100, 10, "online", snapshot, timestamp, timestamp + 2400))
                if not record_payment(db, order_id, "mock-calendar-fixture-" + order_id, 10, "usd", timestamp):
                    raise RuntimeError("Fixture payment failed")
                db.execute("UPDATE orders SET status='confirmed' WHERE id=?", (order_id,))
        return dict(zip(SCENARIOS, days))


if __name__ == "__main__":
    for name, day in install().items():
        print(day, name)

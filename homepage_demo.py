"""Start the local, synthetic New Year preview on its own SQLite database."""
from datetime import timedelta
import json
import os
from pathlib import Path
import runpy


def seed():
    import database
    from business import la_today
    from seasonal import draft_campaign, localized, validate_campaign

    database.migrate()
    today = la_today()
    end = today + timedelta(days=7)
    image = "new-year-table.jpg"
    item = draft_campaign()
    item.update(id="new-year-preview", state="published", priority=-100, image=image,
                title=localized("Ամանորյա հավաքածու", "The New Year Collection", "Новогодняя коллекция"),
                description=localized("Տոնական սեղան՝ սեզոնային համերով, նախատեսված միասին վայելելու համար։",
                                      "A festive grazing table with seasonal flavors, made to share.",
                                      "Праздничный стол с сезонными угощениями, которыми приятно делиться."),
                display_start=today.isoformat(), order_start=today.isoformat(), display_end=end.isoformat(),
                order_end=end.isoformat(), fulfillment=[(end + timedelta(days=1)).isoformat()])
    item["hero"].update(image=image, mobile="new-year-table-mobile.jpg",
                        cta=localized("Պատվիրել հիմա", "Order now", "Заказать"),
                        label=localized("ՓՈՐՁՆԱԿԱՆ ԱՌԱՋԱՐԿ", "DEMO CAMPAIGN", "ДЕМОПРЕДЛОЖЕНИЕ"))
    name = localized("Տոնական տախտակ", "Celebration Board", "Праздничная доска")
    item["products"] = [dict(id="celebration-board", name=name, category="seasonal", summary=item["description"],
                             description=item["description"], ingredients=localized(), allergens=localized(),
                             photos=[image], available=True, visible=True, limit=10,
                             variants=[dict(id="standard", name=name, price=18500, serves=8, available=True)])]
    with database.transaction(write=True) as db:
        validate_campaign(db, item)
        db.execute("INSERT INTO seasonal_campaigns VALUES (?,?) ON CONFLICT(id) DO UPDATE "
                   "SET configuration=excluded.configuration", (item["id"], json.dumps(item, ensure_ascii=False)))


def main():
    path = Path(__file__).resolve().parent / "var" / "homepage-redesign" / "preview.sqlite3"
    os.environ.update(APP_ENV="development", PORT="8021", PUBLIC_URL="http://127.0.0.1:8021",
                      CUSTOMER_PUBLIC_URL="http://127.0.0.1:8021", CUSTOMER_SMTP_ENABLED="0",
                      CUSTOMER_SMTP_APPROVED="0", SQLITE_PATH=str(path))
    for key in ("DATABASE_URL", "STRIPE_SECRET_KEY", "STRIPE_WEBHOOK_SECRET", "ADMIN_SMTP_HOST", "ADMIN_SMTP_FROM"):
        os.environ.pop(key, None)
    seed()
    try:
        runpy.run_module("server", run_name="__main__")
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

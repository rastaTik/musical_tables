import json
import os
from datetime import datetime, timedelta, date
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
CATALOG = json.loads((ROOT / "catalog.json").read_text())
LOCALES = ("hy", "en", "ru")
CITIES = {"los-angeles": (6, "America/Los_Angeles"), "yerevan": (8, "Asia/Yerevan")}
APP_ENV = os.getenv("APP_ENV", "development")
STAGING = APP_ENV == "staging"
BETA = APP_ENV == "customer-beta"
DEVELOPMENT = APP_ENV == "development" or STAGING or BETA
SERVICE_ZIPS = set(os.getenv("SERVICE_ZIPS", "90012,90024,90028" if DEVELOPMENT else "").split(","))


class Rejected(ValueError):
    pass


def la_today():
    return datetime.now(ZoneInfo("America/Los_Angeles")).date()


def eligible_date(flow, value, today):
    try:
        day = date.fromisoformat(value)
    except (TypeError, ValueError):
        return False
    if value != day.isoformat() or not today < day <= today + timedelta(days=365):
        return False
    if flow == "seasonal":
        thanksgiving = date(day.year, 11, 1)
        thanksgiving += timedelta(days=(3 - thanksgiving.weekday()) % 7 + 21)
        return day == thanksgiving and thanksgiving - timedelta(days=30) <= today < thanksgiving
    return day.weekday() not in (0, 1)


def deposit_for(total, method):
    rates = {"online": 10, "cash": 30}
    if method not in rates:
        raise Rejected("payment")
    return (total * rates[method] + 50) // 100


def price_order(flow, body):
    if flow not in CATALOG:
        raise Rejected("invalid")
    if flow == "weddings":
        package = body.get("package")
        if package not in ("basic", "standard", "premium"):
            raise Rejected("items")
        items = [{"sku": package, "quantity": 1, "unit": CATALOG[flow][package]}]
        if body.get("caviar") is True:
            items.append({"sku": "caviar", "quantity": 1, "unit": CATALOG[flow]["caviar"]})
    else:
        items = []
        requested = body.get("order")
        if not isinstance(requested, dict):
            raise Rejected("items")
        for sku, choice in requested.items():
            if sku not in CATALOG[flow] or not isinstance(choice, dict):
                raise Rejected("items")
            quantity, size = choice.get("qty"), choice.get("size")
            if type(quantity) is not int or not 0 <= quantity <= 100:
                raise Rejected("items")
            if quantity == 0:
                continue
            variants = CATALOG[flow][sku]
            if type(size) is not int or not 0 <= size < len(variants):
                raise Rejected("items")
            items.append({"sku": sku, "variant": size, "quantity": quantity, "unit": variants[size]})
    if not items:
        raise Rejected("items")
    total = sum(item["quantity"] * item["unit"] for item in items)
    return items, total

"""Shared catalog and pricing for the standalone Signature Boards store."""
import json
import re

from business import CATALOG, LOCALES, ROOT, Rejected

SEED = ROOT / "board_catalog.json"
SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,47}")
IMAGE = re.compile(r"[a-z0-9_-]+\.(?:jpg|png)")
LEGACY_VARIANTS = ("small", "medium", "large")


def read_catalog(db):
    row = db.execute("SELECT configuration FROM board_catalog WHERE id = 1").fetchone()
    return json.loads(row["configuration"] if row else SEED.read_text())


def public_catalog(db):
    config = read_catalog(db)
    products = [item for item in config["products"] if item["visible"]]
    categories = [category for category in config["categories"]
                  if any(item["category"] == category["id"] for item in products)]
    return {**config, "products": products, "categories": categories}


def validate_catalog(config, image_allowed=None):
    image_allowed = image_allowed or (lambda photo: (ROOT / "public" / photo).is_file())
    def require(condition):
        if not condition:
            raise Rejected("Invalid catalog configuration")

    def integer(value, maximum, minimum=0):
        require(type(value) is int and minimum <= value <= maximum)

    def text(value, maximum, optional=False):
        require(isinstance(value, dict) and set(value) == set(LOCALES))
        require(all(isinstance(v, str) and len(v) <= maximum and (optional or v.strip()) for v in value.values()))

    def collection(values, maximum):
        require(isinstance(values, list) and len(values) <= maximum)
        identifiers = set()
        for value in values:
            require(isinstance(value, dict) and isinstance(value.get("id"), str) and SLUG.fullmatch(value["id"]))
            require(value["id"] not in identifiers)
            identifiers.add(value["id"])
        return identifiers

    require(isinstance(config, dict))
    integer(config["delivery_fee"], 100000)
    integer(config["tax_bps"], 10000)
    categories = collection(config["categories"], 30)
    collection(config["products"], 60)
    for category in config["categories"]:
        text(category["name"], 100)
    for item in config["products"]:
        require(isinstance(item["category"], str) and item["category"] in categories)
        require(type(item["visible"]) is bool and type(item["available"]) is bool)
        for field, limit in (("name", 100), ("summary", 250), ("description", 1000), ("ingredients", 500), ("allergens", 500)):
            text(item[field], limit, optional=field in ("ingredients", "allergens"))
        photos = item["photos"]
        require(isinstance(photos, list) and len(photos) <= 6)
        for photo in photos:
            require(isinstance(photo, str) and IMAGE.fullmatch(photo) and image_allowed(photo))
        collection(item["variants"], 12)
        require(bool(item["variants"]))
        for variant in item["variants"]:
            text(variant["name"], 60)
            integer(variant["price"], 1000000, 1)
            if variant["serves"] is not None:
                integer(variant["serves"], 1000, 1)
            require(type(variant["available"]) is bool)


def price_boards(config, body, seasonal_lookup=None):
    requested = body.get("items")
    if "items" not in body and isinstance(body.get("order"), dict):
        # Retain the previous booking API and existing reservation drafts.
        requested = []
        for sku, choice in body["order"].items():
            if sku not in CATALOG["boards"] or not isinstance(choice, dict):
                raise Rejected("items")
            quantity, size = choice.get("qty"), choice.get("size")
            if type(quantity) is int and quantity == 0:
                continue
            if type(size) is not int or not 0 <= size < len(LEGACY_VARIANTS):
                raise Rejected("items")
            requested.append({"sku": sku, "variant": LEGACY_VARIANTS[size], "quantity": quantity})
    if not isinstance(requested, list) or not 1 <= len(requested) <= 100:
        raise Rejected("items")
    products = {item["id"]: item for item in config["products"] if item["visible"] and item["available"]}
    items, seen, quantities = [], set(), {}
    locale = body["locale"]
    for line in requested:
        if not isinstance(line, dict):
            raise Rejected("items")
        sku, size, quantity = (line.get(key) for key in ("sku", "variant", "quantity"))
        if not isinstance(sku, str) or not isinstance(size, str) or type(quantity) is not int or not 1 <= quantity <= 100:
            raise Rejected("items")
        season, product = seasonal_lookup(sku) if seasonal_lookup and "~" in sku else (None, products.get(sku))
        quantities[sku] = quantities.get(sku, 0) + quantity
        if season and product and quantities[sku] > product["limit"]:
            raise Rejected("items")
        variant = next((entry for entry in product["variants"] if entry["id"] == size and entry["available"]), None) if product else None
        if not variant or (sku, size) in seen:
            raise Rejected("items")
        seen.add((sku, size))
        items.append({"sku": sku, "variant": size, "quantity": quantity, "unit": variant["price"],
                      "name": product["name"][locale], "size": variant["name"][locale],
                      "localized_name": product["name"], "localized_size": variant["name"]})
        if season:
            items[-1]["campaign"] = season["id"]
    subtotal = sum(item["quantity"] * item["unit"] for item in items)
    fee = config["delivery_fee"]
    tax = ((subtotal + fee) * config["tax_bps"] + 5000) // 10000
    totals = {"subtotal": subtotal, "fee": fee, "tax": tax, "total": subtotal + fee + tax}
    if "expected_total" in body and body["expected_total"] != totals["total"]:
        raise Rejected("price_changed")
    return items, totals

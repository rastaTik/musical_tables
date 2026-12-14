"""Date eligibility, media configuration and homepage promotion for seasonal campaigns."""
from contextlib import contextmanager
from copy import deepcopy
import json
import re
from datetime import date, timedelta

from board_catalog import IMAGE, SLUG, validate_catalog
from business import LOCALES, ROOT, Rejected, eligible_date

MEDIA = re.compile(r"campaign-[0-9a-f]{32}\.(?:png|jpg)")
HERO_ROLES = ("wedding", "boards", "default")
CTA_PATHS = {"", "catering", "catering/build-your-menu", "weddings", "signature-boards", "seasonal", "classes", "gallery", "contact", "shop"}


def localized(hy="", en="", ru=""):
    return dict(zip(LOCALES, (hy, en, ru)))


def slide(image, headline, description, cta, destination="", secondary=None):
    return dict(image=image, mobile="", focal=[50, 50], mobile_focal=[50, 50], headline=headline,
                description=description, label=localized(), cta=cta, secondary=secondary or localized(),
                destination=destination, visible=True)


DEFAULT_HERO = {
    "autoplay": True, "duration": 3000,
    "wedding": slide("gallery-outdoors.jpg",
                     localized("Ձեր ամենագեղեցիկ օրվա համար", "For your most beautiful day", "Для вашего самого красивого дня"),
                     localized("Հարսանեկան քեթրինգ և ձևավորված սեղաններ ձեր տոնակատարության համար։",
                               "Wedding catering and thoughtfully arranged tables for your celebration.",
                               "Свадебный кейтеринг и красиво оформленные столы для вашего торжества."),
                     localized("Դիտել հարսանեկան փաթեթները", "Explore wedding packages", "Смотреть свадебные пакеты"), "weddings"),
    "boards": slide("cheese.jpg",
                    localized("Գեղեցիկ հավաքույթների արվեստը", "The art of beautiful gatherings", "Искусство красивых встреч"),
                    localized("Պանրի, մրգերի, ապխտած ձկան և սուշիի տախտակներ։",
                              "Cheese, fruit, smoked fish and sushi boards for sharing.",
                              "Сырные и фруктовые доски, копчёная рыба и суши."),
                    localized("Դիտել տախտակները", "Explore Signature Boards", "Смотреть гастрономические доски"), "signature-boards"),
    "default": slide("hero.jpg",
                     localized("Հավաքվելու արվեստը", "The art of gathering", "Искусство собираться вместе"),
                     localized("Անհատական մենյուներ և ձևավորված սեղաններ՝ մտերիմ հավաքույթների ու մեծ տոնակատարությունների համար։",
                               "Bespoke menus and beautifully arranged tables for intimate gatherings and grand celebrations.",
                               "Индивидуальные меню и оформленные столы для камерных встреч и больших торжеств."),
                     localized("Կազմել մենյու", "Build your menu", "Составить меню"), "catering/build-your-menu"),
}

DEFAULT_HOMEPAGE = {
    "announcement": {"enabled": False, "text": localized()},
    "divisions": {
        "catering": {
            "image": "table.jpg",
            "description": localized("Անհատական մենյուներ և ձևավորված սեղաններ՝ մտերիմ հավաքույթներից մինչև հարսանիքներ։",
                                     "Bespoke menus and beautifully arranged tables, from intimate gatherings to weddings.",
                                     "Индивидуальные меню и оформленные столы для камерных встреч и свадеб."),
            "cta": localized("Բացահայտել քեյթրինգը", "Explore catering", "Посмотреть услуги кейтеринга"),
        },
        "classes": {
            "image": "gallery-grazing.jpg",
            "description": localized("Խոհարարական խմբային դասեր Լոս Անջելեսում և Երևանում։",
                                     "Hands-on culinary classes in Los Angeles and Yerevan.",
                                     "Практические кулинарные занятия в Лос-Анджелесе и Ереване."),
            "cta": localized("Դիտել դասընթացները", "Find a class", "Выбрать занятие"),
        },
        "shop": {
            "image": "fruit.jpg",
            "description": localized("Musical Tables-ի խանութը շուտով կբացվի։",
                                     "The Musical Tables shop is coming soon.",
                                     "Магазин Musical Tables скоро откроется."),
            "cta": localized("Այցելել խանութի էջ", "Visit the shop page", "На страницу магазина"),
        },
    },
}


def hero_config(db):
    row = db.execute("SELECT configuration FROM homepage_promotions WHERE id = 1").fetchone()
    return {**deepcopy(DEFAULT_HOMEPAGE), **(json.loads(row["configuration"]) if row else deepcopy(DEFAULT_HERO))}


def homepage_campaigns(campaigns):
    featured = [item for item in campaigns if item["status"] == "active" and item["promote"]
                and item["available_fulfillment"] and any(
                    product["available"] and any(variant["available"] for variant in product["variants"])
                    for product in item["products"])]
    # Each campaign gets one homepage placement.
    hero = next((item["id"] for item in featured if item["hero"]["visible"]), None)
    return {"hero": hero, "featured": [item["id"] for item in featured if item["id"] != hero]}


def campaign(db, slug):
    row = db.execute("SELECT configuration FROM seasonal_campaigns WHERE id = ?", (slug,)).fetchone()
    return json.loads(row["configuration"]) if row else None


def campaign_status(item, today):
    if item["state"] in ("draft", "archived"):
        return item["state"]
    if not item["enabled"]:
        return "disabled"
    day = today.isoformat()
    if day < item["display_start"]:
        return "scheduled"
    if day > item["display_end"]:
        return "expired"
    if day < item["order_start"]:
        return "coming"
    if day > item["order_end"] or not any(value > day for value in item["fulfillment"]):
        return "closed"
    return "active"


def public_campaigns(db, today):
    campaigns = [json.loads(row["configuration"]) for row in db.execute("SELECT configuration FROM seasonal_campaigns").fetchall()]
    return sorted((dict(item, status=status, products=[product for product in item["products"] if product["visible"]]) for item in campaigns
                   if (status := campaign_status(item, today)) in ("coming", "active", "closed")),
                  key=lambda item: (item["priority"], item["id"]))


def storefront(db, today):
    campaigns = public_campaigns(db, today)
    return {"campaigns": campaigns, "hero": hero_config(db), "today": today.isoformat()}


def require(condition, message):
    if not condition:
        raise Rejected(message)


def iso_date(value):
    try:
        day = date.fromisoformat(value)
        return day if day.isoformat() == value else None
    except (TypeError, ValueError):
        return None


def image_exists(db, name):
    if not isinstance(name, str):
        return False
    if MEDIA.fullmatch(name):
        return bool(db.execute("SELECT id FROM seasonal_media WHERE id = ?", (name,)).fetchone())
    return bool(IMAGE.fullmatch(name) and (ROOT / "public" / name).is_file() and name != "placeholder.png")


def validate_copy(value, maximum, required=False):
    require(isinstance(value, dict) and set(value) == set(LOCALES), "Provide separate hy, en and ru text")
    require(all(isinstance(text, str) and len(text) <= maximum and (not required or text.strip())
                for text in value.values()), "Invalid localized text")


def validate_slide(db, item, *, campaign_slide=False, published=True):
    for field, limit in (("headline", 140), ("description", 350), ("label", 80), ("cta", 65), ("secondary", 65)):
        validate_copy(item[field], limit, published and field in ("headline", "description", "cta"))
    require(type(item["visible"]) is bool, "Slide visibility must be true or false")
    for photo in ("image", "mobile"):
        value = item[photo]
        require(value == "" or image_exists(db, value), f"Unknown photograph in {photo}")
    for focal in ("focal", "mobile_focal"):
        value = item[focal]
        require(isinstance(value, list) and len(value) == 2 and
                all(type(point) is int and 0 <= point <= 100 for point in value), "Focal points are [x, y] percentages")
    if not campaign_slide:
        destination = item["destination"]
        require(isinstance(destination, str) and (destination in CTA_PATHS or
                (destination.startswith("seasonal/") and SLUG.fullmatch(destination[9:]))), "Choose an internal CTA destination")


def validate_hero(db, config):
    require(type(config["autoplay"]) is bool, "Autoplay must be true or false")
    require(type(config["duration"]) is int and 3000 <= config["duration"] <= 30000, "Duration must be 3000–30000 ms")
    for role in HERO_ROLES:
        item = config[role]
        validate_slide(db, item, published=item["visible"] or role == "default")
        require(not (item["visible"] or role == "default") or item["image"], f"Choose a photograph for the {role} slide")
    announcement = config.get("announcement")
    require(isinstance(announcement, dict) and set(announcement) == {"enabled", "text"}
            and type(announcement["enabled"]) is bool, "Invalid homepage announcement")
    validate_copy(announcement["text"], 160, announcement["enabled"])
    divisions = config.get("divisions")
    require(isinstance(divisions, dict) and set(divisions) == set(DEFAULT_HOMEPAGE["divisions"]),
            "Configure Catering, Classes and Shop")
    for division in divisions.values():
        require(isinstance(division, dict) and set(division) == {"image", "description", "cta"},
                "Each division needs a photograph, description and CTA")
        require(image_exists(db, division["image"]), "Choose a known photograph for each division")
        validate_copy(division["description"], 220, True)
        validate_copy(division["cta"], 65, True)


class CampaignValidation(Rejected):
    def __init__(self, field, message):
        super().__init__(message)
        self.field = field


@contextmanager
def campaign_field(field):
    try:
        yield
    except (Rejected, ValueError, KeyError, TypeError, AttributeError) as error:
        raise CampaignValidation(field, str(error)) from None


def validate_campaign(db, item):
    with campaign_field("advanced"):
        require(isinstance(item["id"], str) and SLUG.fullmatch(item["id"]) and item["id"] not in ("all", "boards"),
                "Use a unique lowercase campaign ID")
        require(item["state"] in ("draft", "published", "archived"), "Unknown publication state")
        require(type(item["enabled"]) is bool and type(item.setdefault("promote", True)) is bool, "Invalid visibility")
        require(type(item["priority"]) is int and -10000 <= item["priority"] <= 10000, "Invalid priority")
        validate_slide(db, item["hero"], campaign_slide=True, published=False)
    published = item["state"] == "published"
    with campaign_field("story"):
        validate_copy(item["title"], 120, published)
        validate_copy(item["description"], 1200, published)
    with campaign_field("image"):
        require(item["image"] == "" and not published or image_exists(db, item["image"]), "Select a campaign photograph")
    with campaign_field("schedule"):
        for first, last in (("display_start", "display_end"), ("order_start", "order_end")):
            start, end = iso_date(item[first]), iso_date(item[last])
            valid = (start or not published and item[first] == "") and (end or not published and item[last] == "")
            require(valid and (not start or not end or start <= end), f"Invalid date range: {first} / {last}")
        dates = item["fulfillment"]
        require(isinstance(dates, list) and len(dates) <= 366 and all(iso_date(value) for value in dates)
                and len(set(dates)) == len(dates), "Provide unique fulfillment dates")
        require(not published or (dates and min(dates) > item["order_start"]), "Provide fulfillment dates after ordering starts")
    with campaign_field("products"):
        products = item["products"]
        require(isinstance(products, list) and (products or not published), "Add at least one product to publish")
        category = {"id": "seasonal", "name": localized("Սեզոնային", "Seasonal", "Сезонные")}
        candidates = [dict(product, category="seasonal") for product in products]
        if not published:
            # Exercise the same shape and bounds, while permitting unfinished draft fields.
            for product in candidates:
                for field in ("name", "summary", "description"):
                    product[field] = draft_text(product[field])
                product["variants"] = [dict(variant, name=draft_text(variant["name"]),
                                            price=1 if type(variant["price"]) is int and variant["price"] == 0 else variant["price"])
                                       for variant in product["variants"]]
        validate_catalog({"delivery_fee": 0, "tax_bps": 0, "categories": [category], "products": candidates},
                         image_allowed=lambda name: image_exists(db, name))
        for product in products:
            limit = product.setdefault("limit", 100)
            require(type(limit) is int and 1 <= limit <= 100, "Quantity limit must be 1–100")
    item["fulfillment"] = sorted(dates)


def draft_text(value):
    return {locale: "Draft" if isinstance(text, str) and not text.strip() else text for locale, text in value.items()}


def draft_campaign():
    return dict(id="", state="draft", enabled=True, promote=True, priority=0,
                title=localized(), description=localized(), image="", display_start="", display_end="",
                order_start="", order_end="", fulfillment=[], hero=slide("", localized(), localized(), localized()),
                products=[])


def campaign_ids(lines):
    return sorted({line["sku"].split("~", 1)[0] for line in lines if "~" in line["sku"]})


def can_fulfill(day, today, campaigns, with_boards):
    value = iso_date(day)
    if not value or not today < value <= today + timedelta(days=365):
        return False
    if with_boards and not eligible_date("boards", day, today):
        return False
    return all(item and campaign_status(item, today) == "active" and day in item["fulfillment"] for item in campaigns)


def seasonal_line(db, sku, today):
    slug, key = sku.split("~", 1)
    if not (SLUG.fullmatch(slug) and SLUG.fullmatch(key)):
        raise Rejected("items")
    item = campaign(db, slug)
    if not item or campaign_status(item, today) != "active":
        raise Rejected("campaign_closed")
    return item, next((p for p in item["products"] if p["id"] == key and p["visible"] and p["available"]), None)

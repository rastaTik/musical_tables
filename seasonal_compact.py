"""Compact Seasonal Offer creation using the existing campaign model."""
from copy import deepcopy
import html
import json
import re

from business import LOCALES
from seasonal import CampaignValidation, draft_campaign, localized
from seasonal_admin_copy import LANGUAGE_NAMES, words

COPY = {
    "new": ("Նոր սեզոնային առաջարկ", "New Seasonal Offer", "Новое сезонное предложение"),
    "subtitle": ("Ստեղծեք և հրապարակեք ձեր առաջարկը։", "Create and publish your offer.", "Создайте и опубликуйте предложение."),
    "crumb": ("Նոր առաջարկ", "New Offer", "Новое предложение"),
    "name": ("Առաջարկի անվանումը", "Offer name", "Название предложения"),
    "description": ("Կարճ նկարագրություն", "Short description", "Краткое описание"),
    "image": ("Առաջարկի լուսանկարը", "Offer photograph", "Фотография предложения"),
    "selected": ("Ընտրված լուսանկար", "Selected photograph", "Выбранная фотография"),
    "replace": ("Փոխել նկարը", "Replace photo", "Заменить фото"),
    "priority": ("Առաջնահերթություն", "Priority", "Приоритет"),
    "first": ("Առաջին", "First", "Первый"),
    "start": ("Սկիզբ", "Start date", "Дата начала"),
    "end": ("Ավարտ", "End date", "Дата окончания"),
    "show": ("Ցուցադրել գլխավոր էջում", "Show on Homepage", "Показывать на главной"),
    "placement": ("Առաջարկը կհայտնվի Homepage Hero-ում՝ ըստ առաջնահերթության։",
                  "Eligible offers appear in the Homepage Hero by priority.",
                  "Доступные предложения появятся на главном баннере в порядке приоритета."),
    "cancel": ("Չեղարկել", "Cancel", "Отмена"),
    "publish": ("Հրապարակել առաջարկը", "Publish Offer", "Опубликовать предложение"),
    "confirm": ("Հաստատել և հրապարակել", "Confirm and publish", "Подтвердить и опубликовать"),
    "review": ("Թարգմանություններ և առաքում", "Translations and fulfillment", "Переводы и доставка"),
    "delivery": ("Հաստատել առաքման օրը", "Confirm fulfillment date", "Подтвердить дату доставки"),
    "menu": ("Ընտրացանկ", "Menu", "Меню"),
}


def text(locale):
    return {key: value[LOCALES.index(locale)] for key, value in COPY.items()}


def amount(value):
    if not isinstance(value, str):
        raise CampaignValidation("products", "Invalid price")
    if not value.strip():
        return 0
    match = re.fullmatch(r"(\d{1,5})(?:[.,](\d{1,2}))?", value.strip())
    if not match:
        raise CampaignValidation("products", "Invalid price")
    return int(match[1]) * 100 + int((match[2] or "").ljust(2, "0"))


def build_offer(payload, existing, publish):
    if not isinstance(payload, dict):
        raise ValueError("Invalid compact offer")
    offer = deepcopy(existing) if existing else draft_campaign()
    title, description = payload["title"], payload["description"]
    price = amount(payload["price"])
    start, end = payload["start"], payload["end"]
    proposed = (start, end)
    inherited = not existing or (offer["order_start"], offer["order_end"]) == (offer["display_start"], offer["display_end"])
    offer.update(compact_editor=True, title=title, description=description, image=payload["image"],
                 priority=payload["priority"], promote=payload["promote"], display_start=start, display_end=end)
    if inherited:
        offer["order_start"], offer["order_end"] = proposed
    days = payload["fulfillment"]
    if publish and not days:
        raise CampaignValidation("schedule", "Confirm a fulfillment date")
    offer["fulfillment"] = days
    if (existing and offer["products"] and
            (len(offer["products"]) != 1 or len(offer["products"][0]["variants"]) != 1)):
        raise CampaignValidation("products", "Existing product structure requires the full editor")
    if not offer["products"]:
        offer["products"] = [dict(id="offer", name=localized(), summary=localized(), description=localized(),
                                  ingredients=localized(), allergens=localized(), photos=[], limit=100,
                                  visible=True, available=True, variants=[dict(id="standard",
                                  name=localized("Ստանդարտ", "Standard", "Стандарт"), price=0, serves=None, available=True)])]
    product = offer["products"][0]
    if not existing or not product["photos"] or product["photos"] == [existing["image"]]:
        product["photos"] = [offer["image"]] if offer["image"] else []
    for field, source, new_copy, limit in (("name", "title", title, 100),
                                          ("summary", "description", description, 250),
                                          ("description", "description", description, 1000)):
        if not existing or product[field] == {key: existing[source][key][:limit] for key in LOCALES}:
            product[field] = {key: new_copy[key][:limit] for key in LOCALES}
    product["variants"][0]["price"] = price
    return offer


def simple_offer(item):
    products = item["products"]
    return (not products and item["state"] == "draft" or
            len(products) == 1 and len(products[0]["variants"]) == 1)


def page(locale, item, identity, files, result=""):
    from admin_portal import layout, tr

    t, common = text(locale), words(locale)
    e = html.escape
    back = f"/admin/seasonal?lang={locale}"
    title = t["new"] if identity == "new" else common["edit_offer"]
    crumb_locale = "en" if locale == "hy" else locale
    crumb = text(crumb_locale)["crumb"] if identity == "new" else words(crumb_locale)["edit"]
    badge = {"draft": "Draft", "published": common["published"].rstrip("."), "archived": common["archived"]}[item["state"]]
    variant = item["products"][0]["variants"][0] if item["products"] else None
    cents = variant["price"] if variant else 0
    values = {"title": item["title"], "description": item["description"], "image": item["image"],
              "price": f"{cents // 100}.{cents % 100:02d}" if cents % 100 else str(cents // 100) if cents else "",
              "priority": item["priority"] if identity != "new" else 1, "start": item["display_start"], "end": item["display_end"],
              "promote": item["promote"], "fulfillment": item["fulfillment"],
              "customOrderStart": item["order_start"] if
              (item["order_start"], item["order_end"]) != (item["display_start"], item["display_end"]) else ""}
    data = json.dumps(dict(values=values, copy=t, common=common, languages=LANGUAGE_NAMES,
                           locale=locale, identity=identity, files=files), ensure_ascii=False).replace("<", r"\u003c")
    priorities = ((values["priority"],) + tuple(n for n in range(1, 11) if n != values["priority"]))
    options = "".join(f'<option value="{n}">{n}{(" — " + t["first"]) if n == 1 else ""}</option>' for n in priorities)
    languages = " ".join(f'<a href="/admin/seasonal/{identity}?lang={code}" lang="{code}">{name}</a>'
                         for code, name in LANGUAGE_NAMES.items())
    status = ""
    if result in ("saved", "published"):
        status = f'<p class="offer-message" role="status">{common[result]}'
        if result == "published":
            status += f' <a href="/{locale}/">{common["view_home"]}</a>'
        status += '</p>'

    def field(key, label, control):
        return f'<label class="offer-field" for="offer-{key}"><span>{label}</span>{control}</label>'

    def date_field(key):
        control = (f'<span class="offer-date"><input type="date" id="offer-{key}" name="{key}">'
                   '<span aria-hidden="true" class="offer-date-face"><i></i><output>—</output><b></b></span></span>')
        return field(key, t[key], control)

    photo = (f'<section class="offer-photo"><h2><i aria-hidden="true"></i>{t["image"]}</h2>'
             '<div class="offer-photo-preview"><img id="offer-image" alt="" hidden>'
             f'<button type="button" id="offer-empty">{common["choose"]}</button></div>'
             f'<div class="offer-photo-bar"><span id="offer-photo-state">{t["selected"]}</span>'
             f'<button type="button" id="offer-replace"><i aria-hidden="true">⇧</i> {t["replace"]}</button></div></section>')
    fields = (field("title", t["name"], '<input id="offer-title" name="title" maxlength="120">') +
              field("description", t["description"], '<textarea id="offer-description" name="description" maxlength="1200" rows="2"></textarea>') +
              '<div class="offer-pair">' + field("price", common["price"], '<input id="offer-price" name="price" inputmode="decimal">') +
              field("priority", t["priority"], f'<select id="offer-priority" name="priority">{options}</select>') + '</div>' +
              '<div class="offer-pair">' + date_field("start") + date_field("end") + '</div>')
    toggle = (f'<label class="offer-visibility"><span class="offer-globe" aria-hidden="true"><i></i></span>'
              f'<span class="offer-visibility-copy"><strong>{t["show"]}</strong><span>{t["placement"]}</span></span>'
              '<input type="checkbox" name="promote" id="offer-promote" role="switch"></label>')
    header = (f'<header class="offer-top"><details><summary aria-label="{t["menu"]}"><i></i></summary><nav>'
              f'<a href="{back}">{common["heading"]}</a>{languages}</nav></details>'
              f'<a class="offer-brand" href="/admin">Musical Tables</a>'
              f'<a class="offer-bell" href="/admin/notifications" aria-label="{e(tr(locale, "notifications"))}"><i></i></a>'
              '<a class="offer-avatar" href="/admin" aria-label="Admin">A</a></header>')
    body = ('<link rel="stylesheet" href="/seasonal-compact.css">' + header + '<main class="offer-page">'
            f'<nav class="offer-crumb" aria-label="Breadcrumb" lang="{crumb_locale}"><a href="/admin">Admin</a><span>/</span>'
            f'<a href="{back}">{words(crumb_locale)["heading"]}</a><span>/</span><span aria-current="page">{crumb}</span></nav>'
            f'<div class="offer-heading"><div><h1>{title}</h1><p>{t["subtitle"]}</p></div><span class="offer-badge">{badge}</span></div>'
            + status + f'<form id="compact-offer"><div class="offer-card">{photo}{fields}{toggle}</div>'
            '<p id="offer-error" class="offer-error" role="alert" hidden></p>'
            f'<div class="offer-actions"><a href="{back}">{t["cancel"]}</a>'
            f'<button type="submit" name="intent" value="save">{common["save_draft"] if item["state"] == "draft" else common["save"]}</button>'
            f'<button type="submit" name="intent" value="publish">{t["publish"]}</button></div></form>'
            '<dialog id="offer-photos"></dialog><dialog id="offer-review"></dialog></main>'
            f'<script type="application/json" id="compact-offer-data">{data}</script>'
            '<script src="/seasonal-compact.js" defer></script>')
    return layout(locale, title, body, "seasonal-compact-page")

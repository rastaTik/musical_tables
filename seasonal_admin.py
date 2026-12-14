"""Seasonal campaign and homepage administration views."""
import base64
import html
import json
import secrets
from io import BytesIO
import re

from PIL import Image, ImageOps

from business import ROOT, Rejected, la_today
from seasonal import campaign, campaign_status, draft_campaign, localized
from seasonal_admin_copy import LANGUAGE_NAMES, words
from seasonal_compact import simple_offer

STATUSES = {
    "draft": "Draft", "scheduled": "Scheduled", "active": "Active", "coming": "Ordering Not Started",
    "closed": "Orders Closed", "expired": "Expired", "disabled": "Disabled", "archived": "Archived",
}


def uploader():
    return ('<section class="notice"><h2>Photographs</h2>'
            '<p>Upload a JPEG or PNG up to 8 MB, then use the returned filename in the image fields below.</p>'
            '<label>Choose a photo<input id="promotion-file" type="file" accept="image/jpeg,image/png"></label>'
            '<button id="promotion-upload" type="button" class="button outline">Upload photo</button> <a href="/admin/media">Հայերեն · Image library · Фотографии</a> '
            '<output id="promotion-media" role="status"></output></section><script src="/promotions-admin.js" defer></script>')


def editor(config, action, help_text, files):
    options = "".join(f'<option value="{html.escape(name, quote=True)}"></option>' for name in files)
    return (uploader() + f'<datalist id="promotion-photos">{options}</datalist>'
            f'<details><summary>Available photographs</summary><p>{html.escape(", ".join(files))}</p></details>'
            f'<p>{help_text}</p><form method="post" action="{action}">'
            '<label>Configuration <textarea name="configuration" rows="30" spellcheck="false" required>'
            + html.escape(json.dumps(config, indent=2, ensure_ascii=False)) +
            '</textarea></label><button class="button primary">Save changes</button></form>')


def stylesheet():
    return '<link rel="stylesheet" href="/seasonal-admin.css">'


def campaign_title(item, locale, copy):
    return item["title"].get(locale) or item["title"].get("en") or copy["untitled"]


def price_range(item, fallback):
    prices = [variant["price"] for product in item["products"] if product["visible"] and product["available"]
              for variant in product["variants"] if variant["available"] and variant["price"] > 0]
    if not prices:
        return fallback

    def amount(cents):
        return f"USD {cents // 100:,}.{cents % 100:02}"

    return amount(min(prices)) + (f" – {amount(max(prices))}" if min(prices) != max(prices) else "")


def campaign_list(campaigns, today, locale, filters, hero_id):
    copy = words(locale)
    rows = []
    query = filters.get("q", "")[:120].strip()
    selected = filters.get("status", "")
    effective = [(campaign_status(item, today), item) for item in campaigns]
    counts = "".join(f'<div><dt>{copy[key]}</dt><dd>{sum(state == key for state, _ in effective)}</dd></div>'
                     for key in ("active", "scheduled", "draft", "expired"))
    options = "".join(f'<option value="{key}"{" selected" if key == selected else ""}>{copy[key or "all"]}</option>'
                      for key in ("", *STATUSES))
    def link(path, text, advanced=False):
        suffix = "&amp;editor=advanced" if advanced else ""
        return f'<a class="button outline" href="{path}?lang={locale}{suffix}">{text}</a>'

    for state, item in sorted(effective, key=lambda pair: (pair[1]["priority"], pair[1]["id"])):
        if selected and selected != state or query and not any(query.casefold() in s.casefold() for s in item["title"].values()):
            continue
        key = item["id"]
        path = f"/admin/seasonal/{key}"
        title = html.escape(campaign_title(item, locale, copy))
        photo = f'<img src="/{html.escape(item["image"], quote=True)}" alt="" loading="lazy">' if item["image"] else ""
        show = (copy["hero_now"] if key == hero_id else copy["featured"] if item.get("promote", True) else "")
        date_range = " – ".join(date for date in (item["display_start"], item["display_end"]) if date) or copy["not_set"]
        primary = ("unpublish" if item["state"] == "published" else
                   "restore" if item["state"] == "archived" else "publish")
        action = f'<button class="button outline" name="action" value="{primary}">{copy[primary]}</button>'
        extra = ""
        if item["state"] == "published":
            toggle = copy["disable" if item["enabled"] else "activate"]
            extra = (f'<details class="seasonal-manage"><summary>{copy["advanced"]}</summary>'
                     f'<button class="button outline" name="action" value="toggle">{toggle}</button>'
                     f'<button class="button outline" name="action" value="archive">{copy["archive"]}</button></details>')
        rows.append(
            f'<article class="seasonal-offer"><div class="seasonal-thumb">{photo}</div>'
            f'<div class="seasonal-offer-body"><div class="seasonal-badges"><span data-status="{state}">{copy[state]}</span>'
            + (f'<span>{show}</span>' if show else '') + f'</div><h2>{title}</h2>'
            f'<p><strong>{price_range(item, copy["not_set"])}</strong></p><p>{copy["display"]} · {html.escape(date_range)}</p>'
            f'<form method="post" action="{path}/action?lang={locale}" class="seasonal-actions">'
            + (link(path, copy["edit"]) if simple_offer(item) else "")
            + link(path, copy["advanced_edit"], advanced=True) + link(path + "/preview", copy["preview"]) +
            f'<button class="button outline" name="action" value="duplicate">{copy["duplicate"]}</button>{action}{extra}'
            '</form></div></article>')
    return (stylesheet() + '<section class="seasonal-dashboard">'
            f'<a class="button primary seasonal-create" href="/admin/seasonal/new?lang={locale}">{copy["create"]}</a>'
            f'<dl class="seasonal-counts">{counts}</dl>'
            f'<form class="seasonal-filters" action="/admin/seasonal"><input type="hidden" name="lang" value="{locale}">'
            f'<label>{copy["search"]}<input type="search" name="q" value="{html.escape(query, quote=True)}"></label>'
            f'<label>{copy["status"]}<select name="status">{options}</select></label>'
            f'<button class="button outline">{copy["filter"]}</button></form>'
            + ("".join(rows) or f'<p class="seasonal-empty">{copy["empty"]}</p>') + '</section>')


def campaign_editor(item, identity, files, catalog, locale, result="", issue=""):
    copy = words(locale)
    config = json.dumps({"item": item, "identity": identity, "files": files, "catalog": catalog,
                         "copy": copy, "languages": LANGUAGE_NAMES, "locale": locale, "issue": issue},
                        ensure_ascii=False).replace("<", r"\u003c")
    message = ""
    if result in ("saved", "published", "unpublished"):
        links = ""
        if result == "published":
            links = f' <a href="/{locale}/">{copy["view_home"]}</a>'
            if campaign_status(item, la_today()) in ("coming", "active", "closed"):
                links = f' <a href="/{locale}/seasonal/{identity}">{copy["view"]}</a>' + links
        message = f'<p class="seasonal-success" role="status">{copy[result]}{links}</p>'
    templates = (f'<div class="seasonal-templates"><a href="/admin/seasonal/new-year-template?lang={locale}&amp;editor=advanced">{copy["new_year"]}</a>'
                 f'<a href="/admin/seasonal/thanksgiving-template?lang={locale}&amp;editor=advanced">{copy["thanksgiving"]}</a></div>'
                 if identity == "new" else "")
    return (stylesheet() + f'<p><a class="back-link" href="/admin/seasonal?lang={locale}">{copy["back"]}</a></p>'
            + message + templates + '<div id="seasonal-editor"></div>'
            f'<script id="seasonal-editor-data" type="application/json">{config}</script>'
            '<script src="/seasonal-editor.js" defer></script>')


def next_campaign_id(db, title):
    english = title.get("en", "") if isinstance(title, dict) else ""
    english = english if isinstance(english, str) else ""
    base = re.sub(r"[^a-z0-9]+", "-", english.lower()).strip("-")[:30].rstrip("-") or "offer"
    while True:
        key = base + "-" + secrets.token_hex(5)
        if not campaign(db, key):
            return key


def preview_data(item, config, today, locale):
    copy = words(locale)
    preview = dict(item, status="preview", title={key: val or copy["untitled"] for key, val in item["title"].items()})
    preview["image"] = item["image"] or config["default"]["image"]
    return {"campaigns": [preview], "hero": config, "today": today.isoformat(),
            "homepage_campaigns": {"hero": item["id"], "featured": []},
            "preview_home": copy["preview_badge"]}


def example_campaign(key):
    item = draft_campaign()
    variant = dict(id="standard", name=localized("Ստանդարտ", "Standard", "Стандарт"), price=0, serves=None, available=True)
    appetizers = ("appetizers", localized("Տոնական նախուտեստներ", "Festive Appetizers", "Праздничные закуски"))
    if key == "thanksgiving":
        title = localized("Գոհաբանության օրվա հավաքածու", "Thanksgiving Collection", "Коллекция ко Дню благодарения")
        examples = [("turkey", localized("Ամբողջական տապակած հնդկահավ", "Whole Roasted Turkey", "Запечённая индейка целиком")), appetizers]
    else:
        title = localized("Ամանորյա հավաքածու", "New Year Collection", "Новогодняя коллекция")
        examples = [
            ("blinchiki", localized("Բլինչիկներ", "Blinchiki", "Блинчики")),
            ("ishli-kufta", localized("Իշլի քյուֆթա", "Ishli Kufta", "Ишли кюфта")),
            ("roasted-pork-leg", localized("Տապակած խոզի բուդ", "Roasted Pork Leg", "Запечённый свиной окорок")),
            appetizers,
        ]
    item.update(id=key, title=title, products=[
        dict(id=sku, name=name, summary=localized(), description=localized(), ingredients=localized(),
             allergens=localized(), photos=[], visible=True, available=True, limit=25, variants=[variant])
        for sku, name in examples
    ])
    return item


def files_for(db):
    public = sorted(path.name for path in (ROOT / "public").iterdir()
                    if path.suffix in (".jpg", ".png") and path.name != "placeholder.png")
    uploads = [row["id"] for row in db.execute("SELECT id FROM seasonal_media ORDER BY id").fetchall()]
    return public + uploads


def normalize_media(raw, media_type):
    format_name = {"image/jpeg": "JPEG", "image/png": "PNG"}.get(media_type)
    error = "Upload a valid single-frame JPEG or PNG up to 32 megapixels."
    if not format_name:
        raise Rejected(error)
    try:
        with Image.open(BytesIO(raw), formats=[format_name]) as image:
            width, height = image.size
            if not (0 < width <= 8000 and 0 < height <= 8000 and width * height <= 32000000):
                raise Rejected(error)
            if image.is_animated:
                raise Rejected(error)
            image.verify()
        with Image.open(BytesIO(raw), formats=[format_name]) as image:
            oriented = ImageOps.exif_transpose(image)
            mode = "RGBA" if format_name == "PNG" else "RGB"
            clean = oriented.convert(mode)
            clean.thumbnail((2400, 2400), Image.Resampling.LANCZOS)
            clean.info.clear()
            output = BytesIO()
            settings = {"quality": 88, "optimize": True} if format_name == "JPEG" else {}
            clean.save(output, format_name, **settings)
            result = output.getvalue()
            if len(result) > 8388608:
                raise Rejected(error)
            return result
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise Rejected(error) from None


def store_media(db, normalized, media_type):
    suffix = ".jpg" if media_type == "image/jpeg" else ".png"
    name = "campaign-" + secrets.token_hex(16) + suffix
    db.execute("INSERT INTO seasonal_media VALUES (?,?,?)", (name, media_type, base64.b64encode(normalized).decode("ascii")))
    return name

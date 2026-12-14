"""A4 invoice layout and localized text."""

import base64
import os
from datetime import date, datetime
from functools import lru_cache
from html import escape
from io import BytesIO
from pathlib import Path
from zoneinfo import ZoneInfo

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle

from business import LOCALES
from calendar_admin import label as service_label
from payment_admin import amount, tr as payment_label

COPY = {
    "invoices": ("Հաշիվներ", "Invoices", "Счета"),
    "preliminary": ("Նախնական հաշիվ", "Preliminary invoice", "Предварительный счёт"),
    "final": ("Վերջնական հաշիվ", "Final invoice", "Окончательный счёт"),
    "paid": ("Ամբողջությամբ վճարված հաշիվ", "Paid in full invoice", "Счёт полностью оплачен"),
    "correction": ("Հաշվի ուղղում՝ վերադարձ", "Invoice correction — refund", "Корректировка счёта — возврат"),
    "test": ("ՓՈՐՁՆԱԿԱՆ ՓԱՍՏԱԹՈՒՂԹ", "DEVELOPMENT · TEST DOCUMENT", "ТЕСТОВЫЙ ДОКУМЕНТ"),
    "test_note": ("Առևտրային վճարման համար չէ", "Not for commercial use", "Для тестирования"),
    "number": ("Հաշվի համար", "Invoice number", "Номер счёта"),
    "order": ("Պատվերի համար", "Order reference", "Номер заказа"),
    "version": ("Տարբերակ", "Version", "Версия"),
    "revision": ("Գնի տարբերակ", "Pricing revision", "Версия цены"),
    "issue_date": ("Կազմման ամսաթիվ", "Issue date", "Дата выставления"),
    "event_date": ("Միջոցառման ամսաթիվ", "Event date", "Дата мероприятия"),
    "customer": ("Հաճախորդ", "Customer", "Клиент"),
    "email": ("Էլ․ փոստ", "Email", "Эл. почта"),
    "phone": ("Հեռախոս", "Phone", "Телефон"),
    "address": ("Միջոցառման հասցե", "Event address", "Адрес мероприятия"),
    "item": ("Ապրանք կամ փաթեթ", "Item or package", "Позиция или пакет"),
    "size": ("Չափ", "Size", "Размер"),
    "quantity": ("Քանակ", "Qty", "Кол-во"),
    "unit": ("Միավորի գին", "Unit price", "Цена за ед."),
    "subtotal": ("Ենթագումար", "Subtotal", "Подытог"),
    "delivery": ("Առաքում", "Delivery", "Доставка"),
    "tax": ("Հարկ", "Tax", "Налог"),
    "adjustment": ("Գնային ճշգրտում", "Pricing adjustment", "Корректировка цены"),
    "total": ("Ընդհանուր գումար", "Order total", "Сумма заказа"),
    "initial_deposit": ("Սկզբնական պահանջվող կանխավճար", "Original required deposit", "Исходная предоплата"),
    "current_refund": ("Այս ուղղման վերադարձը", "Refund on this correction", "Возврат по этой корректировке"),
    "net": ("Զուտ ստացված վճարումներ", "Net settled payments", "Чистая сумма оплат"),
    "method": ("Վճարման եղանակ", "Payment method", "Способ оплаты"),
    "online_instructions": ("Մնացորդը վճարեք պատվերի էջից՝ հաստատումից հետո։", "Pay any outstanding balance from the private order page after confirmation.", "Оплатите остаток на закрытой странице заказа после подтверждения."),
    "cash_instructions": ("Մնացորդը վճարեք կանխիկ առաքման պահին։", "Pay any outstanding balance in cash on delivery.", "Оплатите остаток наличными при доставке."),
    "tracking": ("Բացել պատվերի անձնական էջը", "Open your private order page", "Открыть закрытую страницу заказа"),
    "footer": ("Պահեք այս փաստաթուղթը ձեր գրանցումների համար։", "Please keep this document for your records.", "Сохраните этот документ для своих записей."),
    "cheese": ("Պանրի տախտակ", "Cheese board", "Сырная доска"),
    "fruit": ("Մրգերի տախտակ", "Fruit board", "Фруктовая доска"),
    "fish": ("Ապխտած ձկան տախտակ", "Smoked fish board", "Рыбная доска"),
    "sushi": ("Սուշիի տախտակ", "Sushi board", "Суши-сет"),
    "salad": ("Սեզոնային աղցան", "Seasonal salad", "Сезонный салат"),
    "sides": ("Տաք ուտեստների տեսականի", "Hot side dish selection", "Ассорти горячих гарниров"),
    "turkey": ("Տապակած հնդկահավ", "Roast turkey", "Запечённая индейка"),
    "side": ("Տոնական խավարտ", "Holiday side dish", "Праздничный гарнир"),
    "basic": ("Հիմնական փաթեթ", "Basic package", "Базовый пакет"),
    "standard": ("Ստանդարտ փաթեթ", "Standard package", "Стандартный пакет"),
    "premium": ("Պրեմիում փաթեթ", "Premium package", "Премиум-пакет"),
    "caviar": ("Սև խավիար", "Black caviar", "Чёрная икра"),
    "small": ("Փոքր", "Small", "Малый"),
    "medium": ("Միջին", "Medium", "Средний"),
    "large": ("Մեծ", "Large", "Большой"),
    "turkey_size": ("8–10 անձ", "8–10 guests", "8–10 персон"),
}

GREEN = colors.HexColor("#203B32")
IVORY = colors.HexColor("#F7F4ED")
GOLD = colors.HexColor("#B49765")


def tr(locale, key):
    return COPY[key][LOCALES.index(locale)] if key in COPY else payment_label(locale, key)


def local_date(locale, value):
    if locale == "en":
        return f"{value.strftime('%b')} {value.day}, {value.year}"
    return value.strftime("%d.%m.%Y")


@lru_cache(maxsize=1)
def font():
    candidates = (os.getenv("INVOICE_FONT_PATH"), "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                  "/Library/Fonts/Arial Unicode.ttf", "/System/Library/Fonts/Supplemental/Arial Unicode.ttf")
    path = next((candidate for candidate in candidates if candidate and Path(candidate).is_file()), None)
    if not path:
        raise FileNotFoundError("Set INVOICE_FONT_PATH to a Unicode TTF")
    face = TTFont("InvoiceUnicode", path)
    if any(ord(char) not in face.face.charWidths for char in "ՀայերենРусскийEnglish"):
        raise ValueError("Invoice font requires Armenian, Cyrillic and Latin glyphs")
    pdfmetrics.registerFont(face)
    return face.fontName


def item_labels(locale, item):
    sku = item["sku"]
    variant = item.get("variant")
    if sku == "turkey" and variant == 0:
        size = tr(locale, "turkey_size")
    elif type(variant) is int and 0 <= variant <= 2:
        size = tr(locale, ("small", "medium", "large")[variant])
    else:
        size = tr(locale, variant) if variant else "—"
    return item.get("name") or tr(locale, sku), item.get("size") or size


def render(invoice, snap, link=""):
    locale, currency = invoice["locale"], snap["currency"]
    t = lambda key: tr(locale, key)
    money = lambda value: amount(value, currency)
    name = font()
    # Arial Unicode's Armenian glyphs sit lower and smaller at the same nominal size.
    extra = 1.25 if locale == "hy" else 0
    regular = ParagraphStyle("body", fontName=name, fontSize=9 + extra, leading=13 + extra, textColor=GREEN, splitLongWords=True)
    small = ParagraphStyle("small", parent=regular, fontSize=8 + extra, leading=11 + extra)
    header = ParagraphStyle("thead", parent=small, textColor=colors.white)
    right = ParagraphStyle("numeric", parent=small, alignment=2)
    title = ParagraphStyle("title", parent=regular, fontSize=24, leading=31)
    subtitle = ParagraphStyle("subtitle", parent=regular, fontSize=12 + extra, leading=16 + extra)

    def p(value, style=regular):
        value = "".join(char for char in str(value) if char in "\n\t" or ord(char) >= 32)
        return Paragraph(escape(value).replace("\n", "<br/>"), style)

    def pairs(entries):
        table = LongTable([[p(label, small), p(value)] for label, value in entries], colWidths=[170, 333], splitInRow=1)
        table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("ROWBACKGROUNDS", (0, 0), (-1, -1), [IVORY, colors.white])]))
        return table

    output = BytesIO()
    doc = SimpleDocTemplate(output, pagesize=A4, leftMargin=46, rightMargin=46, topMargin=58, bottomMargin=60,
                            title=f"{t(invoice['kind'])} | {invoice['number']}", author="Musical Tables")
    job_date = datetime.fromtimestamp(invoice["created"], ZoneInfo("America/Los_Angeles")).date()

    def frame(canvas, page):
        w, h = A4
        canvas.setStrokeColor(GOLD)
        canvas.line(46, h - 43, w - 46, h - 43)
        canvas.line(46, 46, w - 46, 46)
        canvas.setFont(name, 8 + extra)
        canvas.setFillColor(GREEN)
        canvas.drawString(46, 31, t("footer"))
        canvas.drawRightString(w - 46, 31, str(page.page))
        if snap["test"]:
            canvas.drawString(46, h - 33, t("test"))

    story = []
    if snap["logo"]:
        logo = Image(BytesIO(base64.b64decode(snap["logo"])))
        scale = min(145 / logo.imageWidth, 60 / logo.imageHeight)
        logo.drawWidth, logo.drawHeight = logo.imageWidth * scale, logo.imageHeight * scale
        logo.hAlign = "LEFT"
        story.append(logo)
    story.extend([p("Musical Tables", title), p(t(invoice["kind"]), subtitle), Spacer(1, 10)])
    if snap["test"]:
        story.append(p(t("test_note"), small))
    if snap["business_contact"]:
        story.extend([p(snap["business_contact"], small), Spacer(1, 8)])
    metadata = [(t("number"), invoice["number"]), (t("version"), invoice["version"]),
                (t("revision"), invoice["revision"]), (t("issue_date"), local_date(locale, job_date)),
                (t("order"), snap["order"]), (t("event_date"), local_date(locale, date.fromisoformat(snap["event_date"]))),
                (t("service"), ", ".join(service_label(locale, scope) for scope in snap["services"]))]
    if snap["guests"]:
        metadata.append((t("guests"), snap["guests"]))
    metadata.extend((t(label), snap["customer"].get(field) or "—")
                    for label, field in (("customer", "name"), ("email", "email"), ("phone", "phone"), ("address", "address")))
    story.extend([pairs(metadata), Spacer(1, 14)])
    rows = [[p(t(key), header) for key in ("item", "size", "quantity", "unit", "subtotal")]]
    subtotal = 0
    for item in snap["items"]:
        label, size = item_labels(locale, item)
        line_total = item["quantity"] * item["unit"]
        subtotal += line_total
        rows.append([p(label), p(size, small), p(item["quantity"], right), p(money(item["unit"]), right), p(money(line_total), right)])
    lines = LongTable(rows, colWidths=[216, 92, 45, 75, 75], repeatRows=1, splitInRow=1)
    lines.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), GREEN), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [IVORY, colors.white]),
                                ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    story.extend([lines, Spacer(1, 14)])
    breakdown = snap["breakdown"] or {}
    total_parts = [("subtotal", subtotal)]
    for label, key in (("delivery", "fee"), ("tax", "tax")):
        if key in breakdown:
            total_parts.append((label, breakdown[key]))
    adjustment = snap["total"] - sum(value for _, value in total_parts)
    if adjustment:
        total_parts.append(("adjustment", adjustment))
    total_parts.extend((key, snap[field]) for key, field in (("estimate", "estimate"), ("total", "total"),
        ("initial_deposit", "initial_deposit"), ("deposit_actual", "deposits"), ("received", "received"), ("refunds", "refunds")))
    total_parts.extend([("net", snap["received"] - snap["refunds"]), ("outstanding", snap["outstanding"])])
    financial = [(t(key), money(value)) for key, value in total_parts]
    if snap.get("refund_entry"):
        refund = snap["refund_entry"]
        financial.append((t("current_refund"), amount(refund["amount"], refund["currency"])))
    financial.extend(((t("method"), t("online" if snap["method"] == "online" else "cash_method")),
                      (t("payment_status"), t("paid_in_full" if invoice["kind"] == "paid" else snap["payment"])),
                      (t("order_status"), t(snap["order_status"])), (t("booking_status"), t(snap["booking"]))))
    story.extend([pairs(financial), Spacer(1, 10)])
    if snap["outstanding"] > 0 and snap["payment"] != "requires_review" and snap["order_status"] != "cancelled":
        story.append(p(t("online_instructions" if snap["method"] == "online" else "cash_instructions")))
    if link:
        story.append(Paragraph(f'<link href="{escape(link, quote=True)}">{escape(t("tracking"))}</link>', regular))
    doc.build(story, onFirstPage=frame, onLaterPages=frame)
    return output.getvalue()

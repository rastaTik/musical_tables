"""Localized customer-safe projection of orders, ledger and recorded events."""

import hashlib
import json
import os
import secrets
from datetime import date, datetime
from html import escape
from zoneinfo import ZoneInfo

from booking_calendar import Availability, order_services
from business import DEVELOPMENT, LOCALES, Rejected
from calendar_admin import label as service_label
from invoice_pdf import item_labels, local_date, tr as invoice_label
from payment_admin import amount
import reconciliation as finance
import stripe_test

LA = ZoneInfo("America/Los_Angeles")
COPY = {
    "portal": ("Իմ պատվերը", "Your order", "Ваш заказ"),
    "progress": ("Պատվերի ընթացքը", "Order progress", "Ход заказа"),
    "activity": ("Վերջին թարմացումները", "Order activity", "История заказа"),
    "details": ("Պատվերի մանրամասները", "Order details", "Детали заказа"),
    "financial": ("Վճարումներ", "Payments", "Оплата"),
    "created": ("Պատվերի ամսաթիվ", "Order date", "Дата заказа"),
    "live": ("Թարմացումները միացված են", "Live updates active", "Обновления активны"),
    "connecting": ("Ստուգում ենք թարմացումները", "Checking for updates", "Проверяем обновления"),
    "reconnect": ("Կապը վերականգնվում է", "Reconnecting", "Восстанавливаем связь"),
    "paused": ("Թարմացումները դադարեցված են", "Updates paused", "Обновления приостановлены"),
    "unavailable": ("Այս հղումն այլևս հասանելի չէ։", "This private link is no longer available.", "Закрытая ссылка больше недоступна."),
    "synced": ("Վերջին ստուգումը", "Last synced", "Последняя проверка"),
    "current": ("Ընթացիկ փուլ", "Current stage", "Текущий этап"),
    "future": ("Առաջիկա փուլ", "Upcoming", "Предстоит"),
    "recorded": ("Գրանցված է", "Recorded", "Зафиксировано"),
    "unrecorded": ("Գրանցում չկա", "No recorded transition", "Переход не зафиксирован"),
    "received": ("Պատվերը ստացվել է", "Order received", "Заказ получен"),
    "deposit_verified": ("Կանխավճարը ստացվել է", "Deposit received", "Предоплата получена"),
    "held": ("Սպասում ենք կանխավճարի", "Awaiting deposit", "Ожидается предоплата"),
    "invoice_generated": ("Հաշիվը հասանելի է", "Invoice available", "Счёт доступен"),
    "revised": ("Վերանայված հաշիվ", "Revised invoice", "Скорректированный счёт"),
    "order_price_revised": ("Պատվերի գումարը թարմացվել է", "Order pricing updated", "Сумма заказа обновлена"),
    "balance_payment_verified": ("Մնացորդի վճարումը ստուգվել է", "Balance payment verified", "Оплата остатка подтверждена"),
    "refund_confirmed": ("Վերադարձը կատարվել է", "Refund processed", "Возврат проведён"),
    "action_required": ("Անհրաժեշտ է ձեր գործողությունը", "Awaiting customer action", "Ожидается действие клиента"),
    "action_resolved": ("Գործողության հարցը լուծված է", "Customer action resolved", "Запрос к клиенту закрыт"),
    "customer_update": ("Թարմացում Musical Tables-ից", "Update from Musical Tables", "Сообщение от Musical Tables"),
    "payment_review_note": ("Ստուգում ենք վճարումը և կտեղեկացնենք արդյունքի մասին։", "We’re checking your payment and will update your order when the review is complete.", "Мы проверяем платёж и обновим заказ после завершения проверки."),
    "cancelled_note": ("Պատվերը չեղարկվել է։ Հաստատված վերադարձերը կերևան վճարումների բաժնում։", "Your order was cancelled. Any confirmed refunds appear in Payments.", "Заказ отменён. Подтверждённые возвраты указаны в разделе оплаты."),
    "expired_note": ("Ժամանակավոր պահումն ավարտվել է։ Կապվեք մեզ հետ նոր ամսաթիվ ընտրելու համար։", "Your temporary hold expired. Contact us to arrange a new date.", "Срок временного резерва истёк. Свяжитесь с нами, чтобы выбрать новую дату."),
    "online_unavailable": ("Առցանց վճարումն այս միջավայրում հասանելի չէ։ Փորձնական վճարները իրական գումար չեն գանձում։", "Live online payments are unavailable in this environment. Test payments do not charge real money.", "В этой среде онлайн-оплата реальными средствами недоступна. Тестовые платежи не списывают деньги."),
    "cash_due": ("Կանխիկ առաքման պահին", "Cash due on delivery", "Наличными при доставке"),
    "contact": ("Կապ Musical Tables-ի հետ", "Contact Musical Tables", "Связаться с Musical Tables"),
    "private_link": ("Պատվերի անձնական հղում", "Private order link", "Закрытая ссылка заказа"),
    "rotate": ("Ստեղծել նոր հղում", "Generate replacement link", "Создать новую ссылку"),
    "revoke": ("Չեղարկել անձնական հղումները", "Revoke private links", "Отозвать закрытые ссылки"),
    "link_notice": ("Գործողությունը դադարեցնում է նախորդ բոլոր հղումները։", "This action disables all previously issued links for this order.", "Действие отключит все ранее выданные ссылки на заказ."),
    "internal": ("Ներքին նշում", "Internal note", "Внутренняя заметка"),
    "update": ("Հաճախորդին տեսանելի թարմացում", "Customer-visible update", "Сообщение для клиента"),
    "message": ("Հաղորդագրություն", "Message", "Сообщение"),
    "new": ("Նոր պատվերներ", "New orders", "Новые заказы"),
    "all": ("Բոլոր փուլերը", "All stages", "Все этапы"),
    "filter": ("Զտել", "Filter", "Фильтр"),
}
DESCRIPTIONS = {
    "received": ("Պատվերը գրանցվել է համակարգում։", "Your request is in our system.", "Ваш заказ зарегистрирован."),
    "held": ("Ամսաթիվը ժամանակավորապես պահվում է։", "Your date is on a temporary hold.", "Дата временно удерживается."),
    "deposit_verified": ("Կանխավճարը ստուգվել է։", "Your deposit has been verified.", "Предоплата подтверждена."),
    "awaiting_confirmation": ("Մեր թիմը կապ կհաստատի ձեզ հետ։", "Our team will contact you to confirm the details.", "Мы свяжемся с вами для подтверждения деталей."),
    "confirmed": ("Պատվերի մանրամասները հաստատված են։", "Your order details are confirmed.", "Детали заказа подтверждены."),
    "preparing": ("Թիմը պատրաստում է պատվերը։", "Our team is preparing your order.", "Мы готовим ваш заказ."),
    "ready": ("Պատվերը պատրաստ է։", "Your order is ready.", "Ваш заказ готов."),
    "out_for_delivery": ("Պատվերը ճանապարհին է։", "Your order is on its way.", "Ваш заказ в пути."),
    "setting_up": ("Թիմը ձևավորում է միջոցառման տարածքը։", "Our team is setting up at your event.", "Мы оформляем площадку."),
    "delivered": ("Պատվերը փոխանցվել է։", "Fulfillment has been recorded.", "Передача заказа зафиксирована."),
    "completed": ("Պատվերի աշխատանքն ավարտվել է։", "Our work on this order is complete.", "Работа по заказу завершена."),
}


def label(locale, key):
    values = COPY.get(key)
    return values[LOCALES.index(locale)] if values else invoice_label(locale, key)


def stamp(timestamp):
    return f'<time datetime="{datetime.fromtimestamp(timestamp, LA).isoformat()}">{datetime.fromtimestamp(timestamp, LA).strftime("%Y-%m-%d %H:%M %Z")}</time>'


def updates(db, order_id, internal=False):
    conditions = "" if internal else " AND kind<>'internal'"
    return db.execute("SELECT * FROM portal_updates WHERE order_id=?" + conditions +
                      " ORDER BY position DESC", (order_id,)).fetchall()


def add_update(db, order, kind, message, actor, timestamp):
    if kind not in ("internal", "update", "action_required", "action_resolved") or not 1 <= len(message) <= 500:
        raise Rejected("portal")
    key = secrets.token_hex(16)
    position = db.execute("SELECT COALESCE(MAX(position),0)+1 AS next FROM portal_updates WHERE order_id=?", (order["id"],)).fetchone()["next"]
    db.execute("INSERT INTO portal_updates VALUES (?,?,?,?,?,?,?)", (key, order["id"], actor, kind, message, timestamp, position))


def note_state(notes):
    return next((note for note in notes if note["kind"] in ("action_required", "action_resolved")), None)


def timeline(locale, order, status, events, notes):
    t = lambda key: escape(label(locale, key))
    stages = ["received", "held", "deposit_verified", "awaiting_confirmation", "confirmed", "preparing", "ready",
              "setting_up" if order["flow"] == "weddings" else "out_for_delivery", "delivered", "completed"]
    dates = {"received": order["created"]}
    activity = [(order["created"], "received", "")]
    for event in events:
        key = event["kind"]
        data = json.loads(event["data"])
        if key == "order_created":
            dates.setdefault("held", event["created"])
            continue
        if key == "order_status_changed":
            key = data.get("status")
        if key in stages:
            dates.setdefault(key, event["created"])
        if key in (*stages[2:], "cancelled", "payment_review", "invoice_generated", "order_price_revised",
                   "balance_payment_verified", "refund_confirmed"):
            activity.append((event["created"], key, ""))
    for note in notes:
        activity.append((note["created"], "customer_update" if note["kind"] == "update" else note["kind"], note["message"]))
    rank = stages.index(status) if status in stages else -1
    stopped = status in ("cancelled", "payment_review", "expired")
    html = f'<h2>{t("progress")}</h2><ol class="portal-timeline">'
    for index, key in enumerate(stages):
        current = key == status
        logged = key in dates
        flag = "current" if current else "recorded" if logged else "unrecorded" if stopped or index < rank else "future"
        aria = ' aria-current="step"' if current else ""
        description = escape(DESCRIPTIONS[key][LOCALES.index(locale)])
        html += (f'<li data-stage="{key}" data-stage-state="{flag}"{aria}><strong>{t(key)}</strong>'
                 f'<span class="portal-stage-label">{t(flag)}</span>'
                 f'{stamp(dates[key]) if logged else ""}<p>{description}</p></li>')
    html += f'</ol><h2>{t("activity")}</h2><ul class="portal-activity">'
    for timestamp, key, message in sorted(activity, key=lambda entry: entry[0], reverse=True):
        html += f'<li><strong>{t(key)}</strong> {stamp(timestamp)}'
        html += f'<p>{escape(message)}</p></li>' if message else '</li>'
    return html + '</ul>'


def payment_form(db, order, status, state, token, locale, timestamp):
    t = lambda key: escape(label(locale, key))
    purpose, blocked = None, False
    if DEVELOPMENT and stripe_test.configuration_valid() and state["payment"] != "requires_review":
        if status == "held" and state["net_deposit"] == 0:
            from operations import verify_payment_date
            try:
                verify_payment_date(db, order)
                purpose = "deposit"
            except Rejected:
                blocked = True
        elif state["outstanding"] > 0 and status in ("awaiting_confirmation", "confirmed") and state["net_deposit"] < state["deposit"]:
            purpose = "additional_deposit"
        elif (state["outstanding"] > 0 and order["method"] == "online" and status in ("confirmed", *finance.FULFILLMENT)
              and state["net_deposit"] >= state["deposit"]):
            purpose = "balance"
    html = ""
    if blocked:
        day = order["event_date"]
        msg = Availability(db, day, day, timestamp).message(day, order_services(order), locale)
        html += f'<p role="alert">{t("unavailable_date")} {escape(msg)}</p>' if msg else f'<p role="alert">{t("unavailable_date")}</p>'
    if order["method"] == "cash" and state["outstanding"] > 0 and status in ("confirmed", *finance.FULFILLMENT):
        html += f'<p>{t("cash_due")} · {amount(state["outstanding"], order["currency"])}</p>'
    if DEVELOPMENT and (order["method"] == "online" or purpose):
        html += f'<p>{t("online_unavailable")}</p>'
    if purpose:
        cap = t({"deposit": "sim_deposit", "additional_deposit": "pay_additional", "balance": "pay_balance"}[purpose])
        anchor = ' id="balance-payment"' if purpose == "balance" else ""
        html += (f'<form method="post" action="/{locale}/pay/{token}"{anchor}>'
                 f'<input type="hidden" name="action" value="{purpose}">'
                 f'<input type="hidden" name="revision" value="{state["revision"]}">'
                 f'<button class="button primary">{cap} · {t("test")}</button></form>')
    return html, blocked


COPY["unavailable_date"] = ("Այս ամսաթիվն անհասանելի է։ Խնդրում ենք ընտրել այլ ամսաթիվ։", "This date is unavailable. Please select another date.", "Эта дата недоступна. Пожалуйста, выберите другую дату.")
COPY["sim_deposit"] = ("Վճարել փորձնական կանխավճարը", "Pay test deposit", "Внести тестовую предоплату")


def render(db, order, locale, token, timestamp):
    t = lambda key: escape(label(locale, key))
    money = lambda value: amount(value, order["currency"])
    state = finance.finances(db, order, timestamp)
    status = "expired" if order["status"] == "held" and timestamp >= order["expires"] else order["status"]
    stored = json.loads(order["snapshot"])
    notes = updates(db, order["id"])
    action = note_state(notes)
    events = db.execute("SELECT kind,data,created FROM business_events WHERE order_id=? AND kind IN "
                        "('order_created','order_status_changed','deposit_verified','invoice_generated',"
                        "'order_price_revised','balance_payment_verified','refund_confirmed') ORDER BY created,id",
                        (order["id"],)).fetchall()
    html = f'<div class="portal-grid"><div class="portal-summary"><div class="portal-status">'
    html += (f'<strong data-order-status="{status}">{t(status)}</strong>'
             f'<span>{t("booking_status")} · {t(state["booking"])}</span>'
             f'<span data-payment-status="{state["payment"]}">{t("payment_status")} · {t(state["payment"])}</span></div>')
    if state["payment"] == "requires_review":
        html += f'<p class="portal-alert" role="status">{t("payment_review_note")}</p>'
    if status in ("cancelled", "expired"):
        html += f'<p class="portal-alert" role="status">{t(status + "_note")}</p>'
    elif action and action["kind"] == "action_required":
        html += f'<aside class="portal-alert"><strong>{t("action_required")}</strong><p>{escape(action["message"])}</p></aside>'
    html += f'<h2>{t("details")}</h2>'
    fields = [("order", order["id"]), ("created", local_date(locale, datetime.fromtimestamp(order["created"], LA).date())),
              ("service", ", ".join(service_label(locale, scope) for scope in order_services(order))),
              ("event_date", local_date(locale, date.fromisoformat(order["event_date"]))), ("address", stored["contacts"]["address"])]
    if stored["guests"]:
        fields.append(("guests", stored["guests"]))
    html += pairs(t, fields) + '<ul class="portal-items">'
    for item in stored["items"]:
        name, size = item_labels(locale, item)
        name = item.get("localized_name", {}).get(locale) or name
        size = item.get("localized_size", {}).get(locale) or size
        html += f'<li><strong>{escape(name)}</strong><span>{escape(size)} · × {item["quantity"]}</span></li>'
    html += '</ul>'
    confirmed = status in ("confirmed", *finance.FULFILLMENT)
    fields = [("final" if confirmed else "estimate", money(state["total"])), ("deposit_required", money(state["deposit"])),
              ("deposit_actual", money(state["deposits"] - state["additional"]))]
    if state["additional"]:
        fields.append(("additional_paid", money(state["additional"])))
    fields.extend((("balance_paid", money(state["balance_paid"])), ("received", money(state["received"])),
                   ("refunds", money(state["refunds"])), ("net", money(state["received"] - state["refunds"])),
                   ("outstanding", money(state["outstanding"])),
                   ("method", label(locale, "online" if order["method"] == "online" else "cash_method"))))
    html += f'<h2>{t("financial")}</h2>' + pairs(t, fields)
    payment, blocked = payment_form(db, order, status, state, token, locale, timestamp)
    html += payment + invoices(db, order["id"], locale, token)
    contact = os.getenv("INVOICE_BUSINESS_CONTACT", "").strip()
    if contact:
        html += f'<h2>{t("contact")}</h2><p class="portal-contact">{escape(contact)}</p>'
    if order["flow"] == "boards":
        html += f'<p><a href="/{locale}/cart">{t("return_cart")}</a></p>'
    html += '</div><div class="portal-history">' + timeline(locale, order, status, events, notes) + '</div></div>'
    return html, "unavailable" if blocked else status


COPY["return_cart"] = ("Վերադառնալ զամբյուղ", "Return to cart", "Вернуться в корзину")


def pairs(t, entries):
    return '<dl class="portal-pairs">' + ''.join(f'<dt>{t(key)}</dt><dd>{escape(str(value))}</dd>' for key, value in entries) + '</dl>'


def invoices(db, order_id, locale, token):
    rows = db.execute("SELECT id,kind,number,created,version,revision FROM invoices WHERE order_id=? AND status='ready' "
                      "ORDER BY version DESC", (order_id,)).fetchall()
    if not rows:
        return ""
    from invoice_admin import label as billing
    t = lambda key: escape(billing(locale, key))
    base = f"/{locale}/order/{token}/invoices/"
    html = f'<h2>{t("invoices")}</h2><p><a class="button outline" href="{base}{rows[0]["id"]}.pdf">{t("latest")}</a></p><ul class="portal-invoices">'
    for row in rows:
        title = "revised" if row["kind"] == "final" and row["revision"] > 1 else row["kind"]
        html += (f'<li><a href="{base}{row["id"]}.pdf">{escape(row["number"])}</a> · '
                 f'{escape(label(locale, title))} · {t("version")} {row["version"]} · {stamp(row["created"])}</li>')
    return html + '</ul>'


def revision(html):
    return hashlib.sha256(html.encode()).hexdigest()


def admin_controls(locale, order, notes, access_enabled):
    t = lambda key: escape(label(locale, key))
    path = "/admin/orders/" + order["id"] + "/portal"
    html = f'<h2>{t("private_link")}</h2><p>{t("link_notice")}</p>'
    for key in ("rotate", "revoke"):
        if key == "revoke" and not access_enabled:
            continue
        html += (f'<form method="post" action="{path}"><input type="hidden" name="action" value="{key}">'
                 f'<label>{t("reason")}<input name="reason" required maxlength="500"></label>'
                 f'<label><input type="checkbox" name="confirmed" value="1" required> {t("link_notice")}</label>'
                 f'<button>{t(key)}</button></form>')
    for key in ("internal", "update", "action_required", "action_resolved"):
        html += (f'<form method="post" action="{path}"><input type="hidden" name="action" value="{key}">'
                 f'<label>{t(key)}<textarea name="message" maxlength="500" required></textarea></label>'
                 f'<button>{t(key)}</button></form>')
    if notes:
        html += '<ul>' + ''.join(f'<li><strong>{t(note["kind"])}</strong> {stamp(note["created"])} · '
                                f'{escape(note["actor"])}<p>{escape(note["message"])}</p></li>' for note in notes) + '</ul>'
    return html

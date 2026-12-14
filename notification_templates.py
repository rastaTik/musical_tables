from datetime import date
from html import escape

from business import LOCALES
from calendar_admin import label as service_label
from invoice_pdf import item_labels, local_date, tr as invoice_label
from payment_admin import amount

MESSAGES = {
    "received": (("Ստացել ենք ձեր պատվերը", "Order received", "Заказ получен"),
                 ("Պատվերը ստացվել է։ Ամսաթիվը ժամանակավորապես պահված է մինչև կանխավճարը։",
                  "We received your order. Your date is temporarily held while the deposit is pending.",
                  "Мы получили ваш заказ. Дата временно удерживается до внесения предоплаты.")),
    "deposit": (("Կանխավճարը ստացվել է", "Deposit received", "Предоплата получена"),
                ("Կանխավճարը հաստատվել է, և ամսաթիվն ամրագրված է։ Պատվերը սպասում է հեռախոսային հաստատման։",
                 "Your deposit is verified and your date is reserved. Your order awaits phone confirmation.",
                 "Предоплата подтверждена, дата забронирована. Заказ ожидает подтверждения по телефону.")),
    "confirmed": (("Պատվերը հաստատված է", "Order confirmed", "Заказ подтверждён"),
                  ("Ձեր պատվերը հաստատված է։ Վերջնական հաշիվը պատրաստ է։",
                   "Your order is confirmed and the final invoice is ready.",
                   "Ваш заказ подтверждён. Окончательный счёт готов.")),
    "updated": (("Հաշիվը թարմացվել է", "Updated invoice", "Обновлённый счёт"),
                ("Պատվերի կամ վճարման տվյալները թարմացվել են։ Տեսեք նոր հաշիվը և մնացորդը։",
                 "Your order or payment details changed. See the updated invoice and balance.",
                 "Данные заказа или оплаты изменились. Ознакомьтесь с новым счётом и остатком.")),
    "paid": (("Վճարումն ավարտված է", "Payment completed", "Оплата завершена"),
             ("Հաստատված պատվերի ամբողջ գումարը վճարված է։",
              "Your confirmed order has been paid in full.", "Подтверждённый заказ полностью оплачен.")),
    "refund": (("Վերադարձը հաստատված է", "Refund confirmed", "Возврат подтверждён"),
               ("Վերադարձը գրանցվել է կատարված վճարումների հիման վրա։ Թարմացված հաշիվը պատրաստ է։",
                "Your settled refund has been recorded. The updated invoice is ready.",
                "Фактически выполненный возврат учтён. Обновлённый счёт готов.")),
    "preparing": (("Պատրաստում ենք ձեր պատվերը", "Preparing your order", "Готовим ваш заказ"),
                  ("Սկսել ենք պատրաստել պատվերը։", "We have started preparing your order.", "Мы начали готовить ваш заказ.")),
    "ready": (("Պատվերը պատրաստ է առաքման", "Ready for delivery", "Готов к доставке"),
              ("Ձեր պատվերը պատրաստ է առաքման։", "Your order is ready for delivery.", "Ваш заказ готов к доставке.")),
    "out_for_delivery": (("Պատվերը ճանապարհին է", "Out for delivery", "Заказ в пути"),
                         ("Ձեր պատվերը առաքման ճանապարհին է։", "Your order is on its way.", "Ваш заказ уже в пути.")),
    "setting_up": (("Տեղում ձևավորումը սկսվել է", "Setup has started", "Оформление площадки началось"),
                   ("Սկսել ենք ձևավորել միջոցառման տարածքը։", "We have started setting up at your event.", "Мы начали оформление площадки.")),
    "delivered": (("Պատվերը առաքվել է", "Order delivered", "Заказ доставлен"),
                  ("Ձեր պատվերը նշվել է որպես առաքված։", "Your order has been marked delivered.", "Заказ отмечен как доставленный.")),
    "completed": (("Պատվերն ավարտված է", "Order completed", "Заказ выполнен"),
                  ("Շնորհակալություն Musical Tables-ն ընտրելու համար։", "Thank you for choosing Musical Tables.", "Спасибо, что выбрали Musical Tables.")),
    "cancelled": (("Պատվերը չեղարկվել է", "Order cancelled", "Заказ отменён"),
                  ("Պատվերը չեղարկվել է։ Եթե վերադարձ հաստատվի, կստանաք առանձին տեղեկացում։",
                   "Your order was cancelled. We will send a separate update if a refund is confirmed.",
                   "Заказ отменён. Если возврат будет подтверждён, мы отправим отдельное уведомление.")),
}

COPY = {
    "greeting": ("Բարև, {name}։", "Hello, {name}.", "Здравствуйте, {name}."),
    "track": ("Հետևել պատվերին", "Track your order", "Отследить заказ"),
    "invoice": ("Բեռնել անձնական հաշիվը", "Download your private invoice", "Скачать закрытый счёт"),
    "attached": ("PDF հաշիվը կցված է։", "Your PDF invoice is attached.", "Счёт в формате PDF приложен."),
    "test": ("ՓՈՐՁՆԱԿԱՆ · ՏԵՂԱՅԻՆ ՓՈՍՏԱՐԿՂ", "DEVELOPMENT · LOCAL MAILBOX", "ТЕСТ · ЛОКАЛЬНЫЙ ПОЧТОВЫЙ ЯЩИК"),
    "as_of": ("Տվյալները ցույց են տրված տեղեկացման պահին։", "Amounts reflect this update. Open your order for the latest status.",
              "Суммы приведены на момент уведомления. Текущий статус доступен на странице заказа."),
}
ORDER_URL = "https://mt.invalid/__ORDER__"
INVOICE_URL = "https://mt.invalid/__INVOICE__"
BALANCE_URL = "https://mt.invalid/__BALANCE__"
ATTACHMENT_TEXT = "[MT::ATTACHMENT]"


def content(kind, locale, snapshot, invoice_number, development, contact):
    index = LOCALES.index(locale)
    title, note = (value[index] for value in MESSAGES[kind])
    t = lambda key: invoice_label(locale, key)
    label = lambda key: COPY[key][index]
    money = lambda value: amount(value, snapshot["currency"])
    greeting = label("greeting").format(name=snapshot["customer"]["name"])
    entries = [(t("order"), snapshot["order"]), (t("event_date"), local_date(locale, date.fromisoformat(snapshot["event_date"]))),
               (t("service"), ", ".join(service_label(locale, key) for key in snapshot["services"])),
               (t("estimate" if kind in ("received", "deposit") else "total"), money(snapshot["total"])),
               (t("received"), money(snapshot["received"])),
               (t("refunds"), money(snapshot["refunds"])), (t("outstanding"), money(snapshot["outstanding"])),
               (t("order_status"), t(snapshot["order_status"])), (t("payment_status"), t(snapshot["payment"])),
               (t("booking_status"), t(snapshot["booking"]))]
    for item in snapshot["items"]:
        name, size = item_labels(locale, item)
        entries.append((t("item"), f'{name} · {size} × {item["quantity"]}'))
    if invoice_number:
        entries.append((t("number"), invoice_number))
    lines = [label("test")] if development else []
    lines += [greeting, note, "", *(f"{key} — {value}" for key, value in entries), "", f'{label("track")} — {ORDER_URL}']
    rows = "".join(f'<tr><td style="padding:8px;border-bottom:1px solid #e8dfce">{escape(key)}</td>'
                   f'<td style="padding:8px;border-bottom:1px solid #e8dfce;overflow-wrap:anywhere">{escape(str(value))}</td></tr>'
                   for key, value in entries)
    button = lambda text, url: f'<p><a href="{url}" style="background:#203B32;color:#fff;padding:12px 18px;display:inline-block;text-decoration:none">{escape(text)}</a></p>'
    html = (f'<!doctype html><html lang="{locale}"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            '<body style="margin:0;background:#F7F4ED;color:#203B32;font:16px Georgia,serif">'
            '<table role="presentation" width="100%"><tr><td align="center">'
            '<table role="presentation" width="100%" style="max-width:640px;background:white;border-top:5px solid #B49765;text-align:left">'
            '<tr><td style="padding:24px"><p style="font-size:24px">Musical Tables</p>')
    if development:
        html += f'<p>{escape(label("test"))}</p>'
    html += (f'<h1 style="font-size:26px">{escape(title)}</h1><p>{escape(greeting)}</p><p>{escape(note)}</p>'
             f'<table width="100%" style="border-collapse:collapse;font-size:15px">{rows}</table>' + button(label("track"), ORDER_URL))
    if invoice_number:
        lines += [ATTACHMENT_TEXT, f'{label("invoice")} — {INVOICE_URL}']
        html += f'<p>{ATTACHMENT_TEXT}</p>' + button(label("invoice"), INVOICE_URL)
    if kind in ("confirmed", "updated") and snapshot["outstanding"] > 0 and snapshot["payment"] != "requires_review":
        if snapshot["method"] == "cash":
            lines.append(t("cash_instructions"))
            html += f'<p>{escape(t("cash_instructions"))}</p>'
        elif snapshot["payment"] == "online_balance_due":
            lines.append("[MT::BALANCE_TEXT]")
            html += "[MT::BALANCE_HTML]"
    lines.extend([label("as_of"), contact, "Musical Tables"])
    html += f'<p>{escape(label("as_of"))}</p><p>{escape(contact).replace(chr(10), "<br>")}</p></td></tr></table></td></tr></table></body></html>'
    return ("[TEST] " if development else "") + title + " · Musical Tables", "\n".join(lines), html

"""Admin views and CSV exports for business reporting and customer records."""

from html import escape as html_escape
from urllib.parse import urlencode

import business_reports as reports
from business import LOCALES
from calendar_admin import label as service_label
from invoice_pdf import item_labels
from payment_admin import amount, tr as payment_label

LABELS = {
    "business": ("Բիզնեսի ամփոփում", "Business dashboard", "Бизнес-сводка"),
    "analytics": ("Վերլուծություն", "Analytics", "Аналитика"),
    "customers": ("Հաճախորդներ", "Customers", "Клиенты"),
    "finance": ("Ֆինանսների ամփոփում", "Financial overview", "Финансовая сводка"),
    "orders": ("Պատվերներ", "Orders", "Заказы"),
    "confirmed": ("Հաստատված պատվերներ", "Confirmed orders", "Подтверждённые заказы"),
    "upcoming": ("Առաջիկա միջոցառումներ", "Upcoming events", "Предстоящие мероприятия"),
    "completed": ("Ավարտված պատվերներ", "Completed orders", "Выполненные заказы"),
    "cancelled": ("Չեղարկված պատվերներ", "Cancelled orders", "Отменённые заказы"),
    "order_value": ("Պատվերների ընդհանուր արժեք", "Total order value", "Общая стоимость заказов"),
    "confirmed_value": ("Հաստատված պատվերների արժեք", "Confirmed order value", "Стоимость подтверждённых заказов"),
    "cancelled_value": ("Չեղարկված պատվերների արժեք", "Cancelled order value", "Стоимость отменённых заказов"),
    "gross": ("Ստուգված վճարումներ", "Gross verified payments", "Подтверждённые платежи до возвратов"),
    "refunds": ("Հաստատված վերադարձներ", "Confirmed refunds", "Подтверждённые возвраты"),
    "net": ("Զուտ ստացված վճարումներ", "Net collected payments", "Чистая сумма поступлений"),
    "outstanding": ("Հավաքագրվող մնացորդ", "Collectible outstanding balance", "Остаток к получению"),
    "average": ("Պատվերի միջին արժեք", "Average order value", "Средняя стоимость заказа"),
    "returning": ("Կրկնակի պատվիրող հաճախորդներ", "Returning customers", "Повторные клиенты"),
    "day": ("Օր", "Daily", "День"),
    "week": ("Շաբաթ", "Weekly", "Неделя"),
    "month": ("Ամիս", "Monthly", "Месяц"),
    "year": ("Տարի", "Yearly", "Год"),
    "custom": ("Ընտրված միջակայք", "Custom date range", "Произвольный период"),
    "period": ("Ժամանակաշրջան", "Period", "Период"),
    "on": ("Հաշվարկի ամսաթիվ", "Reference date", "Опорная дата"),
    "start": ("Սկիզբ", "Start", "Начало"),
    "end": ("Ավարտ", "End", "Конец"),
    "apply": ("Կիրառել", "Apply", "Применить"),
    "services": ("Ծառայությունների վիճակագրություն", "Catering service statistics", "Статистика по услугам"),
    "service": ("Ծառայություն", "Service", "Услуга"),
    "by_method": ("Վճարումներ ըստ եղանակի", "Payments by method", "Платежи по способу"),
    "trends": ("Պատվերների և վճարումների դինամիկա", "Order value and payment trends", "Динамика заказов и платежей"),
    "activity": ("Ամրագրումներ ըստ միջոցառման ամսաթվի", "Booking activity by event date", "Брони по дате мероприятия"),
    "products": ("Ամենաշատ պատվիրված ապրանքները", "Most ordered products", "Популярные позиции"),
    "item": ("Ապրանք", "Product", "Позиция"),
    "quantity": ("Քանակ", "Quantity", "Количество"),
    "payments": ("Վճարումներ", "Verified payments", "Подтверждённые платежи"),
    "cash": ("Գրանցված կանխիկ", "Recorded cash", "Учтённые наличные"),
    "recorded_cash": ("Կանխիկ մուտքեր ըստ մատյանի", "Recorded cash receipts", "Наличные поступления по журналу"),
    "recorded_test": ("Փորձնական առցանց մուտքեր", "Test online receipts", "Тестовые онлайн-поступления"),
    "created": ("Ստեղծման ամսաթիվ", "Created date", "Дата создания"),
    "test_online": ("Փորձնական առցանց վճարում", "Test online", "Тестовая онлайн-оплата"),
    "unclassified": ("Չդասակարգված վճարման եղանակ", "Unclassified method", "Способ не классифицирован"),
    "method": ("Վճարման եղանակ", "Payment method", "Способ оплаты"),
    "currency": ("Արժույթ", "Currency", "Валюта"),
    "verification": ("Ստուգման կարգավիճակ", "Verification status", "Статус проверки"),
    "verified": ("Ստուգված է", "Verified", "Подтверждён"),
    "refund_verified": ("Վերադարձը հաստատված է", "Refund confirmed", "Возврат подтверждён"),
    "reconciliation": ("Համադրում", "Reconciliation", "Сверка"),
    "latest_invoice": ("Վերջին պատրաստ հաշիվը", "Latest ready invoice", "Последний готовый счёт"),
    "order": ("Պատվեր", "Order", "Заказ"),
    "date": ("Ամսաթիվ", "Date", "Дата"),
    "event_date": ("Միջոցառման ամսաթիվ", "Event date", "Дата мероприятия"),
    "status": ("Կարգավիճակ", "Status", "Статус"),
    "amount": ("Գումար", "Amount", "Сумма"),
    "external": ("Արտաքին վճարներ, փոխանցումներ և բանկային տվյալներ հասանելի չեն։", "External fees, payouts and bank data are unavailable.", "Внешние комиссии, выплаты и банковские данные недоступны."),
    "notice": ("Տեղային հաշվետվություն՝ USD, Լոս Անջելեսի ժամով։ Փորձնական վճարումները ներառված են մատյանում։", "Local report in USD and Los Angeles time. Ledger totals include test payments.", "Локальный отчёт в USD по времени Лос-Анджелеса. В итогах учтены тестовые платежи."),
    "cohort": ("Պատվերները՝ ստեղծման, վճարումները՝ գրանցման ամսաթվով։ Մնացորդները ընթացիկ են։", "Orders use creation dates. Payments use ledger dates. Balances are current for the selected orders.", "Заказы сгруппированы по дате создания, платежи — по дате записи. Остатки актуальны для выбранных заказов."),
    "mixed": ("Խառը պատվերը հաշվվում է երկու ծառայություններում։ Գումարը բաշխվում է ըստ ապրանքների արժեքի։", "Mixed orders count in each service. Order value is allocated by line subtotal.", "Смешанные заказы учитываются в каждой услуге. Стоимость распределяется по суммам позиций."),
    "identity": ("Պատվերները կապվում են հաճախորդին միայն ադմինի հաստատմամբ։", "Order history groups only orders explicitly linked by an administrator.", "История объединяет только заказы, явно связанные администратором."),
    "search": ("Որոնել անուն, էլ. փոստ, հեռախոս կամ պատվեր", "Search name, email, phone or order", "Поиск по имени, почте, телефону или заказу"),
    "all": ("Բոլորը", "All", "Все"),
    "single": ("Մեկ պատվեր", "Single order", "Один заказ"),
    "name": ("Անուն", "Name", "Имя"),
    "email": ("Էլ. փոստ", "Email", "Эл. почта"),
    "phone": ("Հեռախոս", "Phone", "Телефон"),
    "address": ("Հասցե", "Address", "Адрес"),
    "profile": ("Հաճախորդի պրոֆիլ", "Customer profile", "Профиль клиента"),
    "history": ("Պատվերների պատմություն", "Order history", "История заказов"),
    "invoices": ("Հաշիվների պատմություն", "Invoice history", "История счетов"),
    "notes": ("Ներքին նշումներ", "Internal notes", "Внутренние заметки"),
    "note": ("Ավելացնել նշում", "Add note", "Добавить заметку"),
    "link": ("Կապել պատվերը", "Link order", "Связать заказ"),
    "unlink": ("Առանձնացնել պատվերը", "Unlink order", "Отвязать заказ"),
    "reason": ("Պատճառ", "Reason", "Причина"),
    "reviewed": ("Ստուգել եմ հաճախորդի ինքնությունն ու պատվերը։", "I verified the customer identity and order association.", "Я проверил личность клиента и принадлежность заказа."),
    "exports": ("CSV արտահանում", "CSV exports", "Экспорт CSV"),
    "empty": ("Գրառումներ չկան։", "No records in this view.", "В этом представлении нет записей."),
    "invalid_window": ("Նշեք վավեր ամսաթվեր։", "Enter a valid date range.", "Укажите допустимый диапазон дат."),
    "invalid_customer": ("Փոփոխությունը չի պահպանվել։ Ստուգեք պատվերը և հաստատումը։", "The change could not be saved. Check the order and confirmation.", "Изменение не сохранено. Проверьте заказ и подтверждение."),
    "unavailable": ("Հասանելի չէ", "Unavailable", "Недоступно"),
    "next": ("Հաջորդ էջ", "Next page", "Следующая страница"),
    "previous": ("Նախորդ էջ", "Previous page", "Предыдущая страница"),
}
COUNTS = ("orders", "confirmed", "upcoming", "completed", "cancelled", "customers", "returning")
MONEY = ("order_value", "confirmed_value", "cancelled_value", "gross", "refunds", "net", "recorded_cash", "recorded_test", "outstanding", "average")


def label(locale, key):
    return LABELS[key][LOCALES.index(locale)] if key in LABELS else payment_label(locale, key)


def esc(value):
    return html_escape(str(value))


def table(locale, keys, rows):
    header = "".join(f'<th scope="col">{esc(label(locale, key))}</th>' for key in keys)
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    return (f'<div class="table-scroll"><table><thead><tr>{header}</tr></thead><tbody>{body}</tbody></table></div>'
            if body else f'<p>{esc(label(locale, "empty"))}</p>')


def tab(path, text):
    return f'<a href="{esc(path)}">{esc(text)}</a>'


def order_link(ref):
    return tab("/admin/orders/" + ref, ref)


def invoice_link(row):
    return tab("/admin/invoices/" + row["id"], row["number"]) if row else "—"


def day(value):
    return reports.local_day(value).isoformat()


def options(locale, choices, selected):
    return "".join(f'<option value="{esc(key)}"{" selected" if key == selected else ""}>{esc(label(locale, key))}</option>'
                   for key in choices)


def date_form(locale, route, period):
    t = lambda key: esc(label(locale, key))
    start, end = period.start.isoformat(), period.end.isoformat()
    return (f'<form method="get" action="{route}" class="actions">'
            f'<label>{t("period")}<select name="period">{options(locale, reports.PERIODS, period.period)}</select></label>'
            f'<label>{t("on")}<input type="date" name="on" value="{period.anchor.isoformat()}"></label>'
            f'<label>{t("start")}<input type="date" name="start" value="{start}"></label>'
            f'<label>{t("end")}<input type="date" name="end" value="{end}"></label>'
            f'<button>{t("apply")}</button></form><p>{start} – {end} · America/Los_Angeles</p>'
            f'<p>{t("notice")}</p><p>{t("cohort")}</p>')


def date_error(locale, route):
    return f'<p role="alert">{esc(label(locale, "invalid_window"))}</p>' + tab(route, label(locale, "all"))


def export_links(locale, parameters, keys):
    links = [tab("/admin/business/export/" + key + ".csv?" + urlencode(parameters), label(locale, key)) for key in keys]
    return f'<h2>{esc(label(locale, "exports"))}</h2><p class="actions">' + " ".join(links) + "</p>"


def cards(locale, metrics, keys):
    cards_html = []
    for key in keys:
        value = metrics[key] if key in COUNTS else amount(metrics[key])
        cards_html.append(f'<div><dt>{esc(label(locale, key))}</dt><dd>{esc(value)}</dd></div>')
    return '<link rel="stylesheet" href="/business-admin.css"><dl class="business-metrics">' + "".join(cards_html) + "</dl>"


def section(locale, name, body):
    return f'<section class="business-section"><h2>{esc(label(locale, name))}</h2>{body}</section>'


def meter(value, maximum, formatted):
    number = abs(value)
    return (f'<div class="business-meter"><span>{esc(formatted)}</span>'
            f'<meter min="0" value="{number}" max="{max(1, maximum)}" aria-hidden="true"></meter></div>')


def dashboard(locale, period, data):
    content = date_form(locale, "/admin/business", period)
    content += cards(locale, data["metrics"], (*COUNTS, *MONEY))
    content += '<p class="actions">' + " ".join(
        tab(path + "?" + urlencode(period.parameters()), label(locale, key))
        for path, key in (("/admin/analytics", "analytics"), ("/admin/payments/overview", "finance"))
    ) + "</p>"
    return content + export_links(locale, period.parameters(), reports.EXPORTS)


def analytics(locale, period, data):
    content = date_form(locale, "/admin/analytics", period)
    maximum = max((row["order_value"] for row in data["services"].values()), default=0)
    content += '<link rel="stylesheet" href="/business-admin.css">'
    content += section(locale, "services", table(locale, ("service", "orders", "order_value", "confirmed_value", "cancelled"), (
        (esc(service_label(locale, scope)), row["orders"], meter(row["order_value"], maximum, amount(row["order_value"])),
         amount(row["confirmed_value"]), row["cancelled"]) for scope, row in sorted(data["services"].items())
    )) + f'<p>{esc(label(locale, "mixed"))}</p>')
    content += section(locale, "by_method", methods(locale, data))
    columns = ("confirmed_value", "gross", "refunds", "net")
    trends = {key: {**row, "net": row["gross"] - row["refunds"]} for key, row in data["trends"].items()}
    maximum = max((abs(row.get(key, 0)) for row in trends.values() for key in columns), default=0)
    content += section(locale, "trends", table(locale, ("period", "orders", *columns, "cancelled"), (
        (esc(period_name), row.get("orders", 0), *(meter(row.get(key, 0), maximum, amount(row.get(key, 0))) for key in columns),
         row.get("cancelled", 0)) for period_name, row in sorted(trends.items())
    )))
    content += section(locale, "activity", table(locale, ("event_date", "temporarily_held", "reserved", "released", "fulfilled"), (
        (esc(period_name), *(row[key] for key in ("temporarily_held", "reserved", "released", "fulfilled")))
        for period_name, row in sorted(data["activity"].items())
    )))
    content += section(locale, "products", table(locale, ("item", "quantity"), (
        (esc(row["item"].get("localized_name", {}).get(locale) or item_labels(locale, row["item"])[0]), row["quantity"]) for row in data["products"]
    )))
    return content + export_links(locale, period.parameters(), ("services", "orders", "payments"))


def methods(locale, data):
    return table(locale, ("method", "gross", "refunds", "net"), (
        (esc(label(locale, key)), amount(row["gross"]), amount(row["refunds"]), amount(row["gross"] - row["refunds"]))
        for key, row in sorted(data["methods"].items())
    ))


def invoice_map(db):
    result = {}
    for row in db.execute("SELECT id,number,order_id FROM invoices WHERE status='ready' ORDER BY version DESC,id"):
        result.setdefault(row["order_id"], row)
    return result


def reconciliations(db):
    result = {}
    for row in db.execute(
        "SELECT e.provider,e.transaction_id,e.result,x.status AS exception_status "
        "FROM verified_payment_events e LEFT JOIN payment_exceptions x ON x.provider=e.provider AND x.event_id=e.event_id "
        "WHERE e.transaction_id IS NOT NULL AND e.kind='succeeded' AND e.result<>'duplicate' ORDER BY e.processed,e.event_id"
    ):
        result[(row["provider"], row["transaction_id"])] = row["exception_status"] or row["result"]
    return result


def entry_table(locale, rows, latest, results):
    return table(locale, ("date", "order", "method", "amount", "verification", "reconciliation", "latest_invoice"), (
        (day(row["created"]), order_link(row["order_id"]), esc(label(locale, reports.cash_method(row))),
         esc(amount(row["amount"], row["currency"])),
         esc(label(locale, "verified" if row["kind"] == "payment" else "refund_verified")),
         esc(label(locale, results.get((row["provider"], row["reference"]), "unavailable"))),
         invoice_link(latest.get(row["order_id"])))
        for row in rows
    ))


def paginate(records, query, route):
    try:
        page = min(100000, max(0, int(query.get("page", "0"))))
    except ValueError:
        page = 0
    current = records[page * 50:page * 50 + 51]
    return current[:50], [(route + "?" + urlencode({**query, "page": index}), label_key)
                          for index, enabled, label_key in ((page - 1, page > 0, "previous"), (page + 1, len(current) > 50, "next"))
                          if enabled]


def financial(db, locale, period, data, query):
    current, pages = paginate(data["entries"], {**period.parameters(), "page": query.get("page", "0")}, "/admin/payments/overview")
    content = date_form(locale, "/admin/payments/overview", period)
    content += cards(locale, data["metrics"], ("gross", "refunds", "net", "outstanding"))
    content += f'<p>{esc(label(locale, "external"))}</p><p>' + tab("/admin/payments/reconciliation", payment_label(locale, "payments")) + "</p>"
    content += section(locale, "by_method", methods(locale, data))
    content += section(locale, "payments", entry_table(locale, current, invoice_map(db), reconciliations(db)))
    content += "".join(f'<p>{tab(path, label(locale, caption))}</p>' for path, caption in pages)
    content += section(locale, "outstanding", table(locale, ("order", "event_date", "outstanding"), (
        (order_link(row["id"]), esc(row["event_date"]), amount(data["balances"][row["id"]]))
        for row in data["orders"] if data["balances"].get(row["id"], 0) > 0
    )))
    return content + export_links(locale, period.parameters(), ("payments", "outstanding"))


def matching_profiles(order_data, query):
    q = query.get("q", "").casefold().strip()[:254]
    repeat = query.get("repeat")
    for ref, group in reports.profiles(order_data).items():
        if repeat == "returning" and len(group) < 2 or repeat == "single" and len(group) != 1:
            continue
        if q and not any(q in str(value).casefold() for row in group for value in (row["id"], *row["snapshot"]["contacts"].values())):
            continue
        yield ref, group


def directory(locale, order_data, query):
    current, links = paginate(list(matching_profiles(order_data, query)), {
        "q": query.get("q", "")[:254], "repeat": query.get("repeat", ""), "page": query.get("page", "0"),
    }, "/admin/customers")
    t = lambda key: esc(label(locale, key))
    html = (f'<p>{t("identity")}</p><form class="actions" action="/admin/customers">'
            f'<label>{t("search")}<input name="q" maxlength="254" value="{esc(query.get("q", "")[:254])}"></label>'
            f'<label>{t("customers")}<select name="repeat">{options(locale, ("all","returning","single"), query.get("repeat", "all"))}</select></label>'
            f'<button>{t("apply")}</button></form>')
    html += table(locale, ("name", "email", "phone", "orders"), (
        (tab("/admin/customers/" + ref, group[0]["snapshot"]["contacts"].get("name", ref)),
         esc(group[0]["snapshot"]["contacts"].get("email", "")), esc(group[0]["snapshot"]["contacts"].get("phone", "")), len(group))
        for ref, group in current
    ))
    html += "".join(f'<p>{tab(path, label(locale, caption))}</p>' for path, caption in links)
    return html + export_links(locale, {"scope": "all", "q": query.get("q", "")[:254], "repeat": query.get("repeat", "")}, ("customers",))


def profile(db, locale, ref, group, entries, now):
    t = lambda key: esc(label(locale, key))
    wanted = {row["id"] for row in group}
    entries = [row for row in entries if row["order_id"] in wanted]
    due = reports.balances(group, entries)
    contacts = group[0]["snapshot"]["contacts"]
    html = '<dl class="amounts">' + "".join(f'<dt>{t(key)}</dt><dd>{esc(contacts.get(key, ""))}</dd>'
                                          for key in ("name", "email", "phone", "address")) + "</dl>"
    html += f'<p>{t("outstanding")} · {amount(sum(due.values()))}</p>'
    html += section(locale, "history", table(locale, ("order", "service", "event_date", "status", "order_value", "outstanding"), (
        (order_link(row["id"]), esc(", ".join(service_label(locale, key) for key in row["services"])), esc(row["event_date"]),
         esc(payment_label(locale, row["status"])), esc(amount(row["value"], row["currency"])),
         amount(due[row["id"]]) if row["id"] in due else "—") for row in group
    )))
    today = reports.local_day(now).isoformat()
    html += section(locale, "upcoming", table(locale, ("order", "event_date"), (
        (order_link(row["id"]), esc(row["event_date"])) for row in group if row["event_date"] >= today and row["status"] in reports.COLLECTIBLE
    )))
    html += section(locale, "payments", entry_table(locale, entries, invoice_map(db), reconciliations(db)))
    html += section(locale, "invoices", table(locale, ("order", "date", "latest_invoice"), (
        (order_link(row["order_id"]), day(row["created"]), invoice_link(row) if row["status"] == "ready" else esc(row["number"]))
        for row in db.execute("SELECT id,number,order_id,created,status FROM invoices ORDER BY created DESC,version DESC")
        if row["order_id"] in wanted
    )))
    path = "/admin/customers/" + ref
    notes = db.execute("SELECT customer_notes.*,administrator_accounts.email FROM customer_notes "
                       "JOIN administrator_accounts ON administrator_accounts.id=actor WHERE profile_id=? ORDER BY created DESC,customer_notes.id", (ref,))
    notes_html = "".join(f'<li>{esc(row["email"])} · {day(row["created"])}<p>{esc(row["message"])}</p></li>' for row in notes)
    html += section(locale, "notes", f'<ul>{notes_html}</ul><form method="post" action="{path}">'
                    f'<input type="hidden" name="action" value="note"><label>{t("notes")}<textarea name="message" maxlength="2000" required></textarea></label>'
                    f'<button>{t("note")}</button></form>')

    def association_form(action, order=None):
        order_input = (f'<input type="hidden" name="order" value="{order}">' if order else
                       f'<label>{t("order")}<input name="order" minlength="24" maxlength="24" required></label>')
        check = (f'<label><input type="checkbox" name="confirmed" value="1" required> {t("reviewed")}</label>')
        return (f'<form method="post" action="{path}"><input type="hidden" name="action" value="{action}">{order_input}{check}'
                f'<label>{t("reason")}<input name="reason" maxlength="500" required></label><button>{t(action)}</button></form>')

    html += section(locale, "link", f'<p>{t("identity")}</p>' + association_form("link"))
    if len(group) > 1:
        html += section(locale, "unlink", "".join(f'<p>{order_link(row["id"])}</p>' + association_form("unlink", row["id"])
                                                  for row in group if row["id"] != ref))
    return html


def export(kind, locale, data, all_orders, query):
    service = lambda row: ", ".join(service_label(locale, key) for key in row["services"])
    if kind == "customers":
        source = all_orders if query.get("scope") == "all" else data["orders"]
        rows = ((ref, *(group[0]["snapshot"]["contacts"].get(key, "") for key in ("name", "email", "phone", "address")), len(group))
                for ref, group in matching_profiles(source, query))
        headings = ("profile", "name", "email", "phone", "address", "orders")
    elif kind == "orders":
        rows = ((row["id"], day(row["created"]), row["event_date"], service(row), payment_label(locale, row["status"]),
                 row["currency"].upper(), row["value"]) for row in data["orders"])
        headings = ("order", "created", "event_date", "service", "status", "currency", "order_value")
    elif kind == "payments":
        rows = ((row["order_id"], day(row["created"]), label(locale, reports.cash_method(row)),
                 label(locale, "verified" if row["kind"] == "payment" else "refund_verified"), row["currency"].upper(), row["amount"])
                for row in data["entries"])
        headings = ("order", "date", "method", "verification", "currency", "amount")
    elif kind == "outstanding":
        rows = ((row["id"], row["event_date"], row["currency"].upper(), data["balances"][row["id"]])
                for row in data["orders"] if data["balances"].get(row["id"], 0) > 0)
        headings = ("order", "event_date", "currency", "outstanding")
    else:
        rows = ((service_label(locale, key), row["orders"], row["cancelled"], "USD", row["order_value"], row["confirmed_value"])
                for key, row in sorted(data["services"].items()))
        headings = ("service", "orders", "cancelled", "currency", "order_value", "confirmed_value")
    monetary = set(MONEY) | {"amount"}
    minor = {"hy": "փոքր միավոր", "en": "minor units", "ru": "младшие единицы"}[locale]
    return reports.csv_text((label(locale, key) + (f" ({minor})" if key in monetary else "") for key in headings), rows)

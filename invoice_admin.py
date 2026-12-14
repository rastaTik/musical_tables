"""Invoice history, filters, and private download links."""

import json
from datetime import date, datetime, time, timedelta
from html import escape
from zoneinfo import ZoneInfo

from business import LOCALES
from invoice_pdf import tr as invoice_label
from payment_admin import amount, table, tr as payment_label

COPY = {
    "search": ("Հաշվի կամ պատվերի համար", "Invoice number or order reference", "Номер счёта или заказа"),
    "filter": ("Զտել", "Filter", "Фильтр"),
    "kind": ("Հաշվի տեսակ", "Invoice type", "Тип счёта"),
    "from": ("Սկսած", "From", "С"),
    "to": ("Մինչև", "To", "По"),
    "any": ("Բոլորը", "All", "Все"),
    "queued": ("Հերթում է", "Queued", "В очереди"),
    "rendering": ("Կազմվում է", "Generating", "Создаётся"),
    "failed": ("Կազմումը ձախողվել է", "Generation failed", "Ошибка генерации"),
    "ready": ("Պատրաստ է ներբեռնման", "Ready to download", "Готов к загрузке"),
    "download": ("Ներբեռնել PDF-ը", "Download PDF", "Скачать PDF"),
    "latest": ("Ներբեռնել վերջին հաշիվը", "Download latest invoice", "Скачать последний счёт"),
    "retry": ("Կրկին կազմել", "Retry generation", "Повторить генерацию"),
    "failure": ("Ձախողման պատճառ", "Generation failure", "Причина ошибки"),
    "generated": ("Կազմման ավարտ", "Generated at", "Сформирован"),
    "checksum": ("Ֆայլի ստուգիչ գումար", "File checksum", "Контрольная сумма файла"),
    "source": ("Աղբյուրի իրադարձություն", "Source event", "Исходное событие"),
    "empty": ("Հաշիվներ չկան", "No invoices", "Счетов нет"),
    "older": ("Նախորդ արդյունքները", "Older results", "Более ранние результаты"),
}
KINDS = ("preliminary", "final", "paid", "correction")
STATES = ("queued", "rendering", "failed", "ready")
PAYMENT = ("unpaid", "payment_pending", "payment_failed", "deposit_paid", "online_balance_due",
           "cash_balance_due", "paid_in_full", "partially_refunded", "refunded", "requires_review")


def label(locale, key):
    return COPY[key][LOCALES.index(locale)] if key in COPY else invoice_label(locale, key)


def history(db, order_id):
    return db.execute("SELECT id,number,kind,version,created,status,payment_status FROM invoices "
                      "WHERE order_id=? ORDER BY version DESC", (order_id,)).fetchall()


def order_section(locale, rows, token=None):
    if token and not rows:
        return ""
    t = lambda key: escape(label(locale, key))
    prefix = f"/{locale}/order/{token}/invoices/" if token else "/admin/invoices/"
    latest = next((row for row in rows if row["status"] == "ready"), None)
    content = f'<h2>{t("invoices")}</h2>'
    if token and latest:
        content += f'<p><a href="{prefix}{latest["id"]}.pdf">{t("latest")}</a></p>'
    if not rows:
        return content + f'<p>{t("empty")}</p>'
    content += "<ul>"
    for row in rows:
        name = f'{escape(row["number"])} · {t(row["kind"])}'
        if token and row["status"] == "ready":
            name = f'<a href="{prefix}{row["id"]}.pdf">{name}</a>'
        elif not token:
            name = f'<a href="{prefix}{row["id"]}">{name}</a>'
        content += f'<li>{name} · {t(row["status"])}</li>'
    return content + "</ul>"


def day_start(value):
    return int(datetime.combine(date.fromisoformat(value), time(), ZoneInfo("America/Los_Angeles")).timestamp())


def listing(db, locale, query):
    t = lambda key: escape(label(locale, key))
    fields = {key: query.get(key, [""])[0] for key in ("q", "kind", "status", "payment_status", "from", "to")}
    clauses, values = [], []
    if fields["q"]:
        pattern = "%" + fields["q"].strip().lower()[:100] + "%"
        clauses.append("(LOWER(number) LIKE ? OR LOWER(order_id) LIKE ?)")
        values.extend([pattern, pattern])
    for key, options in (("kind", KINDS), ("status", STATES), ("payment_status", PAYMENT)):
        if fields[key] in options:
            clauses.append(key + "=?")
            values.append(fields[key])
    for key in ("from", "to"):
        if fields[key]:
            try:
                start = day_start(fields[key])
                end = date.fromisoformat(fields[key]) + timedelta(days=1) if key == "to" else None
                values.append(day_start(end.isoformat()) if end else start)
                clauses.append("created<?" if end else "created>=?")
            except (ValueError, OverflowError):
                fields[key] = ""
    try:
        page = min(100_000, max(0, int(query.get("page", ["0"])[0])))
    except ValueError:
        page = 0
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    rows = db.execute("SELECT id,number,order_id,kind,version,created,status,payment_status FROM invoices"
                      + where + " ORDER BY created DESC,version DESC,id LIMIT 51 OFFSET ?", (*values, page * 50)).fetchall()

    def field(key, caption, kind):
        return f'<label>{t(caption)}<input name="{key}" type="{kind}" value="{escape(fields[key])}"></label>'

    def select(key, caption, options):
        choices = "".join(f'<option value="{option}"{" selected" if fields[key] == option else ""}>{t(option)}</option>'
                          for option in options)
        return f'<label>{t(caption)}<select name="{key}"><option value="">{t("any")}</option>{choices}</select></label>'

    form = ('<form class="actions" action="/admin/invoices">' + field("q", "search", "search") +
            select("kind", "kind", KINDS) + select("status", "status", STATES) +
            select("payment_status", "payment_status", PAYMENT) + field("from", "from", "date") +
            field("to", "to", "date") + f'<button>{t("filter")}</button></form>')
    if not rows:
        return form + f'<p>{t("empty")}</p>'
    content = table(locale, ("number", "order", "kind", "status", "payment_status", "issue_date"),
        ((f'<a href="/admin/invoices/{row["id"]}">{escape(row["number"])}</a>', escape(row["order_id"]),
          t(row["kind"]), t(row["status"]), t(row["payment_status"]), str(datetime.fromtimestamp(row["created"], ZoneInfo("America/Los_Angeles")).date()))
         for row in rows[:50]), translate=label)
    if len(rows) > 50:
        from urllib.parse import urlencode
        content += f'<p><a href="/admin/invoices?{escape(urlencode({**fields, "page": page + 1}))}">{t("older")}</a></p>'
    return form + content


def details(db, locale, row):
    t = lambda key: escape(label(locale, key))
    stored = json.loads(row["snapshot"])
    content = (f'<p><a href="/admin/orders/{row["order_id"]}">{t("order")} {row["order_id"]}</a></p>'
               f'<p>{t(row["kind"])} · {t(row["status"])} · {escape(row["locale"])} · {t("version")} {row["version"]} · '
               f'{t("revision")} {row["revision"]}</p>')
    los_angeles = ZoneInfo("America/Los_Angeles")
    stamp = lambda value: datetime.fromtimestamp(value, los_angeles).strftime("%Y-%m-%d %H:%M %Z")
    for key, value in (("issue_date", stamp(row["created"])), ("generated", stamp(row["generated"]) if row["generated"] else ""),
                       ("total", amount(stored["total"], stored["currency"])),
                       ("outstanding", amount(stored["outstanding"], stored["currency"])),
                       ("source", row["event_id"]), ("reason", stored["reason"]),
                       ("checksum", row["checksum"]), ("failure", row["failure"])):
        if value:
            content += f'<p>{t(key)} · {escape(value)}</p>'
    if row["status"] == "ready":
        content += f'<p><a href="/admin/invoices/{row["id"]}.pdf">{t("download")}</a></p>'
    elif row["status"] == "failed":
        content += (f'<form action="/admin/invoices/{row["id"]}/retry" method="post">'
                    f'<input type="hidden" name="retry" value="1"><button>{t("retry")}</button></form>')
    return content + order_section(locale, history(db, row["order_id"]))

import json
from datetime import datetime, timedelta
from html import escape
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from business import DEVELOPMENT, LOCALES
import customer_smtp
from invoice_admin import day_start
from notification_templates import ATTACHMENT_TEXT, BALANCE_URL, INVOICE_URL, MESSAGES, ORDER_URL
from payment_admin import table

COPY = {
    "notifications": ("Ծանուցումներ", "Notifications", "Уведомления"),
    "queue_overview": ("Ընթացիկ միջավայրի հերթ", "Queue for this environment", "Очередь текущей среды"),
    "smtp_health": ("Էլ. փոստի կարգավորում", "Email configuration health", "Проверка настроек почты"),
    "local_capture": ("Տեղային պահպանում", "Local capture mode", "Режим локального сохранения"),
    "smtp_disabled": ("SMTP առաքումն անջատված է", "SMTP delivery disabled", "Отправка SMTP отключена"),
    "smtp_approval_required": ("Պահանջվում է հաստատում", "Explicit approval required", "Требуется явное подтверждение"),
    "smtp_invalid": ("SMTP կարգավորումն անավարտ է", "SMTP configuration incomplete", "Настройки SMTP не завершены"),
    "smtp_ready": ("SMTP տվյալներն անցել են տեղային ստուգումը", "SMTP settings passed offline validation", "Настройки SMTP прошли локальную проверку"),
    "smtp_host": ("SMTP սերվեր", "SMTP host", "Сервер SMTP"),
    "smtp_tls": ("TLS եղանակ", "TLS mode", "Режим TLS"),
    "smtp_connection_settings": ("Պորտ և կապի սպասման ժամանակ", "Port and timeout", "Порт и тайм-аут"),
    "smtp_auth": ("SMTP մուտքի տվյալների զույգ", "SMTP authentication pair", "Пара данных SMTP-аутентификации"),
    "smtp_sender": ("Ուղարկող և պատասխանի հասցե", "Sender and reply-to", "Отправитель и адрес ответа"),
    "smtp_public_url": ("Հանրային HTTPS հասցե", "Public HTTPS application URL", "Публичный HTTPS-адрес"),
    "smtp_signing": ("Հղումների բանալի", "Link signing key", "Ключ подписи ссылок"),
    "smtp_retry": ("Կրկնման կարգավորումներ", "Retry policy", "Политика повторов"),
    "smtp_checked": ("Ստուգված է", "Passed", "Пройдено"),
    "smtp_missing": ("Կարգավորում է պահանջվում", "Configuration needed", "Требуется настройка"),
    "smtp_offline": ("Ստուգումը կապ չի հաստատում SMTP սերվերի հետ։", "This check does not contact the SMTP server.", "Проверка не подключается к SMTP-серверу."),
    "delivery_scope": ("Առաքման միջավայր", "Delivery scope", "Среда доставки"),
    "development": ("Փորձնական", "Development", "Тестовая"),
    "production": ("Արտադրական", "Production", "Рабочая"),
    "mailbox": ("Փորձնական փոստարկղ", "Development mailbox", "Тестовый почтовый ящик"),
    "recipient": ("Ստացող", "Recipient", "Получатель"),
    "subject": ("Թեմա", "Subject", "Тема"),
    "language": ("Լեզու", "Language", "Язык"),
    "kind": ("Տեսակ", "Type", "Тип"),
    "status": ("Կարգավիճակ", "Status", "Статус"),
    "attempts": ("Փորձեր", "Attempts", "Попытки"),
    "created": ("Ստեղծվել է", "Created", "Создано"),
    "sent_at": ("Ընդունվել է", "Accepted at", "Принято"),
    "next_retry": ("Հաջորդ փորձ", "Next attempt", "Следующая попытка"),
    "failure": ("Խափանում", "Failure", "Ошибка"),
    "reference": ("Առաքման համար", "Transport reference", "Номер отправки"),
    "invoice": ("Հաշիվ", "Invoice", "Счёт"),
    "attachment": ("Կից PDF", "PDF attachment", "PDF-вложение"),
    "link": ("Անձնական հղում", "Private download link", "Закрытая ссылка"),
    "none": ("Չկա", "None", "Нет"),
    "order": ("Պատվեր", "Order", "Заказ"),
    "html": ("HTML նախադիտում", "HTML preview", "Просмотр HTML"),
    "plain": ("Պարզ տեքստ", "Plain text", "Простой текст"),
    "mime": ("Ներբեռնել նամակը", "Download captured email", "Скачать письмо"),
    "pending": ("Հերթում է", "Pending", "В очереди"),
    "processing": ("Մշակվում է", "Processing", "Обрабатывается"),
    "sent": ("Ընդունված է", "Accepted by transport", "Принято транспортом"),
    "retry": ("Կրկին փորձել", "Retry", "Повторить"),
    "retry_status": ("Կրկնման հերթում է", "Retry scheduled", "Повтор запланирован"),
    "failed": ("Ձախողվել է", "Failed", "Ошибка"),
    "cancelled": ("Չեղարկված է", "Cancelled", "Отменено"),
    "uncertain": ("Արդյունքն անորոշ է", "Outcome uncertain", "Результат неизвестен"),
    "reason": ("Պատճառ", "Reason", "Причина"),
    "confirm": ("Հաստատում եմ գործողությունը", "I confirm this action", "Подтверждаю действие"),
    "resend": ("Նորից ուղարկել", "Resend", "Отправить повторно"),
    "resend_of": ("Սկզբնական ծանուցում", "Original notification", "Исходное уведомление"),
    "cancel": ("Չեղարկել ուղարկումը", "Cancel delivery", "Отменить отправку"),
    "accepted": ("Հաստատել SMTP ընդունումը", "Confirm SMTP acceptance", "Подтвердить приём SMTP"),
    "not_accepted": ("Կրկնել՝ ընդունումը բացառելուց հետո", "Retry after ruling out acceptance", "Повторить после проверки, что письмо не принято"),
    "simulate": ("Նմանակել հաջորդ փորձի խափանումը", "Simulate next delivery failure", "Имитировать ошибку следующей отправки"),
    "search": ("Էլ․ փոստ կամ պատվերի համար", "Email or order reference", "Почта или номер заказа"),
    "from": ("Սկսած", "From", "С"),
    "to": ("Մինչև", "To", "По"),
    "all": ("Բոլորը", "All", "Все"),
    "filter": ("Զտել", "Filter", "Фильтр"),
    "older": ("Նախորդ արդյունքները", "Older results", "Более ранние результаты"),
    "newer": ("Ավելի նոր արդյունքներ", "Newer results", "Более свежие результаты"),
    "empty": ("Ծանուցումներ չկան", "No notifications", "Уведомлений нет"),
    "captured": ("Պահված է փորձնական փոստարկղում", "Captured in local mailbox", "Сохранено в тестовом ящике"),
    "error": ("Գործողությունը հասանելի չէ։ Ստուգեք տվյալները։", "Action unavailable. Check the status and details.", "Действие недоступно. Проверьте статус и данные."),
    "access_revoked": ("Պատվերի հղումը կասեցված է", "Order access is revoked", "Доступ к заказу отозван"),
    "missing_pdf": ("PDF-ը չի գտնվել", "PDF unavailable", "PDF недоступен"),
    "invalid_pdf": ("PDF-ի ամբողջականությունը չի հաստատվել", "PDF integrity check failed", "Проверка целостности PDF не пройдена"),
    "invalid_recipient": ("Էլ․ հասցեն անվավեր է", "Invalid recipient address", "Недействительный адрес получателя"),
    "configuration": ("Կարգավորումն անավարտ է", "Mail configuration incomplete", "Настройка почты не завершена"),
    "smtp_outcome_unknown": ("SMTP արդյունքն անհայտ է", "SMTP acceptance unknown", "Приём SMTP неизвестен"),
    "smtp_tls_verification": ("TLS վկայագիրը չի հաստատվել", "SMTP TLS certificate verification failed", "Сертификат TLS не прошёл проверку"),
    "smtp_auth_rejected": ("SMTP մուտքը մերժվել է", "SMTP authentication rejected", "Аутентификация SMTP отклонена"),
    "keychain_unavailable": ("Keychain-ը հասանելի չէ", "SMTP credential unavailable in Keychain", "Пароль SMTP недоступен в Связке ключей"),
    "smtp_security_unavailable": ("SMTP պաշտպանությունը հասանելի չէ", "Required SMTP TLS or authentication unavailable", "Требуемые TLS или аутентификация SMTP недоступны"),
    "smtp_connection": ("SMTP կապի խնդիր", "SMTP connection failed", "Ошибка подключения SMTP"),
    "smtp_temporary": ("Ժամանակավոր SMTP մերժում", "Temporary SMTP rejection", "Временный отказ SMTP"),
    "smtp_rejected": ("SMTP մերժում", "SMTP rejected message", "SMTP отклонил письмо"),
    "payment_changed": ("Վճարման վիճակը փոխվել է", "Payment state changed", "Статус оплаты изменился"),
    "abandoned": ("Ընդհատված փորձը վերականգնվել է", "Interrupted attempt recovered", "Прерванная попытка восстановлена"),
    "simulated_failure": ("Փորձնական խափանում", "Simulated delivery failure", "Тестовая ошибка отправки"),
}
STATES = ("pending", "processing", "sent", "retry", "failed", "uncertain", "cancelled")


def label(locale, key):
    index = LOCALES.index(locale)
    if key in COPY:
        return COPY[key][index]
    return MESSAGES[key][0][index] if key in MESSAGES else str(key)


def status(locale, row):
    if row["status"] == "sent" and row["provider_reference"] == "local_capture":
        return label(locale, "captured")
    return label(locale, "retry_status" if row["status"] == "retry" else row["status"])


def date(timestamp):
    return datetime.fromtimestamp(timestamp, ZoneInfo("America/Los_Angeles")).strftime("%Y-%m-%d %H:%M %Z") if timestamp else "—"


def rows_for_order(db, order):
    return db.execute("SELECT * FROM notification_jobs WHERE order_id=? ORDER BY created DESC,id LIMIT 100", (order,)).fetchall()


def records(locale, rows):
    def lines():
        for row in rows:
            invoice = f'<a href="/admin/invoices/{row["invoice_id"]}">v{row["invoice_version"]}</a>' if row["invoice_id"] else "—"
            yield (f'<a href="/admin/notifications/{row["id"]}">{escape(row["subject"])}</a>',
                   escape(MESSAGES[row["kind"]][0][LOCALES.index(locale)]),
                   escape(row["recipient"]), escape(row["locale"]), invoice, escape(status(locale, row)), str(row["attempts"]),
                   date(row["created"]), date(row["sent"]), escape(label(locale, row["failure"])) if row["failure"] else "—")
    columns = ("subject", "kind", "recipient", "language", "invoice", "status", "attempts", "created", "sent_at", "failure")
    return table(locale, columns, lines(), translate=label) if rows else f'<p>{escape(label(locale, "empty"))}</p>'


def configuration_health(locale):
    state, issues, _ = customer_smtp.health(DEVELOPMENT)
    t = lambda key: escape(label(locale, key))
    checks = ("smtp_host", "smtp_tls", "smtp_connection_settings", "smtp_auth", "smtp_sender",
              "smtp_public_url", "smtp_signing", "smtp_retry")
    items = "".join(f'<li>{t(key)} · {t("smtp_missing" if key in issues else "smtp_checked")}</li>' for key in checks)
    return f'<section class="notice"><h2>{t("smtp_health")}</h2><p>{t(state)}</p><p>{t("smtp_offline")}</p><ul>{items}</ul></section>'


def listing(db, locale, query, mailbox=False):
    t = lambda key: escape(label(locale, key))
    fields = {key: query.get(key, [""])[0][:254] for key in ("q", "kind", "status", "from", "to")}
    clauses, args = (["provider_reference='local_capture'"] if mailbox else []), []
    if fields["q"]:
        pattern = "%" + fields["q"].lower() + "%"
        clauses.append("(LOWER(recipient) LIKE ? OR LOWER(order_id) LIKE ?)")
        args.extend([pattern, pattern])
    for key, options in (("kind", MESSAGES), ("status", STATES)):
        if fields[key] in options:
            clauses.append(key + "=?")
            args.append(fields[key])
    for key in ("from", "to"):
        if fields[key]:
            try:
                value = datetime.fromisoformat(fields[key]).date()
                bound = day_start((value + timedelta(days=key == "to")).isoformat())
                args.append(bound)
                clauses.append("created<?" if key == "to" else "created>=?")
            except (ValueError, OverflowError, OSError):
                fields[key] = ""
    try:
        page = min(100_000, max(0, int(query.get("page", ["0"])[0])))
    except ValueError:
        page = 0
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    rows = db.execute("SELECT * FROM notification_jobs" + where + " ORDER BY created DESC,id LIMIT 51 OFFSET ?",
                      (*args, page * 50)).fetchall()
    path = "/admin/notifications/mailbox" if mailbox else "/admin/notifications"
    form = f'<form class="actions" action="{path}">'
    for key in ("q", "from", "to"):
        form += f'<label>{t("search" if key == "q" else key)}<input type="{"search" if key == "q" else "date"}" name="{key}" value="{escape(fields[key])}"></label>'
    for key, options in (("kind", MESSAGES), ("status", STATES)):
        form += f'<label>{t(key)}<select name="{key}"><option value="">{t("all")}</option>'
        for option in options:
            text = MESSAGES[option][0][LOCALES.index(locale)] if key == "kind" else label(locale, "retry_status" if option == "retry" else option)
            form += f'<option value="{option}"{" selected" if fields[key] == option else ""}>{escape(text)}</option>'
        form += "</select></label>"
    form += f'<button>{t("filter")}</button></form>'
    if DEVELOPMENT and not mailbox:
        form = f'<p><a href="/admin/notifications/mailbox">{t("mailbox")}</a></p>' + form
    if not mailbox:
        scope = "development" if DEVELOPMENT else "production"
        counts = {row["status"]: row["count"] for row in db.execute(
            "SELECT status,COUNT(*) AS count FROM notification_jobs WHERE delivery_scope=? GROUP BY status", (scope,)
        )}
        shortcuts = " ".join(f'<a href="{path}?status={key}">{t("retry_status" if key == "retry" else key)} · {counts.get(key, 0)}</a>'
                             for key in ("pending", "retry", "failed", "uncertain"))
        form = (configuration_health(locale) + f'<h2>{t("queue_overview")}</h2><p class="actions">{shortcuts}</p>' + form)
    if mailbox:
        form = f'<p><a href="/admin/notifications">{t("notifications")}</a></p>' + form
    content = form + records(locale, rows[:50])
    for show, number, caption in ((page > 0, page - 1, "newer"), (len(rows) > 50, page + 1, "older")):
        if show:
            content += f'<p><a href="{path}?{escape(urlencode({**fields, "page": number}))}">{t(caption)}</a></p>'
    return content


def preview(db, row, field):
    saved = db.execute("SELECT " + ("html" if field == "html" else "plain") +
                       " FROM notification_attempts WHERE job_id=? AND plain IS NOT NULL ORDER BY started DESC,id DESC LIMIT 1",
                       (row["id"],)).fetchone()
    if saved:
        return saved[field]
    content = json.loads(row["snapshot"])[field]
    for marker in (ORDER_URL, INVOICE_URL, BALANCE_URL, ATTACHMENT_TEXT, "[MT::BALANCE_HTML]", "[MT::BALANCE_TEXT]"):
        content = content.replace(marker, "#" if marker.startswith("https://") else "")
    return content


def details(db, locale, row):
    t = lambda key: escape(label(locale, key))
    path = "/admin/notifications/" + row["id"]
    result = f'<p><a href="/admin/orders/{row["order_id"]}">{t("order")} {row["order_id"]}</a></p>'
    if row["resend_of"]:
        result += f'<p><a href="/admin/notifications/{row["resend_of"]}">{t("resend_of")}</a></p>'
    result += records(locale, [row]) + f'<p>{t("delivery_scope")} · {t(row["delivery_scope"])}</p>'
    if row["next_retry"] and row["status"] in ("pending", "retry"):
        result += f'<p>{t("next_retry")} · {date(row["next_retry"])}</p>'
    if row["provider_reference"] and row["provider_reference"] != "local_capture":
        result += f'<p>{t("reference")} · {escape(row["provider_reference"])}</p>'
    result += f'<p><a href="{path}/html">{t("html")}</a> · <a href="{path}/plain">{t("plain")}</a></p>'
    if row["invoice_id"]:
        mode = row["attachment_mode"]
        result += f'<p><a href="/admin/invoices/{row["invoice_id"]}.pdf">{t(mode if mode in ("attachment", "link") else "invoice")}</a></p>'
    if DEVELOPMENT and row["provider_reference"] == "local_capture":
        result += f'<p><a href="{path}/message.eml">{t("mime")}</a></p>'
    attempts = db.execute("SELECT started,finished,outcome,failure FROM notification_attempts WHERE job_id=? "
                          "ORDER BY started DESC,id DESC", (row["id"],)).fetchall()
    result += table(locale, ("created", "sent_at", "status", "failure"),
                    ((date(r["started"]), date(r["finished"]), t("retry_status" if r["outcome"] == "retry" else r["outcome"]),
                      t(r["failure"]) if r["failure"] else "—") for r in attempts), translate=label)
    actions = {"sent": ("resend",), "uncertain": ("accepted", "not_accepted", "cancel"),
               "pending": ("cancel",), "retry": ("retry", "cancel"), "failed": ("retry", "cancel")}
    scope = "development" if DEVELOPMENT else "production"
    enabled = actions.get(row["status"], ()) if row["delivery_scope"] == scope else ()
    if DEVELOPMENT and row["delivery_scope"] == scope and row["status"] in ("pending", "retry"):
        enabled += ("simulate",)
    for action in enabled:
        check = (f'<label><input type="checkbox" name="confirmed" value="1" required> {t("confirm")}</label>'
                 if action in ("resend", "accepted", "not_accepted") else "")
        result += (f'<form method="post" action="{path}"><input type="hidden" name="action" value="{action}">'
                   f'<label>{t("reason")}<input name="reason" required maxlength="500"></label>{check}<button>{t(action)}</button></form>')
    return result

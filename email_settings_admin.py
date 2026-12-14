"""Super Admin UI for the main localhost SMTP test settings."""
from html import escape
import secrets

from business import LOCALES
import restricted_smtp as smtp

COPY = {
    "title": ("Էլ․ փոստի կարգավորումներ", "Email Settings", "Настройки электронной почты"),
    "enabled": ("Նամակների ավտոմատ ուղարկում", "Automatic Email Delivery", "Автоматическая отправка писем"),
    "sender_name": ("Ուղարկողի անուն", "Sender name", "Имя отправителя"),
    "sender_email": ("Ուղարկողի հասցե", "Sender email", "Адрес отправителя"),
    "recipient": ("Հաստատված փորձնական ստացող", "Approved test recipient", "Разрешённый тестовый получатель"),
    "credential": ("Գաղտնաբառի վիճակը Keychain-ում", "SMTP credential status", "Состояние пароля в Связке ключей"),
    "health": ("SMTP կապ և առաքում", "SMTP connection and delivery health", "Соединение SMTP и доставка"),
    "events": ("Ծանուցման իրադարձություններ", "Notification events", "События уведомлений"),
    "received": ("Պատվերն ընդունված է", "Order received", "Заказ получен"),
    "deposit": ("Կանխավճար և նախնական հաշիվ", "Deposit received with Preliminary Invoice PDF", "Предоплата и предварительный счёт PDF"),
    "save": ("Պահպանել կարգավորումները", "Save Settings", "Сохранить настройки"),
    "test": ("Ուղարկել փորձնական նամակ", "Send Test Email", "Отправить тестовое письмо"),
    "approve": ("Հաստատել", "Confirm", "Подтвердить"),
    "cancel": ("Չեղարկել", "Cancel", "Отмена"),
    "confirm_save": ("Թույլատրե՞լ փորձնական նամակները միայն նշված ստացողին։", "Approve real delivery for new synthetic test orders to this recipient only?", "Разрешить отправку писем по новым тестовым заказам только этому получателю?"),
    "confirm_test": ("Ուղարկե՞լ մեկ իրական փորձնական նամակ այս հասցեին։", "Send one real TEST email to this address?", "Отправить одно реальное тестовое письмо на этот адрес?"),
    "checkout": ("Սկսել փորձնական պատվերը", "Start synthetic test checkout", "Начать тестовое оформление заказа"),
    "confirm_checkout": ("Բացել մեկ փորձնական պատվեր թույլատրված հասցեով։", "Authorize one new synthetic checkout for the approved recipient.", "Разрешить оформление одного нового тестового заказа для этого получателя."),
    "local": ("Տեղական փոստարկղ", "Local capture", "Локальный перехват"),
    "unchecked": ("Չի ստուգվել", "Worker has not checked yet", "Рабочий процесс ещё не проверил"),
    "unavailable": ("Անհասանելի է", "Unavailable or access denied", "Недоступно или доступ запрещён"),
    "missing": ("Չի գտնվել", "No Keychain credential found", "Пароль в Связке ключей не найден"),
    "ready": ("Աշխատիչը կարդացել է Keychain-ից", "Worker read the Keychain credential", "Рабочий процесс прочитал пароль из Связки ключей"),
    "waiting": ("Կապը դեռ չի ստուգվել", "Awaiting an approved SMTP submission", "Ожидается разрешённая отправка SMTP"),
    "sent": ("SMTP-ն ընդունել է նամակը", "SMTP accepted", "Письмо принято SMTP"),
    "failed": ("Ուղարկումը ձախողվել է", "Submission failed", "Ошибка отправки"),
    "retry": ("Կրկնափորձ է սպասվում", "Retry pending", "Ожидается повтор"),
    "uncertain": ("Արդյունքն անհայտ է", "Delivery outcome unknown", "Результат доставки неизвестен"),
    "queued": ("Հերթագրված է", "Queued", "В очереди"),
    "sending": ("Ուղարկվում է", "Sending", "Отправляется"),
    "cancelled": ("Չեղարկվել է", "Cancelled", "Отменено"),
    "unapproved": ("Ստուգեք տեղական կարգավորումները և հաստատումը։", "Local settings or approval do not permit this action.", "Локальные настройки или разрешение не допускают это действие."),
}


def text(locale, key):
    return escape(COPY[key][LOCALES.index(locale)])


def page(db, locale):
    config = smtp.settings(db)
    title = lambda key: text(locale, key)
    worker = smtp.credential_status()
    health = db.execute(
        "SELECT status,failure FROM ("
        "SELECT j.status,j.failure,COALESCE(j.last_attempt,j.created) AS updated FROM notification_jobs j "
        "JOIN local_smtp_orders o ON o.order_id=j.order_id "
        "WHERE j.provider_reference LIKE ? AND o.approval=? "
        "UNION ALL SELECT status,failure,created AS updated FROM local_smtp_tests WHERE approval=?"
        ") samples ORDER BY updated DESC LIMIT 1", ("%@mail.ru>", config["approval"], config["approval"])).fetchone()
    health_text = title(health["status"] if health and health["status"] in COPY else ("waiting" if config["enabled"] else "local"))
    if health and health["failure"]:
        from notification_admin import label
        health_text += " · " + escape(label(locale, health["failure"]))

    def check(key, label):
        checked = " checked" if config[key] else ""
        switch = ' role="switch"' if key == "enabled" else ""
        return f'<label><input type="checkbox" name="{key}" value="1"{checked}{switch}> {title(label)}</label>'

    facts = (("sender_name", config["sender_name"]), ("sender_email", config["sender_email"]),
             ("recipient", config["recipient"]), ("credential", title(worker)), ("health", health_text))
    rows = "".join(f"<dt>{title(key)}</dt><dd>{escape(value) if key not in ('credential','health') else value}</dd>"
                   for key, value in facts)
    return ('<link rel="stylesheet" href="/email-settings.css"><section class="email-settings">'
            f'<form method="post" action="{smtp.SETTINGS}" class="email-settings-card">'
            f'{check("enabled", "enabled")}<dl>{rows}</dl>'
            f'<fieldset><legend>{title("events")}</legend>{check("received", "received")}{check("deposit", "deposit")}</fieldset>'
            f'<input type="hidden" name="id" value="{secrets.token_hex(16)}">'
            '<div class="actions">'
            f'<button class="button primary" name="action" value="save">{title("save")}</button>'
            f'<button class="button outline" name="action" value="test"{" disabled" if not smtp.active(config) else ""}>{title("test")}</button>'
            '</div></form></section>')


def confirmation(locale, action, data=None):
    path = smtp.CHECKOUT if action == "checkout" else smtp.SETTINGS
    keys = ("enabled", "received", "deposit", "id")
    hidden = "".join(f'<input type="hidden" name="{key}" value="{escape(data[key], quote=True)}">'
                     for key in keys if data and key in data)
    return ('<link rel="stylesheet" href="/email-settings.css"><section class="email-settings-card">'
            f'<p>{text(locale, "confirm_" + action)}</p><p><strong>{escape(smtp.RECIPIENT)}</strong></p>'
            f'<form method="post" action="{path}">{hidden}<input type="hidden" name="action" value="{action}">'
            '<input type="hidden" name="confirmed" value="1"><div class="actions">'
            f'<a class="button outline" href="{smtp.SETTINGS}">{text(locale, "cancel")}</a>'
            f'<button class="button primary">{text(locale, "approve")}</button></div></form></section>')

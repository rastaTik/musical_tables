"""Localized Security Center within the administrator dashboard."""
from datetime import datetime, timezone
from html import escape

from business import LOCALES

COPY = {
    "security": ("Անվտանգության կենտրոն", "Security Center", "Центр безопасности"),
    "factor": ("Հաստատիչի կամ վերականգնման կոդ", "Authenticator or recovery code", "Код приложения или код восстановления"),
    "active": ("Երկգործոն պաշտպանությունը միացված է", "Two-factor authentication enabled", "Двухфакторная защита включена"),
    "inactive": ("Երկգործոն պաշտպանությունն անջատված է", "Two-factor authentication disabled", "Двухфакторная защита выключена"),
    "enroll": ("Կարգավորել երկգործոն պաշտպանությունը", "Set up two-factor authentication", "Настроить двухфакторную защиту"),
    "activate": ("Հաստատել և միացնել", "Verify and enable", "Проверить и включить"),
    "disable": ("Անջատել պաշտպանությունը", "Disable two-factor authentication", "Отключить двухфакторную защиту"),
    "scan": ("Սկանավորեք պատկերը ձեր հաստատիչ հավելվածով։", "Scan with your authenticator app.", "Отсканируйте код в приложении-аутентификаторе."),
    "setup_code": ("Հաստատիչի վեցանիշ կոդ", "Six-digit authenticator code", "Шестизначный код приложения"),
    "codes": ("Ստեղծել նոր վերականգնման կոդեր", "Regenerate recovery codes", "Создать новые коды восстановления"),
    "remaining": ("Մնացած վերականգնման կոդերը", "Unused recovery codes", "Неиспользованные коды восстановления"),
    "save_codes": ("Պահպանեք այս մեկանգամյա կոդերն ապահով վայրում։ Դրանք այլևս չեն ցուցադրվի։", "Save these one-use codes securely. They will only be shown now.", "Сохраните эти одноразовые коды в безопасном месте. Они показаны только сейчас."),
    "sessions": ("Ակտիվ նստաշրջաններ", "Active sessions", "Активные сеансы"),
    "current": ("Ընթացիկ նստաշրջան", "Current session", "Текущий сеанс"),
    "remembered": ("Հիշված նստաշրջան", "Remembered session", "Запомненный сеанс"),
    "revoke": ("Ավարտել նստաշրջանը", "Revoke session", "Завершить сеанс"),
    "revoke_others": ("Ավարտել մյուս նստաշրջանները", "Revoke other sessions", "Завершить другие сеансы"),
    "activity": ("Վերջին անվտանգության գործողություններ", "Recent security activity", "Недавние события безопасности"),
    "reauth": ("Կրկին հաստատել մուտքը", "Confirm your identity", "Подтвердить личность"),
    "reauth_required": ("Հաստատեք ձեր ինքնությունը և կրկնեք գործողությունը։", "Confirm your identity, then retry the action.", "Подтвердите личность и повторите действие."),
    "password": ("Գաղտնաբառ", "Password", "Пароль"),
    "change_password": ("Փոխել գաղտնաբառը", "Change password", "Изменить пароль"),
    "new_password": ("Նոր գաղտնաբառ", "New password", "Новый пароль"),
    "confirm": ("Կրկնեք գաղտնաբառը", "Repeat password", "Повторить пароль"),
    "invalid_login": ("Չհաջողվեց հաստատել մուտքը։", "Authentication failed.", "Ошибка аутентификации."),
    "mfa_invalid": ("Կոդը բացակայում է, սխալ է կամ արդեն օգտագործված։", "The code is missing, invalid or already used.", "Код отсутствует, неверен или уже использован."),
    "mfa_unavailable": ("Հաստատիչը հասանելի չէ։ Դիմեք համակարգի տիրոջը։", "Authenticator setup is unavailable. Contact the system owner.", "Настройка аутентификатора недоступна. Обратитесь к владельцу системы."),
    "forbidden": ("Գործողությունն անհասանելի է։", "This action is unavailable.", "Действие недоступно."),
    "rate_limit": ("Սպասեք և կրկնեք փորձը։", "Wait before trying again.", "Подождите перед повторной попыткой."),
    "password_length": ("Օգտագործեք 12–128 նիշ։", "Use 12–128 characters.", "Используйте 12–128 символов."),
    "password_mismatch": ("Գաղտնաբառերը չեն համընկնում։", "The passwords do not match.", "Пароли не совпадают."),
    "login_success": ("Հաջող մուտք", "Successful sign-in", "Успешный вход"),
    "login_failure": ("Անհաջող մուտք", "Failed sign-in", "Неудачный вход"),
    "mfa_failure": ("Կոդի ստուգումը ձախողվեց", "Failed factor verification", "Неудачная проверка кода"),
    "recovery_used": ("Օգտագործվել է վերականգնման կոդ", "Recovery code used", "Использован код восстановления"),
    "mfa_enrolled": ("Երկգործոն պաշտպանությունը միացվեց", "Two-factor authentication enabled", "Двухфакторная защита включена"),
    "mfa_disabled": ("Երկգործոն պաշտպանությունն անջատվեց", "Two-factor authentication disabled", "Двухфакторная защита выключена"),
    "mfa_recovered": ("Հաստատիչը վերականգնվեց տեղական տերմինալից", "Authenticator reset from the local terminal", "Аутентификатор сброшен через локальный терминал"),
    "codes_regenerated": ("Կոդերը փոխարինվեցին", "Recovery codes replaced", "Коды восстановления заменены"),
    "session_revoked": ("Նստաշրջանն ավարտվեց", "Session revoked", "Сеанс завершён"),
    "reauthenticated": ("Ինքնությունը հաստատվեց", "Identity confirmed", "Личность подтверждена"),
    "account_changed": ("Ադմինիստրատորի հաշիվը փոխվեց", "Administrator account changed", "Учётная запись администратора изменена"),
    "role_changed": ("Իրավասությունները փոխվեցին", "Account privileges changed", "Права учётной записи изменены"),
    "password_changed": ("Գաղտնաբառը փոխվեց", "Password changed", "Пароль изменён"),
    "smtp_settings": ("Փոստի կարգավորումների գործողություն", "Email settings action", "Действие в настройках почты"),
    "financial_settings": ("Ֆինանսական կարգավորումները փոխվեցին", "Financial settings changed", "Финансовые настройки изменены"),
}


def label(locale, key):
    return escape(COPY.get(key, COPY["forbidden"])[LOCALES.index(locale)])


def field(locale, name, title, kind="password", autocomplete="off", required=True):
    return (f'<label>{label(locale, title)}<input name="{name}" type="{kind}" autocomplete="{autocomplete}" '
            f'maxlength="128"{" required" if required else ""}></label>')


def form(locale, action, button, fields=""):
    return (f'<form class="admin-account-form" method="post" action="/admin/security">'
            f'<input type="hidden" name="action" value="{action}">{fields}'
            f'<button class="button outline">{label(locale, button)}</button></form>')


def stamp(value):
    return datetime.fromtimestamp(value, timezone.utc).strftime("%Y-%m-%d %H:%M UTC") if value else "—"


def page(locale, overview, error=None, codes=()):
    actor, enabled, sessions, events, pending, count = overview
    text = lambda key: label(locale, key)
    factor = field(locale, "factor", "factor", "text", "one-time-code")
    status = f'<h2>{text("active" if enabled else "inactive")}</h2>'
    if enabled:
        status += f'<p>{text("remaining")} · {count}</p>'
        status += form(locale, "codes", "codes", factor) + form(locale, "disable", "disable", factor)
    elif pending:
        status += (f'<p>{text("scan")}</p><img width="200" height="200" src="/admin/security/qr" alt="{text("scan")}">'
                   + form(locale, "activate", "activate", field(locale, "factor", "setup_code", "text", "one-time-code")))
    else:
        status += form(locale, "enroll", "enroll")
    feedback = f'<p role="alert">{text(error)}</p>' if error else ""
    if codes:
        feedback += f'<section><p>{text("save_codes")}</p><ul>' + "".join(f'<li><code>{escape(code)}</code></li>' for code in codes) + "</ul></section>"
    current_password = field(locale, "password", "password", autocomplete="current-password")
    reauth = form(locale, "reauth", "reauth", current_password + (factor if enabled else ""))
    password = form(locale, "password", "change_password",
                    field(locale, "password", "new_password", autocomplete="new-password") +
                    field(locale, "confirm", "confirm", autocomplete="new-password"))
    session_list = []
    for row in sessions:
        ref = row["session_ref"]
        date = stamp(row["last_seen"])
        if actor["session_ref"] == ref:
            session_list.append(f'<li><strong>{text("current")}</strong> · {date}</li>')
        else:
            field_ref = f'<input type="hidden" name="session_ref" value="{escape(ref)}">'
            remembered = f' · {text("remembered")}' if row["remembered"] else ""
            session_list.append(f'<li>{date}{remembered}{form(locale, "revoke", "revoke", field_ref)}</li>')
    activity = "".join(f'<li data-security-event="{escape(row["event"])}">'
                       f'{stamp(row["created_at"])} · {text(row["event"])}</li>' for row in events)
    return (feedback + f'<section>{status}</section><section><h2>{text("reauth")}</h2>{reauth}{password}</section>'
            f'<section><h2>{text("sessions")}</h2><ul>{"".join(session_list)}</ul>{form(locale, "revoke_others", "revoke_others")}</section>'
            f'<section><h2>{text("activity")}</h2><ul>{activity}</ul></section>')

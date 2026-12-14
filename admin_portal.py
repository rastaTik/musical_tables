"""Localized administrator login, recovery and dashboard navigation."""
import html
from urllib.parse import urlencode, urlsplit

from admin_auth import ROLES
import security_admin
import system_admin
from admin_policy import SYSTEM

LANGUAGES = (("hy", "Հայերեն"), ("en", "English"), ("ru", "Русский"))

WORDS = {
    "panel": ("Կառավարման վահանակ", "Administration", "Администрирование"),
    "sign_in": ("Մուտք գործել", "Sign in", "Войти"),
    "login_help": ("Մուտք գործեք կառավարման վահանակ։", "Sign in to manage Musical Tables.", "Войдите, чтобы управлять Musical Tables."),
    "email": ("Էլ․ փոստ", "Email address", "Электронная почта"),
    "password": ("Գաղտնաբառ", "Password", "Пароль"),
    "new_password": ("Նոր գաղտնաբառ", "New password", "Новый пароль"),
    "optional_password": ("Նոր գաղտնաբառ (ըստ ցանկության)", "New password (optional)", "Новый пароль (необязательно)"),
    "confirm_password": ("Կրկնեք գաղտնաբառը", "Confirm password", "Повторите пароль"),
    "password_length": ("Գաղտնաբառը պետք է ունենա 12–128 նիշ։", "Use 12–128 characters for your password.", "Пароль должен содержать от 12 до 128 символов."),
    "show": ("Ցույց տալ", "Show", "Показать"),
    "hide": ("Թաքցնել", "Hide", "Скрыть"),
    "remember": ("Հիշել ինձ", "Remember me", "Запомнить меня"),
    "forgot": ("Մոռացե՞լ եք գաղտնաբառը։", "Forgot password?", "Забыли пароль?"),
    "loading": ("Խնդրում ենք սպասել…", "Please wait…", "Подождите…"),
    "sending": ("Ուղարկվում է…", "Sending…", "Отправка…"),
    "signing": ("Մուտք է գործում…", "Signing in…", "Выполняется вход…"),
    "reset": ("Վերականգնել գաղտնաբառը", "Reset password", "Сбросить пароль"),
    "reset_help": ("Մուտքագրեք ձեր հաշվի էլ․ հասցեն։", "Enter the email address for your account.", "Введите адрес вашей учётной записи."),
    "reset_choose": ("Ընտրեք նոր գաղտնաբառ։", "Choose a new password.", "Выберите новый пароль."),
    "reset_sent": ("Եթե հասցեն կապված է ակտիվ հաշվի հետ, կստանաք վերականգնման հղում։", "If this address belongs to an active account, a reset link will be sent.", "Если адрес принадлежит активной учётной записи, на него будет отправлена ссылка."),
    "reset_done": ("Գաղտնաբառը փոխվել է։ Մուտք գործեք նոր գաղտնաբառով։", "Your password was changed. Sign in with the new password.", "Пароль изменён. Войдите с новым паролем."),
    "send_link": ("Ուղարկել հղումը", "Send reset link", "Отправить ссылку"),
    "save_password": ("Պահպանել գաղտնաբառը", "Save password", "Сохранить пароль"),
    "back": ("Վերադառնալ մուտքի էջ", "Back to sign in", "Вернуться к входу"),
    "invalid_email": ("Մուտքագրեք վավեր էլ․ հասցե։", "Enter a valid email address.", "Введите действительный адрес электронной почты."),
    "invalid_login": ("Էլ․ հասցեն կամ գաղտնաբառը սխալ է։", "The email address or password is incorrect.", "Неверный адрес электронной почты или пароль."),
    "rate_limit": ("Չափազանց շատ փորձեր։ Փորձեք ավելի ուշ։", "Too many attempts. Try again later.", "Слишком много попыток. Повторите позже."),
    "password_mismatch": ("Գաղտնաբառերը չեն համընկնում։", "The passwords do not match.", "Пароли не совпадают."),
    "invalid_reset": ("Հղումն անվավեր է կամ ժամկետանց։ Խնդրեք նոր հղում։", "This link is invalid or has expired. Request a new link.", "Ссылка недействительна или устарела. Запросите новую ссылку."),
    "mail_unavailable": ("Էլ․ փոստով վերականգնումը հասանելի չէ։ Կապվեք ադմինիստրատորի հետ։", "Email recovery is unavailable. Contact your administrator.", "Восстановление по почте недоступно. Обратитесь к администратору."),
    "reset_email_body": ("Այս հղումը նախատեսված է մեկ օգտագործման համար և գործում է 30 րոպե։ Եթե դուք չեք պահանջել հղումը, անտեսեք նամակը։",
                         "This one-time link expires in 30 minutes. If you did not request a reset, you can ignore this email.",
                         "Эта одноразовая ссылка действует 30 минут. Если вы не запрашивали сброс, проигнорируйте письмо."),
    "orders": ("Պատվերներ", "Orders", "Заказы"),
    "notifications": ("Ծանուցումներ", "Notifications", "Уведомления"),
    "invoices": ("Հաշիվներ", "Invoices", "Счета"),
    "business": ("Բիզնեսի ամփոփում", "Business dashboard", "Бизнес-сводка"),
    "analytics": ("Վերլուծություն", "Analytics", "Аналитика"),
    "customers": ("Հաճախորդներ", "Customers", "Клиенты"),
    "payments": ("Վճարումների համադրում", "Payment reconciliation", "Сверка платежей"),
    "calendar": ("Օրացույց", "Calendar", "Календарь"),
    "classes": ("Դասընթացներ", "Classes", "Мастер-классы"),
    "boards": ("Առանձին տախտակներ", "Signature Boards", "Гастрономические доски"),
    "seasonal": ("Սեզոնային առաջարկներ", "Seasonal Offers", "Сезонные предложения"),
    "homepage": ("Գլխավոր էջի սահիկներ", "Homepage Hero Slider", "Слайды главной страницы"),
    "accounts": ("Ադմինիստրատորների հաշիվներ", "Administrator accounts", "Учётные записи администраторов"),
    "create": ("Ստեղծել հաշիվ", "Create account", "Создать учётную запись"),
    "edit": ("Խմբագրել", "Edit", "Изменить"),
    "role": ("Դեր", "Role", "Роль"),
    "super_admin": ("Գլխավոր ադմինիստրատոր", "Super Admin", "Суперадминистратор"),
    "admin": ("Ադմինիստրատոր", "Admin", "Администратор"),
    "staff": ("Աշխատակազմ", "Staff", "Сотрудник"),
    "enabled": ("Ակտիվ հաշիվ", "Active account", "Активная учётная запись"),
    "disabled": ("Անջատված հաշիվ", "Disabled account", "Отключённая учётная запись"),
    "save": ("Պահպանել", "Save changes", "Сохранить"),
    "sign_out": ("Դուրս գալ", "Sign out", "Выйти"),
    "forbidden": ("Այս բաժնի հասանելիության իրավունք չունեք։", "You do not have permission to access this section.", "У вас нет доступа к этому разделу."),
    "duplicate_email": ("Այս հասցեով հաշիվ արդեն կա։", "An account with this email already exists.", "Учётная запись с таким адресом уже существует."),
    "last_super": ("Պետք է մնա առնվազն մեկ ակտիվ գլխավոր ադմինիստրատոր։", "At least one active Super Admin must remain.", "Должен остаться хотя бы один активный суперадминистратор."),
    "invalid_role": ("Ընտրեք վավեր դեր։", "Choose a valid role.", "Выберите допустимую роль."),
    "missing_account": ("Հաշիվը չի գտնվել։", "The account could not be found.", "Учётная запись не найдена."),
    "language": ("Լեզու", "Language", "Язык"),
}


def tr(locale, key):
    return WORDS[key][("hy", "en", "ru").index(locale)]


def escape(value):
    return html.escape(str(value), quote=True)


def localized_links(locale, path, params=None):
    links = []
    for code, label in LANGUAGES:
        query = urlencode({**(params or {}), "lang": code})
        current = ' aria-current="page"' if code == locale else ""
        links.append(f'<a href="{escape(path + "?" + query)}" lang="{code}" hreflang="{code}"{current}>{label}</a>')
    return f'<nav class="admin-languages" aria-label="{tr(locale, "language")}">' + "".join(links) + "</nav>"


def layout(locale, title, content, mode):
    return (f'<!doctype html><html lang="{locale}"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta name="robots" content="noindex,nofollow">'
            f'<title>{escape(title)} | Musical Tables</title><link rel="stylesheet" href="/style.css">'
            '<link rel="stylesheet" href="/admin-portal.css"><script src="/admin-portal.js" defer></script>'
            f'</head><body class="{mode}">{content}</body></html>')


def password_field(locale, name, label, *, new=False, required=True):
    constraints = (' minlength="12"' if new else "") + (" required" if required else "")
    autocomplete = "new-password" if new else "current-password"
    return (f'<label for="{name}">{tr(locale, label)}</label><div class="admin-password">'
            f'<input type="password" id="{name}" name="{name}" maxlength="128" autocomplete="{autocomplete}"{constraints}>'
            f'<button type="button" data-password-toggle aria-controls="{name}" data-show="{tr(locale, "show")}" '
            f'data-hide="{tr(locale, "hide")}" aria-pressed="false" hidden>{tr(locale, "show")}</button></div>')


def email_field(locale, email=""):
    return (f'<label for="admin-email">{tr(locale, "email")}</label>'
            f'<input type="email" id="admin-email" name="email" value="{escape(email)}" autocomplete="username" '
            'inputmode="email" autocapitalize="none" spellcheck="false" maxlength="254" required>')


def feedback(locale, error=None, status=None):
    if error:
        message = security_admin.label(locale, error) if error.startswith("mfa_") else tr(locale, error)
        return f'<p class="admin-message error" role="alert">{message}</p>'
    return f'<p class="admin-message" role="status">{tr(locale, status)}</p>' if status else ""


def submit(locale, key, waiting="loading"):
    return f'<button class="button primary admin-submit" type="submit" data-waiting="{tr(locale, waiting)}">{tr(locale, key)}</button>'


def auth_page(locale, kind, email="", token="", error=None, status=None, remembered=False, can_reset=True):
    t = lambda key: tr(locale, key)
    if kind == "login":
        title, detail = t("sign_in"), t("login_help")
        fields = (email_field(locale, email) + password_field(locale, "password", "password")
                  + security_admin.field(locale, "factor", "factor", "text", "one-time-code", required=False))
        fields += (f'<div class="admin-login-options"><label class="admin-check"><input type="checkbox" name="remember" value="1"'
                   f'{" checked" if remembered else ""}>{t("remember")}</label><a href="/admin/forgot-password">{t("forgot")}</a></div>')
        form = f'<form method="post" action="/admin/login" data-auth-form>{fields}{submit(locale, "sign_in", "signing")}</form>'
        href, params = "/admin/login", None
    elif kind == "forgot":
        title, detail = t("reset"), t("reset_help")
        form = (f'<form method="post" action="/admin/forgot-password" data-auth-form>{email_field(locale, email)}{submit(locale, "send_link", "sending")}</form>'
                f'<a class="admin-back" href="/admin/login">{t("back")}</a>')
        href, params = "/admin/forgot-password", None
    else:
        title, detail = t("reset"), t("reset_choose") if can_reset else ""
        form = ""
        if can_reset:
            fields = password_field(locale, "password", "new_password", new=True) + password_field(locale, "confirm", "confirm_password", new=True)
            form = (f'<form method="post" action="/admin/reset-password" data-auth-form><input type="hidden" name="token" value="{escape(token)}">'
                    f'{fields}<p class="admin-hint">{t("password_length")}</p>{submit(locale, "save_password")}</form>')
        else:
            form = f'<a class="admin-back" href="/admin/forgot-password">{t("forgot")}</a>'
        form += f'<a class="admin-back" href="/admin/login">{t("back")}</a>'
        href, params = "/admin/reset-password", {"token": token} if can_reset else None
    main = (f'<main class="admin-card">{localized_links(locale, href, params)}'
            f'<header><a class="brand" href="/{locale}/">Musical Tables</a><p class="eyebrow">{t("panel")}</p>'
            f'<h1>{title}</h1><p>{detail}</p></header>{feedback(locale, error, status)}{form}</main>')
    return layout(locale, title, main, "admin-auth-page")


def dashboard(locale, path, account, heading, content, params=None):
    role = account["role"]
    routes = ["orders", "calendar", "classes"]
    if role != "staff":
        routes += ["business", "analytics", "customers", "payments", "invoices", "notifications", "boards", "seasonal", "homepage"]
    if role == "super_admin":
        routes.append("accounts")
    links = []
    for key in routes:
        target = "/admin/" + key
        current = ' aria-current="page"' if path == target or path.startswith(target + "/") or path == "/admin" and key == "orders" else ""
        links.append(f'<a href="{target}"{current}>{tr(locale, key)}</a>')
    if role == "super_admin":
        for target, key in zip(SYSTEM, ("health", "logs")):
            current = ' aria-current="page"' if path == target else ""
            links.append(f'<a href="{target}"{current}>{system_admin.title(locale, key)}</a>')
        import backup_admin
        current = ' aria-current="page"' if path == "/admin/backups" else ""
        links.append(f'<a href="/admin/backups"{current}>{backup_admin.label(locale, "title")}</a>')
    current = ' aria-current="page"' if path == "/admin/security" else ""
    links.append(f'<a href="/admin/security"{current}>{security_admin.label(locale, "security")}</a>')
    header = (f'<header class="admin-header"><a class="brand" href="/admin">Musical Tables</a>'
              f'<div class="admin-toolbar">{localized_links(locale, path, params)}'
              f'<span>{escape(account["email"])} · {tr(locale, role)}</span>'
              f'<form action="/admin/logout" method="post"><input type="hidden" name="logout" value="1"><button class="button outline" type="submit">{tr(locale, "sign_out")}</button></form></div>'
              f'<nav class="admin-nav" aria-label="{tr(locale, "panel")}">{"".join(links)}</nav></header>')
    return layout(locale, heading, header + f'<main class="section admin-main"><h1>{escape(heading)}</h1>{content}</main>', "admin-dashboard")


def account_list(locale, accounts):
    rows = []
    for account in accounts:
        state = tr(locale, "enabled" if account["enabled"] else "disabled")
        rows.append(f'<li><strong>{escape(account["email"])}</strong> · {tr(locale, account["role"])} · {state} '
                    f'<a class="text-link" href="/admin/accounts/{account["id"]}">{tr(locale, "edit")}</a></li>')
    return f'<p><a class="button primary" href="/admin/accounts/new">{tr(locale, "create")}</a></p><ul class="admin-accounts">{"".join(rows)}</ul>'


def account_form(locale, account, account_id, error=None):
    options = "".join(f'<option value="{role}"{" selected" if account.get("role") == role else ""}>{tr(locale, role)}</option>' for role in ROLES)
    enabled = " checked" if account.get("enabled") else ""
    creating = account_id == "new"
    return (feedback(locale, error) + f'<form class="admin-account-form" method="post" action="/admin/accounts/{account_id}" data-auth-form>'
            + email_field(locale, account.get("email", "")) +
            f'<label for="account-role">{tr(locale, "role")}</label><select id="account-role" name="role">{options}</select>'
            f'<label class="admin-check"><input type="checkbox" name="enabled" value="1"{enabled}>{tr(locale, "enabled")}</label>'
            + password_field(locale, "password", "new_password" if creating else "optional_password", new=True, required=creating) +
            f'<p class="admin-hint">{tr(locale, "password_length")}</p>' + submit(locale, "create" if creating else "save") + "</form>")

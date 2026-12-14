import base64
import calendar
import html
import json
import mimetypes
import os
import re
import secrets
from time import perf_counter
from threading import Event
from datetime import date
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import URLError
from urllib.parse import parse_qs, urlencode, urlsplit

from booking_calendar import Availability, change as change_calendar, order_services
import calendar_admin
from board_catalog import public_catalog, read_catalog, validate_catalog
from business import APP_ENV, CATALOG, CITIES, DEVELOPMENT, LOCALES, ROOT, Rejected, eligible_date, la_today
from database import migrate, transaction
from operations import capacity, create_booking, lookup, now, verify_payment_date
import admin_auth
import admin_mfa
import admin_policy
import admin_security
import security_admin
import observability
import system_admin
import backup_admin
import recovery
import admin_portal
import payment_admin
import invoice_admin
import invoices
import notifications
import notification_admin
import email_settings_admin
import restricted_smtp
import checkout
import customer_portal
import business_admin
import business_reports
import portal_access
import reconciliation as finance
import stripe_test
import seasonal_admin
import seasonal_compact
from seasonal import (CampaignValidation, DEFAULT_HOMEPAGE, MEDIA, campaign, can_fulfill, draft_campaign, hero_config, homepage_campaigns, image_exists,
                      storefront, validate_campaign, validate_hero)

PRIVATE_ROUTES = {"cart", "checkout", "order/success", "privacy", "terms", "cancellation-policy"}

PUBLIC = ROOT / "public"
ADMIN_PUBLIC = {"/admin/login", "/admin/forgot-password", "/admin/reset-password"}
ADMIN_ACCOUNT = re.compile(r"/admin/accounts/(new|[0-9a-f]{32})")
ADMIN_NOTIFICATION = re.compile(r"/admin/notifications/([0-9a-f]{32})(?:/(html|plain|message\.eml))?")
ADMIN_INVOICE = re.compile(r"/admin/invoices/([0-9a-f]{32})(\.pdf|/retry)?")
CUSTOMER_SYNC = re.compile(r"order/([A-Za-z0-9_-]{43})/sync")
ADMIN_PORTAL = re.compile(r"/admin/orders/([0-9a-f]{24})/portal")
CUSTOMER_INVOICE = re.compile(r"order/([A-Za-z0-9_-]{43})/invoices/([0-9a-f]{32})\.pdf")
ADMIN_CUSTOMER = re.compile(r"/admin/customers/([0-9a-f]{24})")
ADMIN_EXPORT = re.compile(r"/admin/business/export/(orders|customers|payments|outstanding|services)\.csv")
BUSINESS_PAGES = {
    "/admin/business": "business", "/admin/analytics": "analytics", "/admin/customers": "customers",
    "/admin/payments/overview": "finance",
}
ADMIN_ORDER = re.compile(r"/admin/orders/([0-9a-f]{24})")
DEFAULT_LOCALE = os.getenv("DEFAULT_LOCALE", "en")
ROUTES = {
    "", "catering", "catering/build-your-menu", "signature-boards", "seasonal",
    "weddings", "classes", "classes/los-angeles", "classes/yerevan", "shop",
    "gallery", "about", "contact", "faq", "cart", "checkout",
    "privacy", "terms", "cancellation-policy", "order/success",
}
DETAIL = re.compile(r"classes/(?:los-angeles|yerevan)/group")
SEASONAL_DETAIL = re.compile(r"seasonal/([a-z0-9][a-z0-9-]{0,47})")
SEASONAL_ADMIN = re.compile(r"/admin/seasonal/([a-z0-9][a-z0-9-]{0,47})(?:/(preview|data|action))?")
BOARD_DETAIL = re.compile(r"signature-boards/([a-z0-9][a-z0-9-]{0,47})")
TOKEN = re.compile(r"(?:order|pay)/([A-Za-z0-9_-]{43})")
COPY = {
    "en": ("Order summary", "Event date", "Total", "Deposit", "Status", "Pay test deposit", "Simulate deposit", "Page unavailable"),
    "hy": ("Պատվերի ամփոփում", "Միջոցառման ամսաթիվ", "Ընդհանուր գումար", "Կանխավճար", "Կարգավիճակ", "Վճարել փորձնական կանխավճարը", "Նմանակել կանխավճարը", "Էջը հասանելի չէ"),
    "ru": ("Сводка заказа", "Дата мероприятия", "Итого", "Предоплата", "Статус", "Внести тестовую предоплату", "Имитировать предоплату", "Страница недоступна"),
}
BOARD_COPY = {
    "hy": ("Ենթագումար", "Առաքման վճար", "Հարկ", "Մնացորդ", "Վերադառնալ զամբյուղ"),
    "en": ("Subtotal", "Delivery fee", "Tax", "Remaining balance", "Return to cart"),
    "ru": ("Подытог", "Плата за доставку", "Налог", "Остаток к оплате", "Вернуться в корзину"),
}
STATUSES = {
    "held": ("Date held", "Ամսաթիվը պահված է", "Дата зарезервирована"),
    "expired": ("Hold expired", "Ամրագրումն ավարտվել է", "Срок резерва истёк"),
    "awaiting_confirmation": ("Awaiting phone confirmation", "Սպասում է հեռախոսային հաստատման", "Ожидается подтверждение по телефону"),
    "confirmed": ("Confirmed", "Հաստատված է", "Подтверждено"),
    "cancelled": ("Cancelled", "Չեղարկված", "Отменено"),
    "payment_review": ("Payment under review", "Վճարումը ստուգվում է", "Платёж на проверке"),
}


def document(locale, title, content):
    return (f'<!doctype html><html lang="{locale}"><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">'
            f'<title>{title} | Musical Tables</title><link rel="stylesheet" href="/style.css">'
            f'<main class="section"><a class="brand" href="/{locale}/">Musical Tables</a><h1>{title}</h1>{content}</main>')


def public_document(locale, route):
    template = (PUBLIC / "index.html").read_text().replace('<html lang="hy">', f'<html lang="{locale}">')
    descriptions = {
        "hy": "Քեյթրինգ Լոս Անջելեսում և խոհարարական դասեր Լոս Անջելեսում ու Երևանում։",
        "en": "Bespoke catering and grazing boards in Los Angeles, and culinary classes in Los Angeles and Yerevan.",
        "ru": "Кейтеринг и гастрономические доски в Лос-Анджелесе, кулинарные мастер-классы в Лос-Анджелесе и Ереване.",
    }
    metadata = ['<meta name="robots" content="noindex,nofollow">']
    if route not in PRIVATE_ROUTES:
        origin = html.escape(stripe_test.BASE_URL, quote=True)
        address = f"{origin}/{locale}/{route}"
        metadata.extend([
            f'<link rel="canonical" href="{address}">',
            f'<meta property="og:url" content="{address}">',
            f'<meta property="og:description" content="{descriptions[locale]}">',
            f'<meta property="og:image" content="{origin}/hero.jpg">',
        ])
        metadata.extend(f'<link rel="alternate" hreflang="{code}" href="{origin}/{code}/{route}">' for code in LOCALES)
    template = re.sub(r'<meta name="description" content="[^"]+">', f'<meta name="description" content="{descriptions[locale]}">', template)
    return template.replace("</head>", "\n".join(metadata) + "\n</head>")


def board_order_line(item):
    name = html.escape(item.get("name", item["sku"]))
    variant = html.escape(str(item.get("size", item.get("variant", ""))))
    variant = f" · {variant}" if variant else ""
    quantity, unit = item["quantity"], item["unit"]
    return f"<li>{name}{variant} × {quantity} · {payment_admin.amount(unit)} × {quantity} = {payment_admin.amount(unit * quantity)}</li>"


def admin_route(path):
    return path == "/admin" or path.startswith("/admin/")


admin_allowed = admin_policy.allows

def local_admin_origin(value):
    origin = urlsplit(value)
    return (bool(origin.hostname) and not (origin.username or origin.password or origin.path or origin.query or origin.fragment)
            and (origin.scheme == "https" or origin.scheme == "http" and origin.hostname in ("127.0.0.1", "localhost", "::1")))


DATE_UNAVAILABLE = ("Այս ամսաթիվն անհասանելի է։ Խնդրում ենք ընտրել այլ ամսաթիվ։",
                    "This date is unavailable. Please select another date.",
                    "Эта дата недоступна. Пожалуйста, выберите другую дату.")


def public_storefront(db):
    today = la_today()
    data = storefront(db, today)
    timestamp = now()
    free = {}
    for item in data["campaigns"]:
        dates = []
        for day in item["fulfillment"]:
            if can_fulfill(day, today, [item], False):
                if day not in free:
                    free[day] = capacity(db, day, timestamp, services=("seasonal",)) > 0
                if free[day]:
                    dates.append(day)
        item["available_fulfillment"] = dates
    data["homepage_campaigns"] = homepage_campaigns(data["campaigns"])
    return data


def embed_promotions(template, data, homepage=False):
    preload = ""
    if homepage:
        hero_campaign = data["homepage_campaigns"]["hero"]
        item = next((item for item in data["campaigns"] if item["id"] == hero_campaign), None)
        if item:
            image, mobile = item["hero"]["image"] or item["image"], item["hero"]["mobile"]
        else:
            hero = data["hero"]
            first = hero["default"]
            image, mobile = first["image"], first["mobile"]
        if mobile and image:
            preload = (f'<link rel="preload" as="image" href="/{html.escape(mobile)}" media="(max-width: 620px)">'
                       f'<link rel="preload" as="image" href="/{html.escape(image)}" media="(min-width: 621px)">')
        elif image:
            preload = f'<link rel="preload" as="image" href="/{html.escape(image)}">'
    payload = json.dumps(data, ensure_ascii=False).replace("<", r"\u003c")
    return template.replace("</head>", f'{preload}<script type="application/json" id="promotion-data">{payload}</script></head>')


class LocalServer(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        observability.event("web", "error", "worker_failure", error="unexpected")


class Handler(BaseHTTPRequestHandler):
    timeout = 15

    def version_string(self):
        return "Musical Tables"

    def handle_one_request(self):
        monitor = observability.ACTIVE
        if not monitor:
            return super().handle_one_request()
        self.path, self._http_status = "", None
        self._correlation = secrets.token_hex(16)
        started, error = perf_counter(), None
        try:
            super().handle_one_request()
        except Exception as exception:
            error = observability.error_category(exception)
            self.close_connection = True
            if self._http_status is None:
                try:
                    self.send_error(500)
                except OSError:
                    pass
        finally:
            if self._http_status is not None:
                monitor.request(self.path, self._http_status, (perf_counter()-started)*1000,
                                self._correlation, error)

    def send_response(self, code, message=None):
        super().send_response(code, message)
        self._http_status = code
        correlation = getattr(self, "_correlation", None)
        if correlation:
            self.send_header("X-Request-ID", correlation)

    def log_message(self, format, *args):
        # Built-in parsing and timeout errors can include request input in their arguments.
        pass

    def log_request(self, code="-", size="-"):
        pass

    def respond(self, status, content="", kind="text/html; charset=utf-8", headers=(), cache="no-store", csp=None,
                referrer_policy=None):
        if isinstance(content, str):
            content = content.encode()
        path = self.path_only
        private_order = bool(re.match(r"/(?:hy|en|ru)/(?:order|pay)/|/api/boards/orders/", path))
        private_page = (private_order or path in admin_policy.SYSTEM or path == admin_policy.BACKUPS or path.startswith(admin_policy.SECURITY)
                        or path == "/api/checkout" or path == "/admin/reset-password" or bool(ADMIN_PORTAL.fullmatch(path))
                        or path in BUSINESS_PAGES or bool(ADMIN_CUSTOMER.fullmatch(path)) or bool(ADMIN_EXPORT.fullmatch(path)))
        self.send_response(status)
        for key, value in (
            ("Content-Type", kind), ("Content-Length", str(len(content))), ("Cache-Control", cache),
            ("Referrer-Policy", referrer_policy or ("no-referrer" if private_page else "same-origin")),
            ("X-Content-Type-Options", "nosniff"),
            *((("X-Robots-Tag", "noindex, nofollow"),) if private_page else ()),
            ("Content-Security-Policy", csp or (
                "default-src 'self'; style-src 'self'; font-src 'self'; form-action 'self' https://checkout.stripe.com; frame-ancestors 'none'; base-uri 'none'"
                if private_page else "default-src 'self'; img-src 'self'; style-src 'self' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; script-src 'self'; form-action 'self' https://checkout.stripe.com; frame-ancestors 'none'; base-uri 'none'")),
            *headers,
        ):
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(content)

    def redirect(self, target):
        self.respond(303, headers=(("Location", target),))

    def json(self, status, data):
        self.respond(status, json.dumps(data), "application/json")

    def error_page(self, locale="en", status=404):
        self.respond(status, document(locale, COPY[locale][-1], ""))

    @property
    def path_only(self):
        return urlsplit(self.path).path

    def admin_context(self):
        try:
            cookies = SimpleCookie(self.headers.get("Cookie", ""))
        except CookieError:
            cookies = SimpleCookie()
        query = parse_qs(urlsplit(self.path).query)
        saved = cookies.get("mt_admin_locale") or cookies.get("mt_locale")
        requested = query.get("lang", [""])[0]
        self.admin_locale = requested if requested in LOCALES else (
            saved.value if saved and saved.value in LOCALES else DEFAULT_LOCALE)
        token = cookies.get(admin_auth.COOKIE)
        self.admin_token = token.value if token else ""
        self.admin_user = admin_auth.account_for(self.admin_token)
        return query

    def admin_cookie(self, name, value, max_age=None):
        attributes = "; Path=/admin; HttpOnly; SameSite=Strict"
        if stripe_test.BASE_URL.startswith("https://"):
            attributes += "; Secure"
        if max_age is not None:
            attributes += f"; Max-Age={max_age}"
        return "Set-Cookie", name + "=" + value + attributes

    def admin_html(self, status, body, headers=(), referrer_policy=None):
        language = self.admin_cookie("mt_admin_locale", self.admin_locale, 31536000)
        return self.respond(status, body, headers=(language, *headers), referrer_policy=referrer_policy)

    def admin_page(self, heading, content, status=200, params=None):
        return self.admin_html(status, admin_portal.dashboard(self.admin_locale, self.path_only, self.admin_user, heading, content, params))

    def admin_text(self, key):
        return admin_portal.tr(self.admin_locale, key)

    def auth_page(self, kind, status_code=200, **values):
        # Native form POSTs need a same-origin Origin header. The recovery URL stays out of Referer.
        return self.admin_html(status_code, admin_portal.auth_page(self.admin_locale, kind, **values),
                               referrer_policy="strict-origin" if kind == "reset" else None)

    def guard_admin(self, db, method, path, operation=""):
        return admin_auth.require_session(db, self.admin_token, method=method, path=path,
                                          recent=admin_policy.recent(method, path, operation))

    def security_error(self, error):
        code = str(error)
        if code == "reauth_required":
            link = f'<a class="button primary" href="{admin_policy.SECURITY}">{security_admin.label(self.admin_locale, "reauth")}</a>'
            content = f'<p role="alert">{security_admin.label(self.admin_locale, code)}</p>{link}'
        else:
            content = f'<p role="alert">{security_admin.label(self.admin_locale, code)}</p>'
        return self.admin_page(security_admin.label(self.admin_locale, "security"), content,
                               429 if code == "rate_limit" else 403)

    def security_page(self, error=None, codes=(), headers=()):
        with transaction() as db:
            content = security_admin.page(self.admin_locale, admin_security.overview(db, self.admin_token), error, codes)
        title = security_admin.label(self.admin_locale, "security")
        body = admin_portal.dashboard(self.admin_locale, self.path_only, self.admin_user, title, content)
        return self.respond(400 if error else 200, body, headers=(self.admin_cookie("mt_admin_locale", self.admin_locale, 31536000), *headers),
                            referrer_policy="strict-origin")

    def security_post(self, data):
        action = data.get("action", "")
        ip = self.client_address[0]
        try:
            if action == "reauth":
                token, expires = admin_security.reauthenticate(self.admin_token, data.get("password", ""), data.get("factor", ""), ip)
                codes = ()
            else:
                token, expires, codes = admin_security.change(self.admin_token, action, data, ip)
        except admin_auth.AuthError as error:
            if str(error) in ("reauth_required", "forbidden", "rate_limit"):
                return self.security_error(error)
            return self.security_page(error=str(error))
        headers = ()
        if token:
            lifetime = max(0, expires - admin_auth.clock()) if expires else None
            headers = (self.admin_cookie(admin_auth.COOKIE, token, lifetime),)
            self.admin_token = token
            self.admin_user = admin_auth.account_for(token)
        if codes:
            return self.security_page(codes=codes, headers=headers)
        return self.respond(303, headers=(("Location", admin_policy.SECURITY), *headers))

    def admin_get(self, path):
        query = self.admin_context()
        if path == "/admin/login":
            if self.admin_user:
                return self.redirect("/admin")
            return self.auth_page("login", status="reset_done" if query.get("reset") == ["done"] else None)
        if path == "/admin/forgot-password":
            return self.auth_page("forgot")
        if path == "/admin/reset-password":
            token = query.get("token", [""])[0]
            valid = admin_auth.can_reset(token)
            return self.auth_page("reset", 200 if valid else 400, token=token, can_reset=valid,
                                  error=None if valid else "invalid_reset")
        if not self.admin_user:
            return self.redirect("/admin/login")
        if not admin_allowed(self.admin_user["role"], "GET", path):
            return self.admin_page(self.admin_text("panel"), admin_portal.feedback(self.admin_locale, "forbidden"), 403)
        if path in admin_policy.SYSTEM:
            with transaction() as db:
                self.guard_admin(db, "GET", path)
            return self.system_page(path, query)
        if path == admin_policy.BACKUPS:
            with transaction() as db:
                self.guard_admin(db, "GET", path)
            return self.backup_page()
        if path == admin_policy.SECURITY:
            return self.security_page()
        if path == admin_policy.SECURITY + "/qr":
            try:
                return self.respond(200, admin_security.qr(self.admin_token), "image/png")
            except (admin_auth.AuthError, admin_mfa.FactorError):
                return self.error_page(self.admin_locale)
        if path in BUSINESS_PAGES or ADMIN_CUSTOMER.fullmatch(path) or ADMIN_EXPORT.fullmatch(path):
            return self.business_get(path, query)
        if path == restricted_smtp.SETTINGS:
            with transaction() as db:
                self.guard_admin(db, "GET", path)
                content = email_settings_admin.page(db, self.admin_locale)
            return self.admin_page(email_settings_admin.text(self.admin_locale, "title"), content)
        if path == restricted_smtp.CHECKOUT:
            return self.admin_page(email_settings_admin.text(self.admin_locale, "checkout"),
                                   email_settings_admin.confirmation(self.admin_locale, "checkout"))
        if path in ("/admin/notifications", "/admin/notifications/mailbox"):
            mailbox = path.endswith("/mailbox")
            if mailbox and not DEVELOPMENT:
                return self.error_page(self.admin_locale)
            with transaction() as db:
                self.guard_admin(db, "GET", path)
                content = notification_admin.listing(db, self.admin_locale, query, mailbox)
            if not mailbox and self.admin_user["role"] == "super_admin":
                label = email_settings_admin.text(self.admin_locale, "title")
                content = f'<p><a class="button outline" href="{restricted_smtp.SETTINGS}">{label}</a></p>' + content
            return self.admin_page(notification_admin.label(self.admin_locale, "mailbox" if mailbox else "notifications"), content)
        notification = ADMIN_NOTIFICATION.fullmatch(path)
        if notification:
            return self.admin_notification(notification[1], notification[2])
        if path == "/admin/invoices":
            with transaction() as db:
                self.guard_admin(db, "GET", path)
                content = invoice_admin.listing(db, self.admin_locale, query)
            params = {key: query[key][0] for key in ("q", "kind", "status", "payment_status", "from", "to", "page") if key in query}
            return self.admin_page(invoice_admin.label(self.admin_locale, "invoices"), content, params=params)
        invoice = ADMIN_INVOICE.fullmatch(path)
        if invoice:
            if invoice[2] == ".pdf":
                return self.invoice_download(self.admin_locale, invoice[1])
            if invoice[2] is None:
                with transaction() as db:
                    self.guard_admin(db, "GET", path)
                    row = db.execute("SELECT * FROM invoices WHERE id=?", (invoice[1],)).fetchone()
                    if row:
                        content = invoice_admin.details(db, self.admin_locale, row)
                if row:
                    return self.admin_page(row["number"], content)
            return self.error_page(self.admin_locale)
        detail = ADMIN_ORDER.fullmatch(path)
        if detail:
            return self.admin_order(detail[1])
        if path in ("/admin/seasonal", "/admin/homepage", "/admin/homepage/preview") or SEASONAL_ADMIN.fullmatch(path):
            return self.promotions_admin()
        if path == "/admin/boards":
            return self.admin_boards()
        if path == "/admin/media":
            return self.admin_media()
        if path in ("/admin/payments", "/admin/payments/reconciliation"):
            with transaction() as db:
                self.guard_admin(db, "GET", path)
                details = business_admin.tab("/admin/payments/overview", business_admin.label(self.admin_locale, "finance"))
                details += payment_admin.render(db, self.admin_locale, now())
                details += "".join(payment_admin.settings_row(self.admin_locale, row["method"], row["basis_points"])
                                   for row in db.execute("SELECT * FROM deposit_settings ORDER BY method"))
            return self.admin_page(payment_admin.tr(self.admin_locale, "payments"), details)
        if path == "/admin/calendar":
            with transaction() as db:
                content = calendar_admin.render(db, query, self.admin_locale, self.admin_user["role"] != "staff", now())
            params = {key: query[key][0] for key in ("year", "month", "date", "service") if key in query}
            return self.admin_page(self.admin_text("calendar"), content, params=params)
        if path in ("/admin", "/admin/orders", "/admin/classes"):
            return self.admin()
        if path == "/admin/accounts" or ADMIN_ACCOUNT.fullmatch(path):
            return self.admin_accounts(path)
        return self.error_page(self.admin_locale)

    def system_page(self, path, query):
        locale = self.admin_locale
        monitor = observability.ACTIVE
        if path == admin_policy.SYSTEM[0]:
            snapshot = monitor.snapshot() if monitor else None
            content = system_admin.health(locale, snapshot)
            if query.get("view") == ["partial"]:
                return self.respond(200, content)
            return self.admin_page(system_admin.title(locale, "health"), system_admin.dashboard(content))
        content, params = system_admin.logs(locale, monitor, query)
        return self.admin_page(system_admin.title(locale, "logs"), content, params=params)

    def backup_page(self, error=False):
        locale = self.admin_locale
        try:
            content = backup_admin.page(locale, recovery.service(), error)
        except (ValueError, OSError, recovery.archive.RecoveryError):
            content = backup_admin.page(locale, None)
        # Native POST forms need an exact same-origin header. This page has no private URL tokens.
        return self.admin_html(422 if error else 200,
                               admin_portal.dashboard(locale, admin_policy.BACKUPS, self.admin_user,
                                                      backup_admin.label(locale, "title"), content),
                               referrer_policy="strict-origin")

    def backup_post(self, data):
        with transaction() as db:
            self.guard_admin(db, "POST", admin_policy.BACKUPS)
        if data.get("confirmed") != "1":
            return self.backup_page(error=True)
        try:
            instance = recovery.service()
            action = data.get("action")
            if action == "settings":
                instance.settings(data)
            else:
                instance.queue(action, data.get("archive"))
        except (OSError, KeyError, ValueError, recovery.archive.RecoveryError):
            return self.backup_page(error=True)
        return self.redirect(admin_policy.BACKUPS)

    def business_get(self, path, query):
        locale = self.admin_locale
        params = {key: query[key][0] for key in ("period", "on", "start", "end", "q", "repeat", "page", "scope") if key in query}
        page = BUSINESS_PAGES.get(path, "profile")
        customer = ADMIN_CUSTOMER.fullmatch(path)
        requested_export = ADMIN_EXPORT.fullmatch(path)
        timestamp = now()
        if page not in ("customers", "profile") or requested_export:
            try:
                period = business_reports.window(params, business_reports.local_day(timestamp))
            except ValueError:
                return self.admin_page(business_admin.label(locale, page),
                    business_admin.date_error(locale, path if not requested_export else "/admin/business"), 400)
        with transaction() as db:
            self.guard_admin(db, "GET", path)
            order_data = business_reports.orders(db)
            if page == "customers":
                content = business_admin.directory(locale, order_data, params)
            elif customer:
                ref = customer[1]
                group = business_reports.profiles(order_data).get(ref)
                if not group:
                    owner = next((row["profile_id"] for row in order_data if row["id"] == ref), None)
                    return self.redirect("/admin/customers/" + owner) if owner else self.error_page(locale)
                content = business_admin.profile(db, locale, ref, group, business_reports.ledger(db), timestamp)
            else:
                data = business_reports.report(order_data, business_reports.ledger(db), period, timestamp)
                if requested_export:
                    kind = requested_export[1]
                    content = business_admin.export(kind, locale, data, order_data, params)
                elif page == "business":
                    content = business_admin.dashboard(locale, period, data)
                elif page == "analytics":
                    content = business_admin.analytics(locale, period, data)
                else:
                    content = business_admin.financial(db, locale, period, data, params)
        if requested_export:
            return self.respond(200, content, "text/csv; charset=utf-8",
                headers=(("Content-Disposition", f'attachment; filename="musical-tables-{kind}.csv"'),))
        return self.admin_page(business_admin.label(locale, page), content, params=params)

    def auth_post(self, path, data):
        email = data.get("email", "")[:254]
        ip = self.client_address[0]
        kind = {"/admin/login": "login", "/admin/forgot-password": "forgot", "/admin/reset-password": "reset"}[path]
        token = data.get("token", "")
        remember = data.get("remember") == "1"
        try:
            if kind == "login":
                session = admin_auth.login(data.get("email", ""), data.get("password", ""), ip, remember, self.admin_token, data.get("factor", ""))
                cookie = self.admin_cookie(admin_auth.COOKIE, session, admin_auth.REMEMBER_SECONDS if remember else None)
                return self.respond(303, headers=(("Location", "/admin"), cookie))
            if kind == "forgot":
                url = stripe_test.BASE_URL + "/admin/reset-password?" + urlencode({"lang": self.admin_locale}) + "&token="
                admin_auth.request_reset(data.get("email", ""), ip, url, "Musical Tables · " + self.admin_text("reset"),
                                         self.admin_text("reset_email_body"))
                return self.auth_page(kind, status="reset_sent")
            if data.get("password") != data.get("confirm"):
                raise admin_auth.AuthError("password_mismatch")
            admin_auth.reset_password(token, data.get("password", ""), ip)
            return self.respond(303, headers=(("Location", "/admin/login?reset=done"),
                                             self.admin_cookie(admin_auth.COOKIE, "", 0)))
        except admin_auth.AuthError as error:
            code = str(error)
            status = {"rate_limit": 429, "mail_unavailable": 503, "invalid_login": 401, "mfa_invalid": 401, "mfa_unavailable": 503}.get(code, 400)
            if kind == "reset":
                valid = admin_auth.can_reset(token)
                return self.auth_page(kind, status, token=token, can_reset=valid, error=code if valid else "invalid_reset")
            return self.auth_page(kind, status, email=email, error=code, remembered=remember)

    def admin_accounts(self, path):
        with transaction() as db:
            self.guard_admin(db, "GET", path)
            if path == "/admin/accounts":
                accounts = db.execute("SELECT id,email,role,enabled FROM administrator_accounts ORDER BY email").fetchall()
                return self.admin_page(self.admin_text("accounts"), admin_portal.account_list(self.admin_locale, accounts))
            key = ADMIN_ACCOUNT.fullmatch(path)[1]
            row = db.execute("SELECT id,email,role,enabled FROM administrator_accounts WHERE id=?", (key,)).fetchone()
        if key != "new" and not row:
            return self.error_page(self.admin_locale)
        return self.admin_page(self.admin_text("create" if key == "new" else "edit"),
                               admin_portal.account_form(self.admin_locale, dict(row) if row else {"role": "staff", "enabled": True}, key))

    def do_GET(self):
        path = self.path_only
        if path == "/healthz":
            return self.json(200, {"status": "ok"})
        if path == "/readyz":
            code, state = observability.readiness()
            return self.json(code, {"status": state})
        if path == "/robots.txt":
            return self.respond(200, "User-agent: *\nDisallow: /\n", "text/plain; charset=utf-8")
        if path == "/api/seasonal":
            with transaction() as db:
                return self.json(200, public_storefront(db))
        if MEDIA.fullmatch(path[1:]):
            with transaction() as db:
                media = db.execute("SELECT media_type, image_data FROM seasonal_media WHERE id = ?", (path[1:],)).fetchone()
            if media:
                return self.respond(200, base64.b64decode(media["image_data"]), media["media_type"],
                                    cache="public, max-age=31536000, immutable")
            return self.error_page()
        if path == "/api/payment-settings":
            with transaction() as db:
                settings = {row["method"]: row["basis_points"] for row in db.execute("SELECT * FROM deposit_settings")}
            return self.json(200, settings)
        if path == "/api/boards":
            with transaction() as db:
                return self.json(200, public_catalog(db))
        if re.match(r"/(?:hy|en|ru)/(?:order|pay)/|/api/boards/orders/", path) and not portal_access.allowed(self.client_address[0]):
            return self.respond(429, headers=(("Retry-After", "15"),))
        board_status = re.fullmatch(r"/api/boards/orders/([A-Za-z0-9_-]{43})", path)
        if board_status:
            order = lookup(board_status[1])
            if not order or order["flow"] != "boards":
                return self.json(404, {"error": "invalid"})
            status = self.order_status(order)
            if status == "held":
                with transaction() as db:
                    try:
                        verify_payment_date(db, order)
                    except Rejected:
                        status = "unavailable"
            return self.json(200, {"status": status})
        if path == "/api/availability":
            return self.availability()
        if path == "/":
            cookie = SimpleCookie(self.headers.get("Cookie", ""))
            saved = cookie.get("mt_locale")
            locale = saved.value if saved and saved.value in LOCALES else DEFAULT_LOCALE
            return self.redirect(f"/{locale}/")
        if admin_route(path):
            try:
                return self.admin_get(path)
            except admin_auth.AuthError as error:
                return self.security_error(error)
        if re.fullmatch(r"/[a-z0-9_-]+\.(css|js|jpg|png)", path):
            file = PUBLIC / path[1:]
            if file.is_file():
                return self.respond(200, file.read_bytes(), mimetypes.guess_type(file)[0])
        pieces = path.strip("/").split("/", 1)
        locale = pieces[0]
        if locale not in LOCALES:
            return self.error_page()
        route = pieces[1] if len(pieces) > 1 else ""
        sync = CUSTOMER_SYNC.fullmatch(route)
        if sync:
            return self.portal_sync(locale, sync[1])
        invoice = CUSTOMER_INVOICE.fullmatch(route)
        if invoice:
            return self.invoice_download(locale, invoice[2], invoice[1])
        token = TOKEN.fullmatch(route)
        if token:
            return self.receipt(locale, token[1])
        board_detail = BOARD_DETAIL.fullmatch(route)
        if board_detail:
            with transaction() as db:
                visible = any(item["id"] == board_detail[1] for item in public_catalog(db)["products"])
            if not visible:
                return self.error_page(locale)
        elif (seasonal := SEASONAL_DETAIL.fullmatch(route)):
            with transaction() as db:
                item = campaign(db, seasonal[1])
            if not item and seasonal[1] == "thanksgiving":
                return self.redirect(f"/{locale}/seasonal")
        elif route not in ROUTES and not DETAIL.fullmatch(route):
            return self.error_page(locale)
        with transaction() as db:
            if route == "shop":
                promotional = {"hero": {"divisions": hero_config(db)["divisions"]}}
            else:
                promotional = public_storefront(db) if not route or route == "seasonal" or SEASONAL_DETAIL.fullmatch(route) else None
        template = public_document(locale, route)
        if promotional is not None:
            if (seasonal := SEASONAL_DETAIL.fullmatch(route)) and not any(
                    item["id"] == seasonal[1] for item in promotional["campaigns"]):
                return self.error_page(locale)
            template = embed_promotions(template, promotional, homepage=not route)
        return self.respond(200, template, headers=(("Set-Cookie", f"mt_locale={locale}; Path=/; SameSite=Lax; Max-Age=31536000"),))

    def availability(self):
        query = parse_qs(urlsplit(self.path).query)
        flow = query.get("flow", [""])[0]
        month = query.get("month", [""])[0]
        if flow not in CATALOG or not re.fullmatch(r"[0-9]{4}-[0-9]{2}", month):
            return self.json(400, {"error": "invalid"})
        year, index = map(int, month.split("-"))
        if not 1 <= index <= 12 or not 1 <= year <= 9999:
            return self.json(400, {"error": "invalid"})
        today, timestamp = la_today(), now()
        requested = query.get("campaign", [])
        if len(requested) > 100 or any(not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,47}", key) for key in requested):
            return self.json(400, {"error": "invalid"})
        days, messages, statuses = {}, {}, {}
        with_boards = query.get("with_boards") != ["0"]
        services = (("boards", "seasonal") if with_boards else ("seasonal",)) if requested and flow == "boards" else (flow,)
        locale = query.get("locale", ["en"])[0]
        locale = locale if locale in LOCALES else "en"
        last = calendar.monthrange(year, index)[1]
        with transaction() as db:
            campaigns = [campaign(db, key) for key in requested]
            availability = Availability(db, f"{month}-01", f"{month}-{last:02}", timestamp)
            for day in range(1, last + 1):
                value = date(year, index, day).isoformat()
                allowed = (can_fulfill(value, today, campaigns, with_boards)
                           if requested and flow == "boards" else eligible_date(flow, value, today))
                days[value] = allowed and availability.remaining(value, services) > 0
                statuses[value] = ("available" if days[value] else "full"
                                   if allowed and not availability.closed(value, services) else "unavailable")
                message = availability.message(value, services, locale)
                if message:
                    messages[value] = message
        return self.json(200, {"days": days, "messages": messages, "statuses": statuses} if query.get("details") == ["1"] else days)

    @staticmethod
    def order_status(order):
        if order["status"] == "held" and now() >= order["expires"]:
            return "expired"
        return order["status"]

    def admin_notification(self, identifier, view):
        with transaction() as db:
            self.guard_admin(db, "GET", self.path_only)
            row = db.execute("SELECT * FROM notification_jobs WHERE id=?", (identifier,)).fetchone()
            if not row:
                return self.error_page(self.admin_locale)
            if view == "message.eml":
                capture = db.execute("SELECT mime FROM notification_messages WHERE job_id=?", (identifier,)).fetchone() if DEVELOPMENT else None
                if not capture:
                    return self.error_page(self.admin_locale)
                return self.respond(200, bytes(capture["mime"]), "message/rfc822",
                                    headers=(("Content-Disposition", 'attachment; filename="musical-tables-test.eml"'),))
            if view in ("html", "plain"):
                content = notification_admin.preview(db, row, view)
                return self.respond(200, content, "text/html; charset=utf-8" if view == "html" else "text/plain; charset=utf-8",
                                    csp="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; sandbox allow-top-navigation-by-user-activation")
            content = notification_admin.details(db, self.admin_locale, row)
        return self.admin_page(row["subject"], content)

    def invoice_download(self, locale, invoice_id, token=None):
        with transaction() as db:
            if token is not None:
                order = lookup(token, db)
                if not order:
                    return self.error_page(locale)
                order_filter, args = " AND invoices.order_id=?", (invoice_id, order["id"])
            else:
                self.guard_admin(db, "GET", f"/admin/invoices/{invoice_id}.pdf")
                order_filter, args = "", (invoice_id,)
            row = db.execute("SELECT number,pdf FROM invoices JOIN invoice_documents ON invoices.id=invoice_id "
                             "WHERE invoices.id=? AND status='ready'" + order_filter, args).fetchone()
        if not row:
            return self.error_page(locale)
        return self.respond(200, bytes(row["pdf"]), "application/pdf",
                            headers=(("Content-Disposition", f'attachment; filename="{row["number"]}.pdf"'),))

    def portal_sync(self, locale, token):
        timestamp = now()
        with transaction() as db:
            order = lookup(token, db)
            if not order:
                return self.json(404, {"error": "unavailable"})
            content, status = customer_portal.render(db, order, locale, token, timestamp)
        revision = customer_portal.revision(content)
        previous = parse_qs(urlsplit(self.path).query).get("revision", [""])[0]
        response = {"revision": revision, "timestamp": timestamp, "status": status}
        if previous != revision:
            response["html"] = content
        return self.json(200, response)

    def receipt(self, locale, token):
        timestamp = now()
        with transaction() as db:
            order = lookup(token, db)
            if not order:
                return self.error_page(locale)
            content, status = customer_portal.render(db, order, locale, token, timestamp)
        t = lambda key: html.escape(customer_portal.label(locale, key))
        choices = (("hy", "Հայերեն"), ("en", "English"), ("ru", "Русский"))
        languages = '<nav class="actions">' + "".join(
            f'<a lang="{code}" href="/{code}/order/{token}"' + (' aria-current="page"' if code == locale else "") + f'>{name}</a>'
            for code, name in choices
        ) + "</nav>"
        messages = " ".join(f'data-{key}="{t(key)}"' for key in ("live", "reconnect", "paused", "unavailable"))
        cart = f' data-cart-reference="{order["id"]}" data-cart-status="{status}"' if order["flow"] == "boards" else ""
        body = ('<link rel="stylesheet" href="/order-portal.css">' + languages +
                f'<section data-portal data-sync="/{locale}/order/{token}/sync" data-timestamp="{timestamp}" '
                f'data-revision="{customer_portal.revision(content)}" {messages}{cart}>'
                f'<div class="portal-sync"><span data-portal-signal data-connection="connecting" role="status">{t("connecting")}</span>'
                f'<span data-portal-time>{t("synced")} · <time data-portal-clock></time></span></div>'
                f'<div data-portal-content>{content}</div></section>')
        if cart:
            body += '<script src="/boards-cart.js" defer></script>'
        body += '<script src="/order-portal.js" defer></script>'
        headers = (("Set-Cookie", f"mt_locale={locale}; Path=/; SameSite=Lax; Max-Age=31536000"),)
        # Native payment forms need the browser's Origin header. Keep the receipt path out of Referer.
        return self.respond(200, document(locale, t("portal"), body), headers=headers,
                            referrer_policy="strict-origin" if DEVELOPMENT else None)

    def admin_order(self, identifier):
        with transaction() as db:
            self.guard_admin(db, "GET", self.path_only)
            row = db.execute("SELECT * FROM orders WHERE id = ?", (identifier,)).fetchone()
            if not row:
                return self.error_page()
            state = finance.finances(db, row, now())
            editable = self.admin_user["role"] != "staff"
            notes = customer_portal.updates(db, identifier, internal=True) if editable else []
            access_enabled = portal_access.access(db, identifier)[1]
            profile = db.execute("SELECT profile_id FROM customer_order_links WHERE order_id=?", (identifier,)).fetchone() if editable else None
            audits = db.execute("SELECT * FROM financial_audit WHERE order_id=? AND action='transition' ORDER BY created DESC,id",
                                (identifier,)).fetchall() if editable else []
            ledger = payment_admin.render(db, self.admin_locale, now(), identifier) if editable else ""
            billing = invoice_admin.order_section(self.admin_locale, invoice_admin.history(db, identifier)) if editable else ""
            messages = notification_admin.records(self.admin_locale, notification_admin.rows_for_order(db, identifier)) if editable else ""
            history = db.execute("SELECT kind,data,created FROM business_events WHERE order_id=? AND kind='order_status_changed' "
                                 "ORDER BY created DESC", (identifier,)).fetchall()
        snapshot = json.loads(row["snapshot"])
        t = lambda key: payment_admin.tr(self.admin_locale, key)
        money = lambda value: payment_admin.amount(value, row["currency"])
        fields = {
            "Reference": identifier,
            "Date": row["event_date"],
            t("order_status"): t(self.order_status(row)),
            t("payment_status"): t(state["payment"]),
            t("booking_status"): t(state["booking"]),
            "Method": row["method"],
            "Language": row["locale"],
            "Guest count": snapshot["guests"],
            t("estimate"): money(row["total"]),
            t("final"): money(state["total"]),
            t("deposit_required"): money(state["deposit"]),
            t("deposit_actual"): money(state["deposits"]),
            t("additional_paid"): money(state["additional"]),
            t("balance_paid"): money(state["balance_paid"]),
            t("received"): money(state["received"]),
            t("refunds"): money(state["refunds"]),
            t("outstanding"): money(state["outstanding"]),
            **{key.capitalize(): value for key, value in snapshot["contacts"].items()},
        }
        details = '<dl class="amounts">' + "".join(
            f"<dt>{label}</dt><dd>{html.escape(str(value or ''))}</dd>" for label, value in fields.items()
        ) + "</dl>"
        details += "<ul>" + "".join(
            board_order_line(item)
            for item in snapshot["items"]
        ) + "</ul>"
        if row["status"] == "awaiting_confirmation" and self.admin_user["role"] != "staff":
            details += (f'<form method="post" action="/admin/confirm"><input type="hidden" name="id" value="{identifier}">'
                        f'<button class="button primary">{t("confirm")}</button></form>')
        if "cancelled" in finance.next_states(row) and editable:
            label = calendar_admin.label(self.admin_locale, "cancel")
            notice = calendar_admin.label(self.admin_locale, "cancel_notice")
            details += (f'<form method="post" action="/admin/cancel"><input type="hidden" name="id" value="{identifier}">'
                        f'<label><input type="checkbox" required name="acknowledged" value="1"> {notice}</label>'
                        + payment_admin.field(self.admin_locale, "reason", "reason")
                        + f'<button>{label}</button></form>')
        history_rows = []
        for event in history:
            data = json.loads(event["data"])
            history_rows.append((html.escape(t(data["previous"])), html.escape(t(data["status"])),
                                 payment_admin.date(event["created"])))
        if history_rows:
            details += f'<h2>{t("history")}</h2>' + payment_admin.table(self.admin_locale, ("previous", "status", "time"), history_rows)
        if editable:
            details += '<p>' + business_admin.tab("/admin/customers/" + (profile["profile_id"] if profile else identifier),
                                                 business_admin.label(self.admin_locale, "profile")) + "</p>"
            form = lambda action, fields: payment_admin.form(self.admin_locale, "/admin/payments",
                {"operation": action, "order": identifier}, fields + payment_admin.field(self.admin_locale, "reason", "reason"))
            number = 'type="number" min="1" max="100000000" required'
            for target in finance.next_states(row):
                if target in finance.FULFILLMENT:
                    details += payment_admin.form(self.admin_locale, "/admin/payments",
                        {"operation": "transition", "target": target, "order": identifier},
                        payment_admin.field(self.admin_locale, "reason", "reason"), target)
            if row["status"] not in ("cancelled", "completed", "delivered"):
                details += form("revise", payment_admin.field(self.admin_locale, "amount", "final", number + f' value="{state["total"]}"') +
                                payment_admin.field(self.admin_locale, "deposit", "deposit_required", number + f' value="{state["deposit"]}"') +
                                f'<p>{t("minor")}</p>')
            evidence = f'<label><input type="checkbox" name="verified" value="1" required> {t("evidence")}</label>'
            if row["method"] == "cash" and row["status"] in ("ready", "delivered", "completed") and state["outstanding"] > 0:
                details += form("cash", payment_admin.field(self.admin_locale, "amount", "minor", number) +
                                payment_admin.field(self.admin_locale, "reference", "reference") + evidence)
            if state["entries"] or state["legacy"]:
                details += form("refund", payment_admin.field(self.admin_locale, "original", "original") +
                                payment_admin.field(self.admin_locale, "amount", "minor", number) +
                                payment_admin.field(self.admin_locale, "reference", "reference") + evidence)
            if audits:
                details += payment_admin.table(self.admin_locale, ("actor", "previous", "status", "reason", "time"),
                    ((html.escape(audit["actor"]), html.escape(t(audit["previous"])), html.escape(t(audit["current"])),
                      html.escape(audit["reason"]), payment_admin.date(audit["created"])) for audit in audits))
            details += customer_portal.admin_controls(self.admin_locale, row, notes, access_enabled)
            details += billing + f'<h2>{notification_admin.label(self.admin_locale, "notifications")}</h2>' + messages + ledger
        return self.admin_page(self.admin_text("orders"), '<a href="/admin/orders">' + self.admin_text("orders") + "</a>" + details)

    def promotions_admin(self):
        path = self.path_only
        if path == "/admin/homepage/preview":
            with transaction() as db:
                data = public_storefront(db)
            return self.admin_html(200, embed_promotions(public_document(self.admin_locale, ""), data, homepage=True))
        with transaction() as db:
            if path == "/admin/seasonal":
                records = db.execute("SELECT configuration FROM seasonal_campaigns ORDER BY id").fetchall()
                query = parse_qs(urlsplit(self.path).query)
                filters = {key: query.get(key, [""])[0] for key in ("q", "status")}
                content = seasonal_admin.campaign_list([json.loads(row["configuration"]) for row in records], la_today(),
                                                       self.admin_locale, filters, public_storefront(db)["homepage_campaigns"]["hero"])
                return self.admin_page(self.admin_text("seasonal"), content, params=filters)
            files = seasonal_admin.files_for(db)
            if path == "/admin/homepage":
                content = '<p><a href="/admin/homepage/preview">Preview homepage</a></p>' + seasonal_admin.editor(
                    hero_config(db), path, "Edit the announcement, three division cards and hero. Choose a listed photograph or upload one. Use [x, y] percentages for hero focal points.", files)
                return self.admin_page(self.admin_text("homepage"), content)
            key, action = SEASONAL_ADMIN.fullmatch(path).groups()
            if key in ("new", "thanksgiving-template", "new-year-template") and not action:
                item = (draft_campaign() if key == "new" else
                        seasonal_admin.example_campaign(key.removesuffix("-template")))
                return self.campaign_editor_page(db, item, "new", files)
            item = campaign(db, key)
            if not item:
                return self.error_page()
            if action == "preview":
                return self.campaign_preview(db, item)
            if action:
                return self.error_page()
            return self.campaign_editor_page(db, item, key, files)

    def campaign_editor_page(self, db, item, key, files):
        query = parse_qs(urlsplit(self.path).query)
        locale = self.admin_locale
        copy = seasonal_admin.words(locale)
        result, issue = (query.get(name, [""])[0] for name in ("result", "issue"))
        if query.get("editor") != ["advanced"]:
            if key == "new" and self.path_only != "/admin/seasonal/new":
                return self.redirect(f"/admin/seasonal/new?lang={locale}")
            if key == "new" or seasonal_compact.simple_offer(item):
                return self.admin_html(200, seasonal_compact.page(locale, item, key, files, result))
            return self.redirect(f"/admin/seasonal?lang={locale}")
        catalog = read_catalog(db)["products"]
        content = seasonal_admin.campaign_editor(item, key, files, catalog, locale, result, issue)
        return self.admin_page(copy["create" if key == "new" else "edit_offer"], content, params={"editor": "advanced"})

    def campaign_preview(self, db, item):
        data = seasonal_admin.preview_data(item, hero_config(db), la_today(), self.admin_locale)
        return self.admin_html(200, embed_promotions(public_document(self.admin_locale, ""), data, homepage=True))

    def save_promotions(self, path, form):
        with transaction(write=True) as db:
            if path == "/admin/homepage":
                submitted = json.loads(form["configuration"])
                if not isinstance(submitted, dict):
                    raise Rejected("Invalid homepage configuration")
                existing = hero_config(db)
                config = {**{field: existing[field] for field in DEFAULT_HOMEPAGE}, **submitted}
                validate_hero(db, config)
                db.execute("INSERT INTO homepage_promotions VALUES (1, ?) ON CONFLICT(id) DO UPDATE "
                           "SET configuration=excluded.configuration", (json.dumps(config, ensure_ascii=False),))
                key, target = "homepage", path
            db.execute("INSERT INTO audits VALUES (?,?,?,?)", (secrets.token_hex(12), path, key, now()))
        return self.redirect(target)

    def save_campaign(self, path, form):
        key, action = SEASONAL_ADMIN.fullmatch(path).groups()
        locale = self.admin_locale
        with transaction(write=True) as db:
            existing = campaign(db, key)
            if key != "new" and not existing or key == "new" and action == "action":
                return self.error_page()
            try:
                if action == "action":
                    config = existing
                    decision = form.get("action")
                    if decision == "duplicate":
                        key = seasonal_admin.next_campaign_id(db, config["title"])
                        config.update(id=key, state="draft")
                    elif decision in ("unpublish", "restore"):
                        config["state"] = "draft"
                    elif decision == "publish":
                        config["state"] = "published"
                    elif decision == "toggle":
                        config["enabled"] = not config["enabled"]
                    elif decision == "archive":
                        config["state"] = "archived"
                    else:
                        raise CampaignValidation("advanced", "Invalid action")
                elif not action or action == "preview":
                    decision = "preview" if action == "preview" else form.get("intent", "save")
                    if "compact" in form:
                        if action or existing and not seasonal_compact.simple_offer(existing):
                            raise ValueError("Invalid compact offer")
                        config = seasonal_compact.build_offer(json.loads(form["compact"]), existing, decision == "publish")
                    else:
                        config = json.loads(form["configuration"])
                    if not isinstance(config, dict):
                        raise ValueError("Invalid offer")
                    if key == "new":
                        key = seasonal_admin.next_campaign_id(db, config.get("title"))
                    config["id"] = key
                    if decision not in ("preview", "save", "publish"):
                        raise ValueError("Invalid action")
                    config["state"] = existing["state"] if existing else "draft"
                    if decision == "publish":
                        config["state"] = "published"
                    if form.get("inherit_order_dates") == "1":
                        config["order_start"] = config["display_start"]
                        config["order_end"] = config["display_end"]
                    if decision == "preview":
                        original_state = config["state"]
                        config["state"] = "draft"
                        validate_campaign(db, config)
                        config["state"] = original_state
                        return self.campaign_preview(db, config)
                else:
                    return self.error_page()
                validate_campaign(db, config)
            except (CampaignValidation, ValueError, KeyError, TypeError, AttributeError) as error:
                field = error.field if isinstance(error, CampaignValidation) else "save"
                if action == "action":
                    return self.redirect(f"/admin/seasonal/{key}?lang={locale}&issue={field}")
                if action == "preview":
                    copy = seasonal_admin.words(locale)
                    return self.admin_page(copy["preview_title"], "<p role=alert>" + copy["error_" + field] + "</p>", 422)
                return self.json(422, {"field": field})
            db.execute("INSERT INTO seasonal_campaigns VALUES (?,?) ON CONFLICT(id) DO UPDATE "
                       "SET configuration=excluded.configuration", (key, json.dumps(config, ensure_ascii=False)))
            db.execute("INSERT INTO audits VALUES (?,?,?,?)", (secrets.token_hex(12), path, key, now()))
        result = {"publish": "published", "unpublish": "unpublished"}.get(decision, "saved")
        query = parse_qs(urlsplit(self.path).query)
        advanced = "&editor=advanced" if query.get("editor") == ["advanced"] else ""
        return self.redirect(f"/admin/seasonal/{key}?lang={locale}&result={result}{advanced}")

    def admin_media(self, status=200, message=""):
        labels = {
            "hy": ("Վերբեռնված նկարներ", "Հեռացնել", "Նախ փոխարինեք կամ հեռացրեք նկարի բոլոր հղումները։"),
            "en": ("Uploaded images", "Remove", "Replace or clear every reference to an image before removing it."),
            "ru": ("Загруженные изображения", "Удалить", "Сначала замените или уберите все ссылки на изображение."),
        }
        title, remove, help_text = labels[self.admin_locale]
        with transaction() as db:
            self.guard_admin(db, "GET", "/admin/media")
            rows = db.execute("SELECT id FROM seasonal_media ORDER BY id").fetchall()
        forms = "".join(
            f'<form action="/admin/media" method="post"><a href="/{name}">{name}</a> '
            f'<input type="hidden" name="image" value="{name}"><button>{remove}</button></form>'
            for row in rows if MEDIA.fullmatch(name := row["id"])
        )
        return self.admin_page(title, f"<p>{help_text}</p>{message}" + seasonal_admin.uploader() + forms, status)

    def remove_media(self, data):
        name = data.get("image", "")
        if not MEDIA.fullmatch(name):
            raise Rejected("invalid_image")
        with transaction(write=True) as db:
            self.guard_admin(db, "POST", "/admin/media")
            for table, column in (("homepage_promotions", "configuration"), ("seasonal_campaigns", "configuration"),
                                  ("board_catalog", "configuration"), ("orders", "snapshot")):
                # Match the exact quoted JSON value. Keep archived offers and order snapshots intact.
                if db.execute(f"SELECT 1 FROM {table} WHERE {column} LIKE ? LIMIT 1",
                              ("%"+json.dumps(name)+"%",)).fetchone():
                    raise Rejected("image_in_use")
            if not db.execute("DELETE FROM seasonal_media WHERE id=?", (name,)).rowcount:
                return self.error_page(self.admin_locale)
            db.execute("INSERT INTO audits VALUES (?,?,?,?)", (secrets.token_hex(12), "media.remove", name, now()))
        return self.redirect("/admin/media")

    def admin_boards(self):
        with transaction() as db:
            catalog = read_catalog(db)
            files = ", ".join(seasonal_admin.files_for(db))
        configuration = html.escape(json.dumps(catalog, indent=2, ensure_ascii=False))
        content = (
            "<p>Edit categories and products in display order. Keep published product and size IDs stable. "
            'Prices and fees use USD cents. Tax is configured in basis points. '
            'Use <code>null</code> when portions are unknown. Set availability and visibility per product, '
            'and availability per size. Localized text requires hy, en and ru.</p>'
            f"<p>Available photo files: {html.escape(files)}</p>"
            '<form method="post" action="/admin/boards"><label>Catalog configuration'
            f'<textarea name="configuration" rows="30" spellcheck="false" required>{configuration}</textarea></label>'
            '<button class="button primary">Save catalog</button></form>'
        )
        return self.admin_page(self.admin_text("boards"), seasonal_admin.uploader() + content)

    def admin(self):
        heading = {"classes": "Class registrations"}.get(self.path_only.rsplit("/", 1)[-1], "Orders")
        state_filter = parse_qs(urlsplit(self.path).query).get("status", [""])[0]
        filters = ("new", "held", "awaiting_confirmation", "confirmed", *finance.FULFILLMENT, "cancelled", "payment_review", "expired")
        if state_filter not in filters:
            state_filter = ""
        with transaction() as db:
            if heading == "Class registrations":
                columns = ("id", "city", "locale", "status")
                records = db.execute("SELECT id,city,locale,status FROM class_registrations ORDER BY created DESC LIMIT 100").fetchall()
            else:
                columns = ("id", "event_date", "flow", "locale", "status", "total")
                clauses, args = {
                    "new": ("WHERE created>=?", (now() - 86400,)),
                    "held": ("WHERE status='held' AND expires>?", (now(),)),
                    "expired": ("WHERE status='held' AND expires<=?", (now(),)),
                    "": ("", ()),
                }.get(state_filter, ("WHERE status=?", (state_filter,)))
                records = db.execute("SELECT id,event_date,flow,locale,status,expires,currency, "
                    "COALESCE((SELECT total FROM order_price_revisions WHERE order_id=orders.id ORDER BY revision DESC LIMIT 1),total) AS total "
                    "FROM orders " + clauses + " ORDER BY created DESC,id LIMIT 100", args).fetchall()
        rows = []
        for row in records:
            def rendered(key):
                if heading == "Orders" and key == "status":
                    return payment_admin.tr(self.admin_locale, self.order_status(row))
                if heading == "Orders" and key == "total":
                    return payment_admin.amount(row[key], row["currency"])
                return str(row[key])

            values = "".join(f"<td>{html.escape(rendered(key))}</td>" for key in columns)
            if heading == "Orders":
                values += f'<td><a href="/admin/orders/{row["id"]}">Order details</a></td>'
            rows.append("<tr>" + values + "</tr>")
        table = '<div class="table-scroll"><table><thead><tr>' + "".join(f"<th>{key}</th>" for key in columns)
        table += "</tr></thead><tbody>" + ("".join(rows) or f'<tr><td colspan="{len(columns)}">No records</td></tr>') + "</tbody></table></div>"
        if heading == "Orders":
            t = lambda key: html.escape(customer_portal.label(self.admin_locale, key))
            options = "".join(f'<option value="{key}"{" selected" if state_filter == key else ""}>{t(key)}</option>' for key in filters)
            table = (f'<form class="actions" action="/admin/orders"><label>{t("order_status")}<select name="status">'
                     f'<option value="">{t("all")}</option>{options}</select></label><button>{t("filter")}</button></form>' + table)
        params = {"status": state_filter} if heading == "Orders" and state_filter else None
        return self.admin_page(self.admin_text({"Class registrations":"classes", "Orders":"orders"}[heading]), table, params=params)

    def do_POST(self):
        path = self.path_only
        if re.match(r"/(?:hy|en|ru)/pay/", path) and not portal_access.allowed(self.client_address[0]):
            return self.respond(429, headers=(("Retry-After", "15"),))
        webhook = path == "/api/stripe/webhook"
        origin = self.headers.get("Origin")
        if not webhook and (origin is None or origin != stripe_test.BASE_URL):
            return self.json(403, {"error": "invalid"})
        if admin_route(path):
            self.admin_context()
            if path not in ADMIN_PUBLIC:
                if not self.admin_user:
                    return self.json(401, {"error": "sign_in_required"})
                if not admin_allowed(self.admin_user["role"], "POST", path):
                    return self.json(403, {"error": "forbidden"})
        try:
            length = int(self.headers.get("Content-Length", 0))
            limit = (8388608 if path == "/admin/seasonal/upload" else 1048576
                     if path in ("/admin/boards", "/admin/homepage") or SEASONAL_ADMIN.fullmatch(path)
                     else 262144 if webhook else 65536 if path == "/api/bookings" else 16384)
            if not 0 < length <= limit:
                raise Rejected("invalid")
            if path == "/api/bookings" and not portal_access.allowed(self.client_address[0], "booking"):
                return self.respond(429, '{"error":"rate_limit"}', "application/json", headers=(("Retry-After", "60"),))
            if path == "/api/checkout" and not portal_access.allowed(self.client_address[0], "checkout"):
                return self.json(429, {"error": "rate_limit"})
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise Rejected("invalid")
            if path == "/admin/seasonal/upload":
                media_type = self.headers.get_content_type()
                normalized = seasonal_admin.normalize_media(raw, media_type)
                with transaction(write=True) as db:
                    self.guard_admin(db, "POST", path)
                    filename = seasonal_admin.store_media(db, normalized, media_type)
                return self.json(201, {"filename": filename})
            if webhook:
                accepted = stripe_test.webhook(raw, self.headers.get("Stripe-Signature", ""))
                return self.json(200 if accepted else 409, {"received": accepted})
            if path in ("/api/bookings", "/api/checkout"):
                body = json.loads(raw)
                if not isinstance(body, dict):
                    raise Rejected("invalid")
                try:
                    cookies = SimpleCookie(self.headers.get("Cookie", ""))
                except CookieError:
                    cookies = SimpleCookie()
                session = cookies.get(checkout.COOKIE)
                browser = session.value if session else ""
                if path == "/api/checkout":
                    action, reference = body.get("action", ""), body.get("reference", "")
                    if not DEVELOPMENT or not isinstance(reference, str):
                        raise Rejected("invalid")
                    data, issued = checkout.control(action, browser, reference, now())
                    if not issued:
                        return self.json(200, data)
                    secure = "; Secure" if stripe_test.BASE_URL.startswith("https://") else ""
                    return self.respond(200, json.dumps(data), "application/json", headers=(
                        ("Set-Cookie", f"{checkout.COOKIE}={issued}; Path=/api/; Max-Age={checkout.COOKIE_AGE}; HttpOnly; SameSite=Strict{secure}"),))
                armed = cookies.get(restricted_smtp.COOKIE)
                retry_key = self.headers.get("Idempotency-Key")
                attempt = self.headers.get("Checkout-Attempt")
                if browser and attempt is None and body.get("key") not in tuple(CITIES):
                    raise Rejected("checkout_attempt")
                if not armed and attempt is None:
                    return self.json(201, create_booking(body, retry_key))
                result = create_booking(body, retry_key, smtp_test_token=armed.value if armed else "", browser=browser, attempt=attempt)
                if not armed:
                    return self.json(201, result)
                return self.respond(201, json.dumps(result), "application/json", headers=(
                    ("Set-Cookie", f"{restricted_smtp.COOKIE}=; Path=/api/bookings; Max-Age=0; HttpOnly; SameSite=Strict"),))
            pieces = path.strip("/").split("/", 1)
            if len(pieces) == 2 and pieces[0] in LOCALES and pieces[1].startswith("pay/"):
                token_match = TOKEN.fullmatch(pieces[1])
                if not token_match or not DEVELOPMENT or not stripe_test.configuration_valid():
                    return self.error_page(pieces[0], 409)
                data = parse_qs(raw.decode(), max_num_fields=4)
                purpose = data.get("action", ["deposit"])[0]
                token = token_match[1]
                try:
                    target = self.start_payment(pieces[0], token, purpose, data.get("revision", [""])[0])
                except Rejected:
                    return self.respond(409, document(pieces[0], payment_admin.tr(pieces[0], "payment_status"),
                        f'<p role="alert">{payment_admin.tr(pieces[0], "error")}</p>'
                        f'<a href="/{pieces[0]}/order/{token}">{payment_admin.tr(pieces[0], "order")}</a>'))
                return self.redirect(target)
            data = {key: values[0] for key, values in parse_qs(raw.decode(), max_num_fields=20).items()}
            if path in ADMIN_PUBLIC:
                return self.auth_post(path, data)
            if admin_route(path):
                return self.admin_post(path, data)
            return self.error_page()
        except admin_auth.AuthError as error:
            return self.security_error(error)
        except Rejected as exc:
            code = str(exc)
            return self.json(409 if code in ("checkout_attempt", "checkout_conflict") else 422, {"error": code})
        except (ValueError, TypeError, KeyError, RecursionError):
            return self.json(400, {"error": "invalid"})
        except URLError:
            return self.json(502, {"error": "payment"})

    def start_payment(self, locale, token, purpose, revision):
        receipt = f"/{locale}/order/{token}"
        provider = "stripe_test" if stripe_test.enabled() else "mock"
        with transaction(write=True) as db:
            order = lookup(token, db)
            if not order or revision and str(finance.price(db, order)["revision"]) != revision:
                raise Rejected("payment_state")
            if purpose == "deposit":
                try:
                    verify_payment_date(db, order)
                except Rejected:
                    return receipt
            payment = finance.attempt(db, order, provider, purpose, now())
            if provider == "mock":
                reference = "mock-" + payment["id"]
                finance.process(db, finance.attempt_event(payment, reference, reference, now()), now())
                return receipt
        try:
            session, url = stripe_test.checkout(order, token, payment)
        except (URLError, OSError, ValueError, KeyError):
            with transaction(write=True) as db:
                db.execute("UPDATE payment_attempts SET failure='provider_uncertain',modified=? WHERE id=? AND status='creating'",
                           (now(), payment["id"]))
            raise Rejected("payment_state") from None
        with transaction(write=True) as db:
            current = db.execute("SELECT status,session_id,expires FROM payment_attempts WHERE id=?", (payment["id"],)).fetchone()
            if current["session_id"] not in (None, session):
                raise Rejected("payment_state")
            db.execute("UPDATE payment_attempts SET session_id=?,modified=?,failure='', "
                       "status=CASE WHEN status='creating' THEN 'pending' ELSE status END WHERE id=?",
                       (session, now(), payment["id"]))
            order = lookup(token, db)
            if not order:
                return receipt
            if current["status"] not in ("creating", "pending") or current["expires"] <= now() or order["status"] == "cancelled":
                return receipt
            if purpose == "deposit":
                try:
                    verify_payment_date(db, order)
                except Rejected:
                    return receipt
        return url

    def payment_admin_post(self, data):
        action, actor = data.get("operation"), self.admin_user["id"]
        reason = payment_admin.reason(data)
        timestamp = now()
        target = "/admin/payments/reconciliation"
        with transaction(write=True) as db:
            self.guard_admin(db, "POST", self.path_only, action)
            if action in ("link", "retry", "review", "escalate"):
                finance.resolve(db, data["exception"], action, actor, reason, timestamp, data.get("target_attempt", ""))
            elif action == "rates":
                method, rate = data["method"], int(data["rate"])
                previous = db.execute("SELECT basis_points FROM deposit_settings WHERE method=?", (method,)).fetchone()
                if not previous or not 1 <= rate <= 10000:
                    raise Rejected("payment_state")
                db.execute("UPDATE deposit_settings SET basis_points=? WHERE method=?", (rate, method))
                finance.audit(db, actor, "rates", None, None, str(previous["basis_points"]), str(rate), reason, timestamp)
                admin_auth.audit_security(db, actor, "financial_settings", timestamp)
            else:
                order = finance.get_order(db, data["order"])
                if not order:
                    raise Rejected("payment_state")
                target = "/admin/orders/" + order["id"]
                if action == "revise":
                    finance.revise(db, order, int(data["amount"]), int(data["deposit"]), actor, reason, timestamp)
                elif action == "transition" and data.get("target") in finance.FULFILLMENT:
                    finance.transition(db, order, data["target"], timestamp, actor, reason)
                elif action in ("cash", "refund") and data.get("verified") == "1" and 1 <= len(data.get("reference", "").strip()) <= 160:
                    reference = data["reference"].strip()
                    if action == "cash":
                        finance.manual_cash(db, order, "balance", int(data["amount"]), reference, actor, reason, timestamp)
                    else:
                        finance.refund(db, order, data["original"], reference, int(data["amount"]), actor, reason, timestamp)
                else:
                    raise Rejected("payment_state")
        return self.redirect(target)

    def email_settings_post(self, path, data):
        locale = self.admin_locale
        title = email_settings_admin.text(locale, "title")
        action = data.get("action")
        confirmed = data.get("confirmed") == "1"
        try:
            with transaction(write=True) as db:
                self.guard_admin(db, "POST", path)
                if path == restricted_smtp.CHECKOUT and action == "checkout" and confirmed:
                    token = restricted_smtp.issue(db, now())
                elif path == restricted_smtp.SETTINGS and action == "save":
                    values = tuple(int(data.get(key) == "1") for key in ("enabled", "received", "deposit"))
                    config = restricted_smtp.settings(db)
                    if values[0] and values != (config["enabled"], config["received"], config["deposit"]) and not confirmed:
                        return self.admin_page(title, email_settings_admin.confirmation(locale, action, data))
                    restricted_smtp.update(db, *values, confirmed, self.admin_user["id"], now())
                elif path == restricted_smtp.SETTINGS and action == "test":
                    if not confirmed:
                        return self.admin_page(title, email_settings_admin.confirmation(locale, action, data))
                    restricted_smtp.queue_test(db, data.get("id", ""), locale, confirmed, now())
                else:
                    raise Rejected("smtp_approval")
                admin_auth.audit_security(db, self.admin_user["id"], "smtp_settings", now())
        except Rejected:
            message = email_settings_admin.text(locale, "unapproved")
            return self.admin_page(title, f'<p role="alert">{message}</p>', 422)
        if path == restricted_smtp.CHECKOUT:
            return self.respond(303, headers=(("Location", f"/{locale}/signature-boards"),
                ("Set-Cookie", f"{restricted_smtp.COOKIE}={token}; Path=/api/bookings; Max-Age=1200; HttpOnly; SameSite=Strict")))
        return self.redirect(restricted_smtp.SETTINGS)

    def admin_post(self, path, data):
        if path == "/admin/media":
            return self.remove_media(data)
        if path == admin_policy.BACKUPS:
            return self.backup_post(data)
        if path == admin_policy.SECURITY:
            return self.security_post(data)
        if path in (restricted_smtp.SETTINGS, restricted_smtp.CHECKOUT):
            return self.email_settings_post(path, data)
        customer = ADMIN_CUSTOMER.fullmatch(path)
        if customer:
            customer_id, action = customer[1], data.get("action")
            timestamp, actor = now(), self.admin_user["id"]
            try:
                with transaction(write=True) as db:
                    if action == "note":
                        business_reports.add_note(db, customer_id, actor, data.get("message", "").strip(), timestamp)
                    elif action in ("link", "unlink") and data.get("confirmed") == "1" and re.fullmatch(r"[0-9a-f]{24}", data.get("order", "")):
                        operation = business_reports.link_order if action == "link" else business_reports.unlink_order
                        operation(db, customer_id, data["order"], actor, data.get("reason", "").strip(), timestamp)
                    else:
                        raise Rejected("customer")
            except Rejected:
                return self.admin_page(business_admin.label(self.admin_locale, "profile"),
                    '<p role="alert">' + business_admin.esc(business_admin.label(self.admin_locale, "invalid_customer")) + '</p>'
                    + business_admin.tab(path, business_admin.label(self.admin_locale, "profile")), 422)
            return self.redirect(path)
        portal = ADMIN_PORTAL.fullmatch(path)
        if portal:
            identifier = portal[1]
            action = data.get("action", "")
            t = lambda key: html.escape(customer_portal.label(self.admin_locale, key))
            with transaction(write=True) as db:
                order = finance.get_order(db, identifier)
                if not order:
                    return self.error_page(self.admin_locale)
                if action in ("rotate", "revoke"):
                    if data.get("confirmed") != "1":
                        raise Rejected("portal")
                    token = portal_access.change(db, identifier, action, self.admin_user["id"], data.get("reason", "").strip(), now())
                else:
                    customer_portal.add_update(db, order, action, data.get("message", "").strip(), self.admin_user["id"], now())
                    token = None
            if token:
                url = f'{stripe_test.BASE_URL}/{order["locale"]}/order/{token}'
                return self.admin_page(t("private_link"), f'<p><a rel="noreferrer" href="{html.escape(url)}">{html.escape(url)}</a></p>'
                                       f'<p><a href="/admin/orders/{identifier}">{t("order")}</a></p>')
            return self.redirect("/admin/orders/" + identifier)
        notification = ADMIN_NOTIFICATION.fullmatch(path)
        if notification and notification[2] is None:
            try:
                action = data.get("action", "")
                if action in ("resend", "accepted", "not_accepted") and data.get("confirmed") != "1":
                    raise Rejected("notification")
                with transaction(write=True) as db:
                    row = db.execute("SELECT * FROM notification_jobs WHERE id=?", (notification[1],)).fetchone()
                    if not row:
                        raise Rejected("notification")
                    target = notifications.admin_action(db, row, action, self.admin_user["id"], data.get("reason", "").strip(), now())
            except Rejected:
                return self.admin_page(notification_admin.label(self.admin_locale, "notifications"),
                    '<p role="alert">' + notification_admin.label(self.admin_locale, "error") + '</p>', 422)
            return self.redirect("/admin/notifications/" + target)
        invoice = ADMIN_INVOICE.fullmatch(path)
        if invoice and invoice[2] == "/retry" and data.get("retry") == "1":
            with transaction(write=True) as db:
                changed = db.execute("UPDATE invoices SET status='queued',failure=NULL WHERE id=? AND status='failed'", (invoice[1],))
                if changed.rowcount:
                    db.execute("INSERT INTO audits VALUES (?,?,?,?)", (secrets.token_hex(12), "invoice_retry",
                        json.dumps({"actor": self.admin_user["id"], "invoice": invoice[1]}), now()))
            return self.redirect("/admin/invoices/" + invoice[1]) if changed.rowcount else self.error_page(self.admin_locale, 409)
        if path == "/admin/logout":
            admin_auth.logout(self.admin_token)
            return self.respond(303, headers=(("Location", "/admin/login"), self.admin_cookie(admin_auth.COOKIE, "", 0)))
        account_route = ADMIN_ACCOUNT.fullmatch(path)
        if account_route:
            key = account_route[1]
            email, role, enabled = data.get("email", ""), data.get("role", ""), data.get("enabled") == "1"
            try:
                admin_auth.manage_account(self.admin_user["id"], "" if key == "new" else key,
                                          email, role, enabled, data.get("password", ""), session=self.admin_token)
            except admin_auth.AuthError as error:
                if str(error) in ("reauth_required", "forbidden"):
                    raise
                values = {"email": email[:254], "role": role, "enabled": enabled}
                return self.admin_page(self.admin_text("accounts"),
                    admin_portal.account_form(self.admin_locale, values, key, str(error)), 400)
            return self.redirect("/admin/accounts")
        if path == "/admin/homepage":
            return self.save_promotions(path, data)
        if SEASONAL_ADMIN.fullmatch(path):
            return self.save_campaign(path, data)
        if path in ("/admin/calendar", "/admin/capacity"):
            if path == "/admin/capacity":
                data = {**data, "operation": "block" if data.get("capacity") == "0" else "capacity",
                        "service": "all", "limit": data.get("capacity")}
            try:
                with transaction(write=True) as db:
                    change_calendar(db, data, self.admin_user["id"], now())
            except (ValueError, KeyError, TypeError):
                return self.admin_page(self.admin_text("calendar"),
                    '<p role="alert">' + calendar_admin.label(self.admin_locale, "error") +
                    '</p><a href="/admin/calendar">' + self.admin_text("calendar") + '</a>', 422)
            day = data.get("date", "")
            params = {"year": day[:4], "month": day[5:7], "date": day, "service": data["service"]} if day else {}
            return self.redirect("/admin/calendar" + ("?" + urlencode(params) if params else ""))
        if path in ("/admin/payments", "/admin/payments/reconciliation"):
            try:
                return self.payment_admin_post(data)
            except admin_auth.AuthError:
                raise
            except (ValueError, KeyError, TypeError):
                return self.admin_page(payment_admin.tr(self.admin_locale, "payments"),
                                       '<p role="alert">' + payment_admin.tr(self.admin_locale, "error") + '</p>', 422)
        with transaction(write=True) as db:
            if path == "/admin/boards":
                config = json.loads(data["configuration"])
                validate_catalog(config, image_allowed=lambda name: image_exists(db, name))
                db.execute("INSERT INTO board_catalog VALUES (1, ?) ON CONFLICT(id) DO UPDATE "
                           "SET configuration=excluded.configuration", (json.dumps(config, ensure_ascii=False),))
                subject, target = "signature-boards", "/admin/boards"
            elif path in ("/admin/cancel", "/admin/confirm"):
                subject = data["id"]
                order = finance.get_order(db, subject)
                if not order:
                    raise Rejected("invalid")
                timestamp = now()
                if path == "/admin/cancel":
                    if data.get("acknowledged") != "1":
                        raise Rejected("invalid")
                    finance.transition(db, order, "cancelled", timestamp, self.admin_user["id"],
                                       data.get("reason", "").strip()[:500] or "acknowledged cancellation")
                    target = "/admin/orders/" + subject
                else:
                    finance.transition(db, order, "confirmed", timestamp, self.admin_user["id"], "telephone confirmation")
                    target = "/admin/orders"
            else:
                return self.error_page()
            db.execute("INSERT INTO audits VALUES (?,?,?,?)", (secrets.token_hex(12), path, subject, now()))
        return self.redirect(target)


if __name__ == "__main__":
    if APP_ENV != "development":
        raise SystemExit("Production is disabled pending approved business settings and verification.")
    if DEFAULT_LOCALE not in LOCALES:
        raise SystemExit("DEFAULT_LOCALE must be hy, en, or ru.")
    if not local_admin_origin(stripe_test.BASE_URL):
        raise SystemExit("PUBLIC_URL must be an HTTPS origin or a local loopback HTTP origin.")
    admin_auth.idle_seconds()
    migrate()
    port = int(os.getenv("PORT", "8000"))
    mail_enabled = os.getenv("CUSTOMER_MAIL_WORKER", "1") == "1"
    workers = ("invoice", "notification", "backup") if mail_enabled else ("invoice", "backup")
    monitor = observability.configure(expected_workers=workers)
    with LocalServer(("127.0.0.1", port), Handler) as server:
        print(f"Musical Tables · http://127.0.0.1:{port}", flush=True)
        stop, worker = invoices.start_worker()
        mail_stop, mail_worker = notifications.start_worker() if mail_enabled else (None, None)
        monitor_stop = Event()
        monitor_thread = monitor.start_sampler(monitor_stop)
        backup_stop, backup_worker = recovery.start()
        try:
            server.serve_forever()
        finally:
            monitor_stop.set()
            backup_stop.set()
            stop.set()
            if mail_stop:
                mail_stop.set()
            worker.join(timeout=5)
            if mail_worker:
                mail_worker.join(timeout=5)
            monitor_thread.join(timeout=5)
            backup_worker.join(timeout=5)

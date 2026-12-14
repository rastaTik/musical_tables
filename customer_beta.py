"""Explicit, invitation-only customer beta. Run with python -m customer_beta."""
from contextlib import ExitStack
import fcntl
import hashlib
import hmac
import os
from pathlib import Path
import re
import signal
from threading import Event
import time
from urllib.parse import parse_qs, urlsplit
from http.cookies import CookieError, SimpleCookie
from html import escape

import customer_smtp

PROFILE = "customer-beta"
COOKIE = "mt_beta_access"
AGE = 8 * 3600
HEX = re.compile(r"[0-9a-f]{64}")
INVITE = re.compile(r"[A-Za-z0-9_-]{32,128}")


def config():
    if os.getenv("APP_ENV") != PROFILE or os.getenv("CUSTOMER_BETA_APPROVED") != "1":
        raise ValueError("Explicit Customer Beta approval is required.")
    if any(v for k, v in os.environ.items() if k.startswith(("STRIPE_", "ADMIN_SMTP_"))) or os.getenv("DATABASE_URL"):
        raise ValueError("Payment provider, administrator SMTP and PostgreSQL settings are prohibited.")
    local = os.getenv("CUSTOMER_BETA_LOCAL") == "1"
    origin = customer_smtp.public_origin(os.environ["PUBLIC_URL"], local)
    port = int(os.environ["PORT"])
    if origin != os.environ["PUBLIC_URL"] or not 0 < port < 65536 or local and (
        urlsplit(origin).scheme != "http" or urlsplit(origin).port != port or port == 8000
    ):
        raise ValueError("Invalid canonical beta origin or port.")
    if os.getenv("CUSTOMER_PUBLIC_URL", origin) != origin:
        raise ValueError("Invoice links must use the canonical beta origin.")
    key = os.environ["CUSTOMER_BETA_SESSION_KEY"]
    invites = set(os.environ["CUSTOMER_BETA_INVITE_DIGESTS"].split(","))
    if not HEX.fullmatch(key) or len(set(key)) < 8 or not all(HEX.fullmatch(item) for item in invites):
        raise ValueError("Provide randomly generated invitation digests and a separate 32-byte session key.")
    disk = Path(os.environ["CUSTOMER_BETA_DISK"])
    database = disk / "customer-beta.sqlite3"
    if (not disk.is_absolute() or disk.resolve() != disk or not disk.is_dir()
            or disk.stat().st_uid != os.getuid() or disk.stat().st_mode & 0o077):
        raise ValueError("An owner-only beta disk directory is required.")
    if not local and not os.path.ismount(disk):
        raise ValueError("The beta persistent disk is not mounted.")
    if os.getenv("SQLITE_PATH") != str(database) or database.is_symlink():
        raise ValueError("Use the dedicated database path on the beta disk.")
    if any(Path(str(database) + suffix).is_symlink() for suffix in ("-wal", "-shm", "-journal")):
        raise ValueError("Unexpected SQLite sidecar.")
    mail = mail_settings()  # Refuse inconsistent or incomplete external mail approval.
    if local and mail:
        raise ValueError("Local beta rehearsal uses durable mail capture only.")
    return origin, port, local, bytes.fromhex(key), invites, database


def mail_settings():
    enabled = os.getenv("CUSTOMER_BETA_EXTERNAL_MAIL") == "1"
    if not enabled:
        return None
    settings = customer_smtp.approved_settings(False)
    recipients = frozenset(item.lower() for item in os.getenv("CUSTOMER_BETA_RECIPIENTS", "").split(","))
    if not settings or not all(customer_smtp.valid_recipient(item) for item in recipients):
        raise ValueError("External beta mail requires approved SMTP and an exact recipient allowlist.")
    return settings, recipients


def sign(key, body):
    return hmac.digest(key, body.encode(), "sha256").hex()


def session_valid(value, key, invites, now):
    parts = value.split(".")
    if len(parts) != 3:
        return False
    identity, expiry, signature = parts
    return bool(identity in invites and re.fullmatch(r"[0-9]{1,12}", expiry)
                and now < int(expiry) <= now + AGE and HEX.fullmatch(signature)
                and hmac.compare_digest(signature, sign(key, f"{identity}.{expiry}")))


def handler_class(base, origin, local, key, invites):
    from admin_auth import AuthError, charge

    class BetaHandler(base):
        def respond(self, status, content="", kind="text/html; charset=utf-8", headers=(), **options):
            options.update(cache="no-store", referrer_policy="no-referrer")
            return super().respond(status, content, kind, (
                ("X-Robots-Tag", "noindex, nofollow, noarchive"),
                *((("Strict-Transport-Security", "max-age=86400"),) if not local else ()),
                *headers,
            ), **options)

        def admitted(self, write=False):
            if self.headers.get_all("Host") != [urlsplit(origin).netloc] or not local and (
                self.headers.get_all("X-Forwarded-Proto") != ["https"]
            ):
                self.respond(421)
                return False
            if write and self.headers.get_all("Origin") != [origin]:
                self.respond(403)
                return False
            if self.path_only == "/api/stripe/webhook":
                self.respond(404)
                return False
            if write and (self.headers.get_all("Transfer-Encoding") or
                          len(self.headers.get_all("Content-Length", [])) != 1):
                self.respond(400)
                return False
            return True

        def invited(self):
            try:
                token = SimpleCookie(self.headers.get("Cookie", "")).get(COOKIE)
            except CookieError:
                return False
            return bool(token and session_valid(token.value, key, invites, int(time.time())))

        def invite_page(self, denied=False):
            target = "/" if self.path_only == "/beta-access" else self.path
            target = escape(target, quote=True)
            return self.respond(403 if denied else 200, '<!doctype html><html lang="en"><meta charset="utf-8">'
                '<title>Musical Tables private beta</title><h1>Musical Tables private beta</h1>'
                '<form method="post" action="/beta-access"><label>Invitation code '
                f'<input name="code" type="password" autocomplete="off" required></label>'
                f'<input name="next" type="hidden" value="{target}"><button>Continue</button></form></html>')

        def do_GET(self):
            if self.path_only == "/healthz":
                return super().do_GET()
            if self.admitted():
                if self.path_only in {"/healthz", "/readyz", "/robots.txt"}:
                    return super().do_GET()
                if self.path_only == "/beta-access":
                    return self.invite_page()
                if not self.invited():
                    return self.invite_page(True)
                return super().do_GET()

        def do_POST(self):
            if not self.admitted(write=True):
                return
            if self.path_only != "/beta-access":
                if not self.invited():
                    return self.respond(403)
                return super().do_POST()
            try:
                length = int(self.headers["Content-Length"])
                if not 0 < length <= 2048:
                    return self.respond(400)
                charge("beta_invite", self.client_address[0], limit=60)
                form = parse_qs(self.rfile.read(length).decode("ascii"), max_num_fields=2)
                code, = form["code"]
                target, = form.get("next", ["/"])
                if not re.fullmatch(r"/(?!/)[A-Za-z0-9_/?&=.#~+%:-]*", target):
                    target = "/"
            except AuthError:
                return self.respond(429)
            except (ValueError, KeyError):
                return self.respond(400)
            if not INVITE.fullmatch(code):
                return self.invite_page(True)
            identity = hashlib.sha256(code.encode()).hexdigest()
            if identity not in invites:
                return self.invite_page(True)
            body = f"{identity}.{int(time.time()) + AGE}"
            flags = "; Secure" if not local else ""
            return self.respond(303, headers=(("Location", target), ("Set-Cookie",
                f"{COOKIE}={body}.{sign(key, body)}; HttpOnly; SameSite=Lax; Path=/; Max-Age={AGE}{flags}")))

    return BetaHandler


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("serve", "initialize"))
    args = parser.parse_args()
    os.umask(0o077)
    origin, port, local, key, invites, path = config()
    os.environ["SYSTEM_OBSERVABILITY_DIR"] = str(path.parent / "observability")
    key_path = path.parent / "admin-mfa.key"
    os.environ["ADMIN_MFA_KEY_FILE"] = str(key_path)
    from database import migrate
    import admin_mfa
    import server

    with path.with_name(".customer-beta.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.action == "initialize":
            with path.open("xb"):
                pass
            migrate()
            admin_mfa.create_key(key_path)
            return
        if not path.is_file() or path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o077:
            raise SystemExit("Initialize the dedicated beta database first.")
        admin_mfa.cipher()
        migrate()
        monitor = server.observability.configure(expected_workers=("invoice", "notification"))
        handler = handler_class(server.Handler, origin, local, key, invites)
        def terminate(signum, frame):
            raise KeyboardInterrupt
        signal.signal(signal.SIGTERM, terminate)
        with server.LocalServer(("127.0.0.1" if local else "0.0.0.0", port), handler) as http, ExitStack() as stack:
            for start in (server.invoices.start_worker, server.notifications.start_worker):
                stop, worker = start()
                stack.callback(worker.join, 30)
                stack.callback(stop.set)
            monitor_stop = Event()
            sampler = monitor.start_sampler(monitor_stop)
            stack.callback(sampler.join, 5)
            stack.callback(monitor_stop.set)
            print(f"Musical Tables private beta · {origin}", flush=True)
            try:
                http.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == "__main__":
    main()

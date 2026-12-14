"""Disposable loopback TLS SMTP integration check. No external mail is sent."""

import base64
import os
import re
import secrets
import socketserver
import sqlite3
import ssl
import subprocess
import sys
import tempfile
import threading
from contextlib import contextmanager
from dataclasses import replace
from email import policy
from email.parser import BytesParser
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

import database
import invoices
import notifications
import reconciliation as finance
import restricted_smtp as restricted
from operations import create_booking, lookup, now
from test_core import test_order

RECIPIENTS = {f"{locale}@example.test" for locale in ("hy", "en", "ru")}


class Capture(socketserver.BaseRequestHandler):
    def handle(self):
        stream = self.request
        stream.settimeout(8)
        reader = stream.makefile("rb")
        encrypted, authenticated = False, False
        recipient = ""

        def reply(value):
            stream.sendall(value + b"\r\n")

        def tls():
            nonlocal stream, reader, encrypted
            reader.close()
            stream = self.server.context.wrap_socket(stream, server_side=True)
            reader = stream.makefile("rb")
            encrypted = True

        try:
            if self.server.mode == "tls":
                tls()
            reply(b"220 Fixture SMTP")
            while raw := reader.readline(1_000_000):
                command, _, argument = raw.strip().partition(b" ")
                command = command.upper()
                if command == b"EHLO":
                    reply(b"250-fixture")
                    reply(b"250 AUTH PLAIN" if encrypted else b"250 STARTTLS")
                elif command == b"STARTTLS" and not encrypted:
                    reply(b"220 TLS ready")
                    tls()
                elif command == b"AUTH" and encrypted:
                    auth, _, encoded = argument.partition(b" ")
                    if auth == b"PLAIN" and base64.b64decode(encoded) == self.server.auth:
                        authenticated = True
                        self.server.authenticated += 1
                        reply(b"235 Accepted")
                    else:
                        reply(b"535 Rejected")
                elif command == b"MAIL" and authenticated:
                    reply(b"250 Sender OK")
                elif command == b"RCPT" and authenticated:
                    recipient = argument.decode().partition(":")[2].strip("<>")
                    reply(b"250 Recipient OK" if recipient in RECIPIENTS else b"550 Fixture recipient only")
                elif command == b"DATA" and authenticated and recipient in RECIPIENTS:
                    reply(b"354 End with period")
                    data = []
                    while line := reader.readline(1_000_000):
                        if line == b".\r\n":
                            break
                        data.append(line[1:] if line.startswith(b"..") else line)
                    message = BytesParser(policy=policy.default).parsebytes(b"".join(data))
                    if self.server.reject_next:
                        self.server.reject_next = False
                        self.server.retry_ids.append(str(message["Message-ID"]))
                        reply(b"451 Temporary fixture rejection")
                    else:
                        self.server.messages.append(message)
                        if self.server.drop_next:
                            self.server.drop_next = False
                            return
                        reply(b"250 Fixture accepted")
                elif command == b"QUIT":
                    reply(b"221 Bye")
                    return
                else:
                    reply(b"530 TLS and authentication required")
        except (OSError, ssl.SSLError):
            pass
        finally:
            reader.close()
            stream.close()


@contextmanager
def capture_server(context, mode, auth):
    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), Capture) as server:
        server.context, server.mode, server.auth = context, mode, auth
        server.authenticated = 0
        server.messages, server.retry_ids = [], []
        server.reject_next, server.drop_next = False, False
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()


def verify_restricted():
    from server import Handler
    with tempfile.TemporaryDirectory(prefix="smtp-fixture-", dir="var") as directory:
        folder = Path(directory).resolve()
        config, cert, key = (folder / name for name in ("openssl.cnf", "ca.pem", "key.pem"))
        config.write_text("[req]\nprompt = no\ndistinguished_name = dn\nx509_extensions = ext\n"
                          "[dn]\nCN = 127.0.0.1\n[ext]\nsubjectAltName = IP:127.0.0.1\nbasicConstraints = critical,CA:TRUE\n")
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                        "-config", str(config), "-keyout", str(key), "-out", str(cert)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        password = secrets.token_urlsafe(24)
        auth = b"\0" + restricted.SENDER.encode() + b"\0" + password.encode()
        configured = restricted.smtp_settings
        with (capture_server(context, "tls", auth) as listener,
              patch.dict(os.environ, {"SSL_CERT_FILE": str(cert)}),
              patch.multiple("stripe_test", BASE_URL="http://127.0.0.1:8000", SECRET="", SIGNING_SECRET=""),
              patch.multiple(database, DATABASE_URL=None, DB_PATH=str(folder / "capture.sqlite3")),
              patch.object(restricted.smtp_keychain, "credential", return_value=password),
              patch.object(restricted, "smtp_settings", side_effect=lambda secret: replace(configured(secret),
                  host="127.0.0.1", port=listener.server_address[1])),
              patch.object(sys.modules[__name__], "RECIPIENTS", {restricted.RECIPIENT})):
            database.migrate()
            historical = test_order(locale="en", contacts=restricted.TEST_CONTACTS)
            create_booking(historical)
            with database.transaction(write=True) as db:
                restricted.update(db, 1, 1, 1, True, "fixture", now())
                capability = restricted.issue(db, now())
            order = create_booking(test_order(locale="en", contacts=restricted.TEST_CONTACTS), smtp_test_token=capability)
            Handler.start_payment(None, "en", order["token"], "deposit", "1")
            while invoices.render_next():
                pass
            while notifications.process_next():
                pass
            assert listener.authenticated == len(listener.messages) == 2
            assert all(str(message["To"]) == restricted.RECIPIENT and str(message["Subject"]).startswith("[TEST] ")
                       for message in listener.messages)
            attachment, = [item for message in listener.messages for item in message.iter_attachments()]
            assert "MT-TEST-" in attachment.get_filename()
            with database.transaction() as db:
                invoice = db.execute("SELECT checksum FROM invoices WHERE kind='preliminary'").fetchone()
                assert sha256(attachment.get_payload(decode=True)).hexdigest() == invoice["checksum"]
                assert db.execute("SELECT COUNT(*) AS n FROM notification_jobs WHERE provider_reference='local_capture'").fetchone()["n"] == 1
            print("Restricted worker implicit TLS, certificate validation, authentication, allowlisted envelope and exact TEST PDF PASS")


def fixture_worker(stamp):
    # The production branch is enabled only in this isolated test process, for a loopback
    # host and a disposable database. The application production startup guard remains intact.
    assert os.environ["CUSTOMER_SMTP_HOST"] == "127.0.0.1"
    assert Path(database.DB_PATH).parent.name.startswith("smtp-fixture-")
    assert not database.DATABASE_URL
    with patch.object(notifications, "DEVELOPMENT", False):
        while notifications.process_next(stamp):
            pass


def verify():
    with tempfile.TemporaryDirectory(prefix="smtp-fixture-", dir="var") as directory, patch.object(database,"DATABASE_URL",None):
        folder = Path(directory).resolve()
        config, cert, key, db = (folder / name for name in ("openssl.cnf", "ca.pem", "key.pem", "fixture.sqlite3"))
        config.write_text("[req]\nprompt = no\ndistinguished_name = dn\nx509_extensions = ext\n"
                          "[dn]\nCN = 127.0.0.1\n[ext]\nsubjectAltName = IP:127.0.0.1\nbasicConstraints = critical,CA:TRUE\n")
        wrong_ca = folder / "unrelated-ca.pem"
        for certificate, private_key in ((cert, key), (wrong_ca, folder / "unrelated-key.pem")):
            subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-config",str(config),
                            "-keyout",str(private_key),"-out",str(certificate)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(cert, key)
        username, password = "synthetic-fixture-user", secrets.token_urlsafe(24)
        env = {
            **os.environ, "APP_ENV":"development", "DATABASE_URL":"", "SQLITE_PATH":str(db),
            "CUSTOMER_SMTP_ENABLED":"1","CUSTOMER_SMTP_APPROVED":"1","CUSTOMER_SMTP_HOST":"127.0.0.1",
            "CUSTOMER_SMTP_USER":username,"CUSTOMER_SMTP_PASSWORD":password,"CUSTOMER_SMTP_FROM":"orders@example.com",
            "CUSTOMER_SMTP_NAME":"Musical Tables Fixture","CUSTOMER_SMTP_REPLY_TO":"reply@example.com",
            "CUSTOMER_PUBLIC_URL":"https://orders.example.com","CUSTOMER_LINK_SECRET":secrets.token_urlsafe(48),
            "CUSTOMER_PDF_MAX_BYTES":"4000000","CUSTOMER_SMTP_TIMEOUT":"4","CUSTOMER_SMTP_MAX_ATTEMPTS":"5",
            "CUSTOMER_SMTP_RETRY_INITIAL_SECONDS":"3","CUSTOMER_SMTP_RETRY_MAX_SECONDS":"10","SSL_CERT_FILE":str(cert),
        }
        auth = b"\0" + username.encode() + b"\0" + password.encode()

        def run_worker(server, stamp, overrides=None):
            settings = {**env,"CUSTOMER_SMTP_PORT":str(server.server_address[1]),"CUSTOMER_SMTP_SECURITY":server.mode,
                        **(overrides or {})}
            subprocess.run([sys.executable, __file__, "--worker", str(stamp)], env=settings, timeout=40, check=True)

        with patch.object(database,"DB_PATH",str(db)), patch.object(notifications,"DEVELOPMENT",False), patch.dict("os.environ",env,clear=True):
            database.migrate()
            identifiers = {}
            for locale in ("hy","en","ru"):
                body = test_order(locale=locale)
                body["contacts"]["email"] = f"{locale}@example.test"
                order = lookup(create_booking(body)["token"])
                identifiers[locale] = order["id"]
                with database.transaction(write=True) as session:
                    attempt = finance.attempt(session, order, "mock", "deposit", now())
                    ref = "smtp-fixture-" + locale
                    assert finance.process(session,finance.attempt_event(attempt,ref,ref,now()),now()) == "applied"
            while invoices.render_next():
                pass
            stamp = now() + 1
            abandoned = notifications.claim_job(stamp)
            assert abandoned["delivery_scope"] == "production"
            with capture_server(tls, "starttls", auth) as server:
                server.reject_next = True
                run_worker(server, stamp)
                with database.transaction() as session:
                    failed = session.execute("SELECT * FROM notification_jobs WHERE status='retry'").fetchone()
                    assert failed["failure"] == "smtp_temporary" and failed["next_retry"] == stamp + 3, failed["failure"]
                    assert failed["provider_reference"] == server.retry_ids[0]
                assert len(server.messages) == 4
                run_worker(server, stamp + notifications.LEASE + 1)
                assert len(server.messages) == 6
                sent_ids = [str(message["Message-ID"]) for message in server.messages]
                assert len(set(sent_ids)) == 6
                assert server.retry_ids[0] in sent_ids and server.authenticated == 7
                for locale, subject in (("hy","Կանխավճարը ստացվել է"),("en","Deposit received"),("ru","Предоплата получена")):
                    message = next(msg for msg in server.messages if subject in str(msg["Subject"]))
                    assert str(message["To"]) == f"{locale}@example.test"
                    assert str(message["Reply-To"]) == "reply@example.com"
                    assert message["From"].addresses[0].display_name == "Musical Tables Fixture"
                    html = message.get_body(("html",)).get_content()
                    plain = message.get_body(("plain",)).get_content()
                    assert f'lang="{locale}"' in html
                    link = re.search(r"https://orders\.example\.com/(?:hy|en|ru)/order/[A-Za-z0-9_-]{43}", plain)[0]
                    assert lookup(urlsplit(link).path.rsplit("/", 1)[1])["id"] == identifiers[locale]
                    part, = message.iter_attachments()
                    with database.transaction() as session:
                        inv = session.execute("SELECT number,pdf FROM invoices JOIN invoice_documents ON invoices.id=invoice_id "
                                              "WHERE invoices.order_id=? AND invoices.kind='preliminary'",(identifiers[locale],)).fetchone()
                    assert part.get_payload(decode=True) == bytes(inv["pdf"])
                    assert part.get_filename() == "Musical-Tables-" + inv["number"] + ".pdf"
                with database.transaction() as session:
                    outcome = session.execute("SELECT outcome,failure FROM notification_attempts WHERE id=?",(abandoned["claim"],)).fetchone()
                    assert tuple(outcome) == ("retry","abandoned")
                print("STARTTLS and authentication, 6 captured messages, three locales, exact PDFs, HTTPS portal links, backoff and worker restart PASS")

            with capture_server(tls, "tls", auth) as server:
                def enqueue(stamp):
                    with database.transaction(write=True) as session:
                        original = session.execute("SELECT * FROM notification_jobs WHERE order_id=? AND kind='deposit' AND resend_of IS NULL",
                                                   (identifiers["en"],)).fetchone()
                        return notifications.admin_action(session,original,"resend","synthetic operator","Loopback fixture resend",stamp)
                first = enqueue(stamp + 200)
                run_worker(server, stamp + 200)
                assert len(server.messages) == 1
                server.drop_next = True
                second = enqueue(stamp + 201)
                run_worker(server, stamp + 201)
                with database.transaction() as session:
                    row = session.execute("SELECT * FROM notification_jobs WHERE id=?",(second,)).fetchone()
                    assert row["status"] == "uncertain"
                    assert row["provider_reference"] == str(server.messages[-1]["Message-ID"])
                    assert session.execute("SELECT status FROM notification_jobs WHERE id=?",(first,)).fetchone()[0] == "sent"
                run_worker(server, stamp + 600)
                assert len(server.messages) == 2
                third = enqueue(stamp + 601)
                run_worker(server, stamp + 601, {"SSL_CERT_FILE":str(wrong_ca)})
                with database.transaction() as session:
                    row = session.execute("SELECT status,failure FROM notification_jobs WHERE id=?",(third,)).fetchone()
                    assert tuple(row) == ("failed","smtp_tls_verification"), tuple(row)
                    assert session.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                    assert not session.execute("PRAGMA foreign_key_check").fetchall()
                assert len(server.messages) == 2
                print("Implicit TLS, certificate rejection, uncertain SMTP outcome and no automatic duplicate PASS")


if __name__ == "__main__":
    if sys.argv[1:] == ["--restricted"]:
        verify_restricted()
    elif len(sys.argv) == 3 and sys.argv[1] == "--worker":
        fixture_worker(int(sys.argv[2]))
    else:
        verify()

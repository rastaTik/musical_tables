"""One explicitly approved SMTP invoice test from a disposable development checkout."""
import argparse
from contextlib import contextmanager
from email import policy
from email.headerregistry import Address
from email.parser import BytesParser
from getpass import GetPassWarning, getpass
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import smtplib
import ssl
import sys
import tempfile
from threading import Thread
import time
from unittest.mock import patch
import warnings

import database
from business import APP_ENV, LOCALES, ROOT
from customer_smtp import valid_recipient
from mail_transport import connect

HOST = "smtp.mail.ru"
MAILBOX = "legacy-sender@example.test"
EVIDENCE = ROOT / "var" / "local-smtp-tests"


class Blocked(Exception):
    """A sanitized operator error."""


class UncertainSubmission(Blocked):
    """The provider may have accepted DATA before the connection failed."""


@contextmanager
def checkout_site():
    import invoices
    import notifications
    from server import Handler, LocalServer
    import stripe_test

    class TestHandler(Handler):
        def do_GET(self):
            if self.path_only.startswith("/admin"):
                return self.error_page()
            return super().do_GET()

        def do_POST(self):
            if self.path_only.startswith("/admin") or self.path_only == "/api/stripe/webhook":
                return self.error_page()
            return super().do_POST()

    with tempfile.TemporaryDirectory() as folder, patch.object(database, "DATABASE_URL", None), patch.object(
            database, "DB_PATH", str(Path(folder) / "checkout.sqlite3")), patch.multiple(
            stripe_test, SECRET="", SIGNING_SECRET=""), LocalServer(("127.0.0.1", 0), TestHandler) as server:
        origin = f"http://127.0.0.1:{server.server_port}"
        with patch.object(stripe_test, "BASE_URL", origin), patch.dict(os.environ, {
            "CUSTOMER_PUBLIC_URL": origin, "CUSTOMER_SMTP_ENABLED": "0", "CUSTOMER_SMTP_APPROVED": "0",
            "CUSTOMER_PDF_MAX_BYTES": "4000000",
        }):
            database.migrate()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            workers = (invoices.start_worker(), notifications.start_worker())
            try:
                yield origin
            finally:
                for stop, worker in workers:
                    stop.set()
                for stop, worker in workers:
                    worker.join()
                server.shutdown()
                thread.join()


def extracted_pdf(message):
    parts = list(message.iter_attachments())
    if (len(parts) != 1 or parts[0].get_content_type() != "application/pdf" or
            not (parts[0].get_filename() or "").startswith("Musical-Tables-MT-TEST-")):
        raise Blocked("Expected exactly one TEST PDF attachment.")
    pdf = parts[0].get_payload(decode=True)
    if not pdf or not pdf.startswith(b"%PDF-"):
        raise Blocked("Invalid PDF attachment.")
    return pdf


def wait_for_invoice(fixture_email, locale, timeout=900):
    from operations import now
    from reconciliation import finances

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with database.transaction() as db:
            rows = db.execute(
                "SELECT j.id, j.order_id, m.mime, i.number, i.checksum FROM notification_jobs j "
                "JOIN notification_messages m ON m.job_id=j.id JOIN invoices i ON i.id=j.invoice_id "
                "WHERE j.recipient=? AND j.locale=? AND j.kind='deposit' AND j.status='sent' "
                "AND j.delivery_scope='development' AND j.provider_reference='local_capture' "
                "AND j.attachment_mode='attachment' AND i.kind='preliminary' AND i.status='ready' "
                "AND i.order_id=j.order_id", (fixture_email, locale)).fetchall()
            if len(rows) > 1:
                raise Blocked("More than one matching test deposit. No message sent.")
            if rows:
                row = rows[0]
                order = db.execute("SELECT * FROM orders WHERE id=?", (row["order_id"],)).fetchone()
                state = finances(db, order, now())
                entries = state["entries"]
                if (order["flow"] != "boards" or order["status"] != "awaiting_confirmation" or
                        order["currency"] != "usd" or len(entries) != 1 or
                        (entries[0]["provider"], entries[0]["kind"], entries[0]["purpose"], entries[0]["amount"])
                        != ("mock", "payment", "deposit", state["deposit"])):
                    raise Blocked("Order did not contain exactly one verified mock deposit.")
                message = BytesParser(policy=policy.SMTP).parsebytes(row["mime"])
                pdf = extracted_pdf(message)
                if (not row["number"].startswith("MT-TEST-") or
                        not str(message["Subject"]).startswith("[TEST] ") or
                        sha256(pdf).hexdigest() != row["checksum"]):
                    raise Blocked("The TEST invoice and captured attachment did not match.")
                return message, dict(row), state
        time.sleep(.25)
    raise Blocked("No matching mock deposit and invoice were captured before the test timed out.")


def envelope(message, recipient, run_id):
    if not valid_recipient(recipient):
        raise Blocked("Enter one valid test recipient.")
    for header in ("From", "Sender", "To", "Cc", "Bcc", "Reply-To", "Message-ID", "X-Musical-Tables-Test-ID"):
        del message[header]
    message["From"] = Address(display_name="Musical Tables", addr_spec=MAILBOX)
    message["To"] = Address(addr_spec=recipient)
    message["Message-ID"] = f"<{run_id}@mail.ru>"
    message["X-Musical-Tables-Test-ID"] = run_id


def relay(message, recipient, password):
    try:
        with connect(HOST, "tls", 465, 15, MAILBOX, password) as smtp:
            tls = smtp.sock.version()
            try:
                refused = smtp.send_message(message, from_addr=MAILBOX, to_addrs=[recipient])
            except (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused, smtplib.SMTPDataError):
                raise Blocked("Mail.ru rejected the SMTP submission. No automatic retry.") from None
            except (OSError, smtplib.SMTPException):
                raise UncertainSubmission("SMTP submission outcome is uncertain. Check the inbox before considering another test.") from None
            if refused:
                raise Blocked("Mail.ru declined the approved test recipient.")
            return tls
    except ssl.SSLCertVerificationError:
        raise Blocked("Mail.ru certificate or hostname validation failed.") from None
    except smtplib.SMTPAuthenticationError:
        raise Blocked("Mail.ru rejected SMTP authentication. Check the SMTP-only application password.") from None
    except (OSError, smtplib.SMTPException, ValueError):
        raise Blocked("Could not establish and authenticate the TLS SMTP connection.") from None


def terminal_password():
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise Blocked("Run in your own interactive Terminal. Password input must be hidden.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        try:
            password = getpass("Mail.ru SMTP application password (hidden): ")
        except GetPassWarning:
            raise Blocked("Hidden password input is unavailable in this terminal.") from None
    if not password:
        raise Blocked("No password entered.")
    return password


def send(locale, recipient):
    if APP_ENV != "development" or not sys.stdin.isatty() or not sys.stderr.isatty():
        raise Blocked("Local SMTP Test Mode requires development and an interactive Terminal.")
    recipient = recipient or input("Approved test recipient: ").strip()
    if not valid_recipient(recipient):
        raise Blocked("Enter one valid test recipient.")
    run_id = secrets.token_hex(16)
    fixture_email = f"fixture-{run_id[:12]}@example.test"
    with checkout_site() as origin:
        print(f"Open {origin}/{locale}/signature-boards")
        print(f"Add a Signature Board to the cart, choose a delivery date, and use this checkout email: {fixture_email}")
        print("Use name Musical Tables TEST, phone 213-555-0100, and address 100 Test Street, Los Angeles, CA 90012.")
        print("Select online payment, submit checkout, then click Pay test deposit. Waiting for the TEST PDF…", flush=True)
        message, row, state = wait_for_invoice(fixture_email, locale)
        envelope(message, recipient, run_id)
        EVIDENCE.mkdir(mode=0o700, parents=True, exist_ok=True)
        directory = Path(tempfile.mkdtemp(dir=EVIDENCE))
        report = directory / "report.json"
        evidence = {"message_id": str(message["Message-ID"]), "recipient": recipient, "invoice": row["number"],
                    "pdf_sha256": row["checksum"], "locale": locale, "smtp_status": "not_sent"}
        report.write_text(json.dumps(evidence, indent=2))
        dollars, cents = divmod(state["deposit"], 100)
        print(f"Prepared {row['number']} with a verified mock deposit of USD {dollars}.{cents:02d}.")
        phrase = f"SEND ONE TEST TO {recipient}"
        print(f"To approve this one real email, type exactly: {phrase}")
        if input("> ") != phrase:
            raise Blocked("Approval not confirmed. No message sent.")
        password = terminal_password()
        print(f"Verification report: {report.relative_to(ROOT)}", flush=True)
        evidence["smtp_status"] = "submission_started"
        report.write_text(json.dumps(evidence, indent=2))
        try:
            tls = relay(message, recipient, password)
        except Blocked as error:
            evidence.update(smtp_status="uncertain" if isinstance(error, UncertainSubmission) else "blocked",
                            outcome=str(error))
            report.write_text(json.dumps(evidence, indent=2))
            raise
        finally:
            del password
        evidence.update(smtp_status="accepted", tls=tls, certificate_verified=True, authenticated=True)
        report.write_text(json.dumps(evidence, indent=2))
        print(f"Mail.ru accepted one TEST message over {tls}. Message-ID: {evidence['message_id']}")
        print("Download the received message as .eml from the approved inbox. Paste its local file path to verify it.")
        received = input("Received .eml path (or Enter to verify later): ").strip()
        if received:
            verify(report, Path(received).expanduser())
        else:
            print(f"Verify later: .venv/bin/python local_smtp_test.py verify {report.relative_to(ROOT)} RECEIVED.eml")


def verify(report, received):
    evidence = json.loads(report.read_text())
    if evidence["smtp_status"] != "accepted":
        raise Blocked("The evidence does not record an accepted SMTP submission.")
    if received.stat().st_size > 10_000_000:
        raise Blocked("Use the original received TEST message in .eml format.")
    message = BytesParser(policy=policy.default).parsebytes(received.read_bytes())
    if not message.get_all("Received"):
        raise Blocked("Use the original delivered message from the approved recipient's inbox.")
    pdf = extracted_pdf(message)
    if (str(message["Message-ID"]) != evidence["message_id"] or not str(message["Subject"]).startswith("[TEST] ") or
            [address.addr_spec for address in message["To"].addresses] != [evidence["recipient"]] or
            [address.addr_spec for address in message["From"].addresses] != [MAILBOX] or
            sha256(pdf).hexdigest() != evidence["pdf_sha256"] or
            list(message.iter_attachments())[0].get_filename() != "Musical-Tables-" + evidence["invoice"] + ".pdf"):
        raise Blocked("The received message or attachment does not match this test.")
    evidence["received_pdf_verified"] = True
    report.write_text(json.dumps(evidence, indent=2))
    print("PASS: received TEST email, Message-ID, recipient and exact PDF attachment verified.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    sending = modes.add_parser("send")
    sending.add_argument("--enable-local-smtp-test", action="store_true", required=True)
    sending.add_argument("--recipient")
    sending.add_argument("--locale", choices=LOCALES, default="en")
    checking = modes.add_parser("verify")
    checking.add_argument("report", type=Path)
    checking.add_argument("received", type=Path)
    args = parser.parse_args()
    try:
        if args.mode == "send":
            send(args.locale, args.recipient)
        else:
            verify(args.report, args.received)
    except Blocked as error:
        parser.exit(1, f"BLOCKED: {error}\n")
    except (EOFError, KeyboardInterrupt):
        parser.exit(1, "Stopped. Check the verification report before initiating another send.\n")
    except Exception as error:
        parser.exit(1, f"BLOCKED: {type(error).__name__}. Check the verification report for send status.\n")


if __name__ == "__main__":
    main()

"""Certificate-verified SMTP shared by customer mail and administrator reset mail."""

import smtplib
import ssl
from contextlib import contextmanager, suppress


@contextmanager
def connect(host, mode, port, timeout, username="", password=""):
    if mode not in ("starttls", "tls"):
        raise ValueError("TLS required")
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    connection = (smtplib.SMTP_SSL(host, port, context=context, timeout=timeout) if mode == "tls"
                  else smtplib.SMTP(host, port, timeout=timeout))
    try:
        if mode == "starttls":
            connection.starttls(context=context)
        if username:
            connection.login(username, password)
        yield connection
    finally:
        # QUIT failure after an accepted DATA response must not cancel acceptance.
        with suppress(OSError):
            connection.close()

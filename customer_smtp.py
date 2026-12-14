"""Offline validation for the provider-independent customer SMTP configuration."""

import ipaddress
import os
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

HOST_LABEL = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?")


def dns_name(value):
    return bool(value and len(value) <= 253 and all(HOST_LABEL.fullmatch(label) for label in value.split(".")))


def valid_recipient(value):
    if not isinstance(value, str) or len(value) > 254:
        return False
    if not re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@[A-Za-z0-9.-]+\.[A-Za-z0-9-]{2,63}", value):
        return False
    local, domain = value.rsplit("@", 1)
    return not local.startswith(".") and not local.endswith(".") and ".." not in local and dns_name(domain)


def valid_host(value):
    try:
        ipaddress.ip_address(value)
        return "%" not in value
    except ValueError:
        return dns_name(value)


def public_origin(value, development):
    if not re.fullmatch(r"https?://[A-Za-z0-9.\[\]:-]+/?", value):
        raise ValueError("public_url")
    parsed = urlsplit(value)
    port = parsed.port
    host = parsed.hostname or ""
    if port is not None and not 1 <= port <= 65535:
        raise ValueError("public_url")
    if development and host in ("127.0.0.1", "localhost", "::1"):
        return value.rstrip("/")
    if not development and parsed.scheme == "https" and dns_name(host) and re.search(r"\.[a-z]{2,}$", host):
        if not host.endswith((".local", ".localhost", ".invalid", ".test", ".example")):
            return value.rstrip("/")
    raise ValueError("public_url")


def configured_origin(development, env):
    value = env.get("CUSTOMER_PUBLIC_URL") or env.get("PUBLIC_URL") or ("http://127.0.0.1:8000" if development else "")
    return public_origin(value, development)


@dataclass(frozen=True)
class RetryPolicy:
    attempts: int = 5
    initial: int = 30
    maximum: int = 3600

    def delay(self, attempt):
        return min(self.maximum, self.initial * 2 ** min(20, max(0, attempt - 1)))


def bound(env, key, default, low, high):
    value = env.get(key, "") or str(default)
    if not value.isascii() or not value.isdecimal() or len(value) > 6 or not low <= int(value) <= high:
        raise ValueError(key)
    return int(value)


def retry_policy(env):
    initial = bound(env, "CUSTOMER_SMTP_RETRY_INITIAL_SECONDS", 30, 1, 3600)
    return RetryPolicy(bound(env, "CUSTOMER_SMTP_MAX_ATTEMPTS", 5, 1, 10), initial,
                       bound(env, "CUSTOMER_SMTP_RETRY_MAX_SECONDS", 3600, initial, 86400))


@dataclass(frozen=True)
class SmtpSettings:
    host: str
    port: int
    mode: str
    timeout: int
    sender: str
    sender_name: str
    reply: str
    username: str = field(repr=False)
    password: str = field(repr=False)
    retry: RetryPolicy


def inspect(env=None):
    env = os.environ if env is None else env
    issues = []
    host = env.get("CUSTOMER_SMTP_HOST", "")
    mode = env.get("CUSTOMER_SMTP_SECURITY", "starttls")
    if not valid_host(host):
        issues.append("smtp_host")
    if mode not in ("tls", "starttls"):
        issues.append("smtp_tls")
    try:
        port = bound(env, "CUSTOMER_SMTP_PORT", 465 if mode == "tls" else 587, 1, 65535)
        timeout = bound(env, "CUSTOMER_SMTP_TIMEOUT", 10, 1, 30)
    except ValueError:
        issues.append("smtp_connection_settings")
    sender = env.get("CUSTOMER_SMTP_FROM", "")
    name = env.get("CUSTOMER_SMTP_NAME", "Musical Tables")
    reply = env.get("CUSTOMER_SMTP_REPLY_TO", "")
    if not valid_recipient(sender) or not name.strip() or len(name) > 120 or not name.isprintable() or (reply and not valid_recipient(reply)):
        issues.append("smtp_sender")
    user, password = env.get("CUSTOMER_SMTP_USER", ""), env.get("CUSTOMER_SMTP_PASSWORD", "")
    if bool(user) != bool(password) or any(not value.isascii() or not value.isprintable() for value in (user, password) if value):
        issues.append("smtp_auth")
    try:
        configured_origin(False, env)
    except ValueError:
        issues.append("smtp_public_url")
    signing = env.get("CUSTOMER_LINK_SECRET", "")
    if len(signing) < 32 or not signing.isascii() or not signing.isprintable() or any(char.isspace() for char in signing) or len(set(signing)) < 8:
        issues.append("smtp_signing")
    try:
        retry = retry_policy(env)
    except ValueError:
        issues.append("smtp_retry")
    if issues:
        return None, tuple(issues)
    return SmtpSettings(host, port, mode, timeout, sender, name, reply, user, password, retry), ()


def health(development, env=None):
    env = os.environ if env is None else env
    _, issues = inspect(env)
    enabled = env.get("CUSTOMER_SMTP_ENABLED") == "1"
    approved = env.get("CUSTOMER_SMTP_APPROVED") == "1"
    state = "local_capture" if development else "smtp_disabled" if not enabled else (
        "smtp_approval_required" if not approved else "smtp_invalid" if issues else "smtp_ready")
    return state, issues, approved


def approved_settings(development, env=None):
    env = os.environ if env is None else env
    if development or env.get("CUSTOMER_SMTP_ENABLED") != "1" or env.get("CUSTOMER_SMTP_APPROVED") != "1":
        return None
    return inspect(env)[0]

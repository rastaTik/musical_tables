"""Encrypted authenticator seeds and one-use recovery codes."""
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import re
import secrets
import stat

from cryptography.fernet import Fernet, InvalidToken
import pyotp
import qrcode


class FactorError(ValueError):
    pass


def cipher():
    path = os.getenv("ADMIN_MFA_KEY_FILE", "")
    if not path:
        raise FactorError("mfa_unavailable")
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as file:
            info = os.fstat(file.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise FactorError("mfa_unavailable")
            return Fernet(file.read(64).strip())
    except (OSError, ValueError) as error:
        raise FactorError("mfa_unavailable") from error


def create_key(path):
    path = Path(path).resolve().parent / Path(path).name
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file:
        file.write(Fernet.generate_key() + b"\n")


def encrypted_seed(account):
    return cipher().encrypt(f"{account}:{pyotp.random_base32()}".encode()).decode()


def authenticator(account, seed):
    try:
        owner, value = cipher().decrypt(seed.encode()).decode().split(":", 1)
        if owner != account:
            raise InvalidToken()
        return pyotp.TOTP(value)
    except (InvalidToken, UnicodeError, ValueError):
        raise FactorError("mfa_unavailable") from None


def time_step(account, seed, code, timestamp):
    if not re.fullmatch(r"[0-9]{6}", code):
        raise FactorError("mfa_invalid")
    totp = authenticator(account, seed)
    step = timestamp // totp.interval
    # Select the newest matching step only, including when two adjacent codes coincide.
    for candidate in (step + 1, step, step - 1):
        instant = datetime.fromtimestamp(candidate * totp.interval, timezone.utc)
        if totp.verify(code, for_time=instant):
            return candidate
    raise FactorError("mfa_invalid")


def verify(db, account, code, timestamp):
    row = db.execute("SELECT * FROM administrator_mfa WHERE account_id=?", (account,)).fetchone()
    if not row:
        return None
    value = code.replace("-", "").strip().lower()
    if re.fullmatch(r"[a-f0-9]{32}", value):
        fingerprint = sha256(f"{account}:{value}".encode()).hexdigest()
        used = db.execute("DELETE FROM administrator_recovery_codes WHERE account_id=? AND code_hash=?",
                          (account, fingerprint)).rowcount
        if used:
            return "recovery_used"
        raise FactorError("mfa_invalid")
    step = time_step(account, row["encrypted_seed"], value, timestamp)
    if not db.execute("UPDATE administrator_mfa SET last_step=? WHERE account_id=? AND last_step<?",
                      (step, account, step)).rowcount:
        raise FactorError("mfa_invalid")
    return None


def recovery_codes(db, account):
    db.execute("DELETE FROM administrator_recovery_codes WHERE account_id=?", (account,))
    codes = [secrets.token_hex(16) for _ in range(10)]
    for code in codes:
        db.execute("INSERT INTO administrator_recovery_codes VALUES (?,?)",
                   (sha256(f"{account}:{code}".encode()).hexdigest(), account))
    return ["-".join(code[i:i+8] for i in range(0, len(code), 8)) for code in codes]


def qr_png(account, email, seed):
    uri = authenticator(account, seed).provisioning_uri(name=email, issuer_name="Musical Tables Admin")
    image = BytesIO()
    qrcode.make(uri, box_size=4).save(image, format="PNG")
    return image.getvalue()


def clear(db, account):
    for table in ("administrator_mfa", "administrator_mfa_pending", "administrator_recovery_codes"):
        db.execute(f"DELETE FROM {table} WHERE account_id=?", (account,))

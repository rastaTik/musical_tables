"""Project 2 SMTP credential in the macOS login Keychain."""
import ctypes as c
from getpass import GetPassWarning, getpass
import sys
import warnings

SERVICE = b"Musical Tables Project 2 restricted SMTP"
ACCOUNT = b"legacy-sender@example.test"


class KeychainError(Exception):
    pass


def frameworks():
    if sys.platform != "darwin":
        raise KeychainError("unavailable")
    sec = c.CDLL("/System/Library/Frameworks/Security.framework/Security")
    cf = c.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    pointer, integer = c.c_void_p, c.c_uint32
    sec.SecKeychainFindGenericPassword.argtypes = [pointer, integer, c.c_char_p, integer, c.c_char_p,
                                                    c.POINTER(integer), c.POINTER(pointer), c.POINTER(pointer)]
    sec.SecKeychainAddGenericPassword.argtypes = [pointer, integer, c.c_char_p, integer, c.c_char_p,
                                                   integer, c.c_char_p, c.POINTER(pointer)]
    sec.SecKeychainItemModifyAttributesAndData.argtypes = [pointer, pointer, integer, c.c_char_p]
    sec.SecKeychainItemFreeContent.argtypes = [pointer, pointer]
    sec.SecKeychainSetUserInteractionAllowed.argtypes = [c.c_ubyte]
    cf.CFRelease.argtypes = [pointer]
    cf.CFRelease.restype = None
    return sec, cf


def prefix():
    return None, len(SERVICE), SERVICE, len(ACCOUNT), ACCOUNT


def credential():
    sec, _ = frameworks()
    # A background worker must fail closed when the login Keychain is locked or denies access.
    if sec.SecKeychainSetUserInteractionAllowed(0):
        raise KeychainError("unavailable")
    length, secret = c.c_uint32(), c.c_void_p()
    status = sec.SecKeychainFindGenericPassword(*prefix(), c.byref(length), c.byref(secret), None)
    if status:
        raise KeychainError("missing" if status == -25300 else "unavailable")
    try:
        value = c.string_at(secret, length.value).decode("utf-8")
        if not value:
            raise KeychainError("missing")
        return value
    finally:
        sec.SecKeychainItemFreeContent(None, secret)


def store(value):
    sec, cf = frameworks()
    secret, item = value.encode("utf-8"), c.c_void_p()
    status = sec.SecKeychainFindGenericPassword(*prefix(), None, None, c.byref(item))
    if status == -25300:
        status = sec.SecKeychainAddGenericPassword(*prefix(), len(secret), secret, None)
    elif status == 0:
        try:
            status = sec.SecKeychainItemModifyAttributesAndData(item, None, len(secret), secret)
        finally:
            cf.CFRelease(item)
    if status:
        raise KeychainError("unavailable")


if __name__ == "__main__":
    if sys.argv[1:] != ["setup"] or not sys.stdin.isatty() or not sys.stderr.isatty():
        sys.exit("Run .venv/bin/python -m smtp_keychain setup in your own Terminal.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            secret = getpass("Mail.ru SMTP application password (hidden): ")
        if not secret or not secret.isascii() or not secret.isprintable():
            sys.exit("Enter the SMTP application password.")
        store(secret)
        del secret
    except (KeychainError, GetPassWarning, OSError):
        sys.exit("Could not store the credential securely in the login Keychain.")
    print("Credential stored. The Email Settings page shows the background worker’s read status.")

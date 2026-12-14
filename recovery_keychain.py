"""Owner-controlled versioned recovery keys, separate from the SMTP credential."""
import ctypes as c
from pathlib import Path
import re
import secrets
import stat
import os

from smtp_keychain import KeychainError, frameworks

SERVICE = b"Musical Tables Project 2 recovery capsule"


def account(slot):
    if not re.fullmatch(r"v[1-9][0-9]{0,2}", slot):
        raise KeychainError("invalid_slot")
    return slot.encode("ascii")


def keychain(slot, value=None, *, handle=None):
    """Add without replacing or read a binary value. No shell or command-line secrets."""
    sec, _ = frameworks()
    identifier = account(slot)
    identity = handle, len(SERVICE), SERVICE, len(identifier), identifier
    if sec.SecKeychainSetUserInteractionAllowed(0):
        raise KeychainError("unavailable")
    if value is not None:
        if len(value) != 32:
            raise KeychainError("invalid_key")
        result = sec.SecKeychainAddGenericPassword(*identity, len(value), value, None)
        if result:
            raise KeychainError("exists" if result == -25299 else "unavailable")
        return None
    length, secret = c.c_uint32(), c.c_void_p()
    result = sec.SecKeychainFindGenericPassword(*identity, c.byref(length), c.byref(secret), None)
    if result:
        raise KeychainError("missing" if result == -25300 else "unavailable")
    try:
        if length.value != 32:
            raise KeychainError("invalid_key")
        return c.string_at(secret, length.value)
    finally:
        sec.SecKeychainItemFreeContent(None, secret)


def read_copy(path):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1 or info.st_mode & 0o077:
            raise KeychainError("private_copy_required")
        value = stream.read(33)
        if len(value) != 32:
            raise KeychainError("invalid_key")
        return value


def initialize(slot, directory, *, backend=keychain):
    account(slot)
    try:
        backend(slot)
    except KeychainError as error:
        if str(error) != "missing":
            raise
    else:
        raise KeychainError("exists")
    value = secrets.token_bytes(32)
    # Finish the offline copy first. If Keychain insertion fails, recover it with import.
    write_copy(directory / (slot + ".key"), value)
    backend(slot, value)
    if backend(slot) != value:
        raise KeychainError("verification")


def write_copy(path, value):
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_EXCL | os.O_CREAT | os.O_NOFOLLOW, 0o600), "wb") as file:
        file.write(value)
        file.flush()
        os.fsync(file.fileno())
    fd = os.open(path.parent, os.O_DIRECTORY | os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    if read_copy(path) != value:
        raise KeychainError("verification")


def transfer_copy(slot, source, destination):
    account(slot)
    source = offline_directory(source)
    destination = offline_directory(destination)
    if source.stat().st_dev == destination.stat().st_dev:
        raise KeychainError("separate_volume_required")
    value = read_copy(source / (slot + ".key"))
    if not secrets.compare_digest(value, keychain(slot)):
        raise KeychainError("verification")
    write_copy(destination / (slot + ".key"), value)


def offline_directory(path):
    if not path.is_absolute() or path.resolve() != path or path.is_symlink():
        raise KeychainError("private_copy_required")
    info = path.stat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077
            or info.st_dev == Path.home().stat().st_dev
            or not path.is_relative_to(Path("/Volumes"))):
        raise KeychainError("separate_volume_required")
    return path

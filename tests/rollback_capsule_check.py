"""Synthetic-only recovery capsule and key workflow acceptance."""
from contextlib import closing
from hashlib import sha256
import os
from pathlib import Path
import secrets
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory

import local_upgrade as upgrade
import recovery_archive as archive
from recovery_keychain import KeychainError, initialize, read_copy
from rollback_capsule import capsule, restore, verify_rejection, verify_runtime

ROOT = Path(__file__).resolve().parents[1]


def synthetic_key(folder):
    stash = folder / "simulated-keychain"
    stash.mkdir(mode=0o700)
    offline = folder / "offline-fixture"
    offline.mkdir(mode=0o700)

    def backend(slot, value=None):
        file = stash / (slot + ".key")
        if value is not None:
            with os.fdopen(os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as output:
                output.write(value)
        elif file.exists():
            return read_copy(file)
        else:
            raise KeychainError("missing")

    initialize("v1", offline, backend=backend)
    key = backend("v1")
    assert key == read_copy(offline / "v1.key")
    try:
        initialize("v1", offline, backend=backend)
    except KeychainError as error:
        assert str(error) == "exists"
    else:
        raise AssertionError("Key was overwritten")
    check = subprocess.run([sys.executable, "-c",
                            "import hashlib,sys;from pathlib import Path;from recovery_keychain import read_copy;"
                            "assert hashlib.sha256(read_copy(Path(sys.argv[1]))).digest()==sys.stdin.buffer.read()",
                            stash/"v1.key"], input=sha256(key).digest(), cwd=ROOT, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, check=True, timeout=5)
    assert not check.returncode
    return key


def run(sqlite_fixture, runtime):
    if not sqlite_fixture.resolve().is_relative_to(Path("/private/tmp")):
        raise ValueError("Use a disposable synthetic fixture.")
    with TemporaryDirectory() as scratch:
        folder = Path(scratch)
        fixture = folder / "synthetic.sqlite3"
        upgrade.snapshot(sqlite_fixture, fixture)
        with closing(sqlite3.connect(fixture)) as db:
            with db:
                db.execute("UPDATE local_smtp_settings SET enabled=0,approval=''")
                db.execute("INSERT INTO notification_local_settings VALUES (1,?) ON CONFLICT (id) "
                           "DO UPDATE SET signing_key=excluded.signing_key", ("fixture-legacy-signing-material",))
        before = archive.digest(fixture)
        token = synthetic_key(folder)
        output = folder / "sealed.mtbackup"
        work = upgrade.private(folder / "build")
        size = capsule(fixture, output, token, runtime, work)
        assert output.stat().st_mode & 0o777 == 0o600
        for name, altered, key in (
            ("wrong-key", output, secrets.token_bytes(32)),
            ("corrupt", folder/"corrupt.mtbackup", token),
        ):
            if altered != output:
                raw = output.read_bytes()
                altered.write_bytes(raw[:-1] + bytes((raw[-1] ^ 1,)))
            try:
                restore(altered, key, folder/name)
            except archive.RecoveryError as error:
                assert str(error) == "integrity"
            else:
                raise AssertionError(name)
        verified = upgrade.private(folder / "verify")
        details = verify_runtime(output, token, runtime, verified)
        original_archive = archive.digest(output)
        assert verify_rejection(output, token, verified) == {
            "incorrect_key_rejected": True, "corruption_rejected": True}
        assert archive.digest(output) == original_archive
        assert details["existing_pdf"] and details["existing_order"]
        restored = verified / "restore" / "contents" / "state.sqlite3"
        assert b"fixture-legacy-signing-material" not in restored.read_bytes()
        assert archive.digest(fixture) == before
        print(f"PASS synthetic capsule {size} bytes, {details['admin_routes_per_locale']} Admin routes per locale, "
              "existing fixture order and exact PDF, authenticated corruption and key rejection")
        print("PASS versioned synthetic secret matched offline copy, duplicate refused, and fresh process reopened the key fixture")


if __name__ == "__main__":
    run(Path(sys.argv[1]), sys.argv[2])

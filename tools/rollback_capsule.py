"""Prepare and verify an encrypted schema-013 recovery capsule without a live apply mode."""
import argparse
from contextlib import closing
from datetime import UTC, datetime
from getpass import GetPassWarning, getpass
from hashlib import sha256
from http.cookiejar import CookieJar
import json
import os
from pathlib import Path, PurePosixPath
import secrets
import shutil
import socket
import sqlite3
import stat
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import build_opener, HTTPCookieProcessor, HTTPRedirectHandler, ProxyHandler, Request
import warnings

import local_upgrade as upgrade

from business import ROOT
import recovery_archive as crypto
from recovery_keychain import KeychainError, initialize, keychain, offline_directory, read_copy, transfer_copy
from staging_migrate import fingerprint

CANDIDATE_COMMIT = "0931c48290b070003a47ce9848238140ee643fd8"
SCHEMA = "013_restricted_local_smtp.sql"
SIGNING = "notification_local_settings"
METADATA = ("runtime.json", "recovery.md", "activation.md")
DB_FILE = "state.sqlite3"


def runtime_details(runtime, cwd):
    program = """
import importlib.metadata as metadata, json, platform, sqlite3, sys
print(json.dumps(dict(python=platform.python_version(), sqlite=sqlite3.sqlite_version, machine=platform.machine(),
                      packages={p.metadata['Name'].lower():p.version for p in metadata.distributions()})))
"""
    outcome = upgrade.run(runtime, cwd, {"PATH": os.defpath, "PYTHONDONTWRITEBYTECODE": "1"}, program)
    if outcome.returncode != 0:
        raise upgrade.Failure(2, "legacy_runtime")
    result = json.loads(outcome.stdout)
    if result["python"] != "3.14.2" or tuple(map(int, result["sqlite"].split("."))) < (3, 50, 4):
        raise upgrade.Failure(2, "legacy_runtime")
    return result


def empty_fingerprint():
    return fingerprint((), ("signing_key",))


def migration_hashes(source):
    folder = source / "migrations"
    return {path.relative_to(folder).as_posix():crypto.digest(path)["sha256"]
            for path in folder.rglob("*.sql")}


def clean_snapshot(source, destination):
    expected = upgrade.inspect_db(source)
    if not expected["versions"] or expected["versions"][-1] != SCHEMA or expected["external_smtp"]:
        raise upgrade.Failure(2, "source_schema_or_smtp")
    upgrade.snapshot(source, destination)
    if upgrade.inspect_db(destination) != expected:
        raise upgrade.Failure(3, "concurrent_source_change")
    with closing(sqlite3.connect(destination)) as connection:
        connection.execute("PRAGMA secure_delete=ON")
        connection.execute("DELETE FROM notification_local_settings")
        connection.commit()
        connection.execute("VACUUM")
    expected["facts"]["tables"][SIGNING] = empty_fingerprint()
    if upgrade.inspect_db(destination) != expected:
        raise upgrade.Failure(3, "snapshot_parity")
    return expected


def inventory(folder):
    return {path.relative_to(folder).as_posix(): crypto.digest(path) for path in folder.rglob("*") if path.is_file()}


def candidate_source(folder):
    if upgrade.revision(upgrade.CANDIDATE) != CANDIDATE_COMMIT:
        raise upgrade.Failure(2, "candidate_ref_changed")
    upgrade.load_release(upgrade.CANDIDATE, folder)


def require_private(path):
    if not path.is_absolute() or path.is_symlink() or path.resolve() != path or not path.is_dir():
        raise upgrade.Failure(2, "private_directory")
    info = path.stat()
    if info.st_uid != os.getuid() or info.st_mode & 0o077 or path.is_relative_to(ROOT / "public"):
        raise upgrade.Failure(2, "private_directory")
    return path


def capsule(source, output, secret, runtime, work):
    inputs = upgrade.private(work / "inputs")
    release = inputs / "candidate"
    candidate_source(release)
    baseline = clean_snapshot(source, inputs / DB_FILE)
    crypto.copy_assets(ROOT, inputs)
    details = runtime_details(runtime, release)
    (inputs / "runtime.json").write_text(json.dumps(details, sort_keys=True))
    for name, doc in zip(METADATA[1:], ("ROLLBACK_RUNBOOK.md", "LOCAL_DEPLOYMENT_RUNBOOK.md")):
        (inputs / name).write_bytes((ROOT / doc).read_bytes())
    facts = {"version":1, "provenance":"FUNCTIONALLY VERIFIED SUBSTITUTE", "commit":CANDIDATE_COMMIT,
             "created":datetime.now(UTC).isoformat(), "files":inventory(inputs),
             "migrations":migration_hashes(release),
             "database":sha256(json.dumps(baseline, sort_keys=True).encode()).hexdigest(),
             "startup":{"entry":"server.py","profile":"development","bind":"127.0.0.1","worker_mode":"off for verification"},
             "separate_dependencies":["Keychain recovery key", "protected offline recovery key copy",
                                      "optional SMTP application password", "mail-link signing material if required",
                                      "MFA key if later enabled", "approved Python installer and dependency wheels"],
             "normalization":["legacy plaintext notification signing key excluded"]}
    (inputs / "manifest.json").write_text(json.dumps(facts, sort_keys=True))
    tar = work / "payload.tar"
    encrypted = output.parent / (".partial-" + secrets.token_hex(16))
    try:
        with tarfile.open(tar, "x") as package:
            for name in ("manifest.json", *sorted(facts["files"])):
                package.add(inputs / name, arcname=name, recursive=False)
        crypto.transform(tar, encrypted, secret)
        restore(encrypted, secret, work / "publish-check")
        os.link(encrypted, output)  # Atomic publication without overwriting an existing bundle.
        crypto.fsync_directory(output.parent)
    finally:
        encrypted.unlink(missing_ok=True)
    return output.stat().st_size


def restore(bundle, key, work):
    upgrade.private(work)
    plain = work / "plaintext.tar"
    crypto.transform(bundle, plain, key, decrypt=True)
    contents = upgrade.private(work / "contents")
    reference = work / "reference"
    candidate_source(reference)
    expected_paths = {f"candidate/{name}": facts for name, facts in inventory(reference).items()}
    expected_names = {DB_FILE, *METADATA, *crypto.assets(ROOT), *expected_paths}
    with tarfile.open(plain, "r:") as package:
        head = package.next()
        if head is None or head.name != "manifest.json" or not head.isfile() or head.size > 1048576:
            raise upgrade.Failure(3, "manifest")
        manifest = json.load(package.extractfile(head))
        if (manifest["version"] != 1 or manifest["commit"] != CANDIDATE_COMMIT or set(manifest["files"]) != expected_names
                or any(manifest["files"][name] != facts for name, facts in expected_paths.items())):
            raise upgrade.Failure(3, "manifest")
        expected_migrations = migration_hashes(reference)
        if manifest["migrations"] != expected_migrations:
            raise upgrade.Failure(3, "migration_manifest")
        pending = set(expected_names)
        while (item := package.next()) is not None:
            if item.name not in pending or not item.isfile() or item.size != manifest["files"][item.name]["size"]:
                raise upgrade.Failure(3, "archive_member")
            dest = contents / PurePosixPath(item.name)
            dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with package.extractfile(item) as src, dest.open("xb") as out:
                while data := src.read(1048576):
                    out.write(data)
            dest.chmod(0o600)
            if crypto.digest(dest) != manifest["files"][item.name]:
                raise upgrade.Failure(3, "file_integrity")
            pending.remove(item.name)
        if pending:
            raise upgrade.Failure(3, "archive_incomplete")
    plain.unlink()
    checked = upgrade.inspect_db(contents / DB_FILE)
    expected_versions = sorted({PurePosixPath(name).name for name in expected_migrations})
    if (checked["versions"] != expected_versions or checked["external_smtp"]
            or checked["facts"]["tables"][SIGNING] != empty_fingerprint()
            or manifest["database"] != sha256(json.dumps(checked, sort_keys=True).encode()).hexdigest()):
        raise upgrade.Failure(3, "database_integrity")
    # The active static images of this rehearsal must also work with the archived candidate.
    for name in crypto.assets(ROOT):
        if crypto.digest(contents / name) != crypto.digest(contents / "candidate" / name):
            raise upgrade.Failure(3, "candidate_media_incompatibility")
    return contents


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        return None


def rejected_owner_login(runtime, source, work, target, email, password):
    """Report only the reason for a rejected login, using the restored release's Argon2 verifier."""
    program = """
from contextlib import closing
import json, os, sqlite3, sys
from pathlib import Path
import admin_auth
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

email, password = json.load(sys.stdin)
try:
    email = admin_auth.normalize_email(email)
except admin_auth.AuthError:
    print("invalid_email")
    raise SystemExit
with closing(sqlite3.connect(Path(os.environ["SQLITE_PATH"]).as_uri() + "?mode=ro", uri=True)) as db:
    row = db.execute("SELECT enabled, password_hash FROM administrator_accounts WHERE email=?", (email,)).fetchone()
if row is None:
    print("account_missing")
elif not row[0]:
    print("account_disabled")
elif not 1 <= len(password) <= 128:
    print("password_length")
else:
    try:
        admin_auth.HASHER.verify(row[1], password)
    except VerifyMismatchError:
        print("password_mismatch")
    except (InvalidHashError, VerificationError):
        print("hash_unusable")
    else:
        print("credential_match_session_rejected")
"""
    result = subprocess.run((runtime, "-c", program), cwd=source,
                            env=upgrade.clean_env(work, target),
                            input=json.dumps((email, password)).encode(),
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10)
    reason = result.stdout.strip()
    allowed = {b"invalid_email", b"account_missing", b"account_disabled", b"password_length",
               b"password_mismatch", b"hash_unusable", b"credential_match_session_rejected"}
    return reason.decode("ascii") if result.returncode == 0 and reason in allowed else "diagnostic_failed"


def verify_owner_session(origin, runtime, source, work, target, email, password):
    cookies = CookieJar()
    client = build_opener(ProxyHandler({}), HTTPCookieProcessor(cookies), NoRedirect())
    form = urlencode({"email": email, "password": password}).encode()
    login = Request(origin + "/admin/login?lang=en", form, {"Origin": origin})
    try:
        response = client.open(login, timeout=3)
    except HTTPError as error:
        response = error
    with response:
        status, location = response.status, response.headers.get("Location")
    if status in (400, 401):
        reason = rejected_owner_login(runtime, source, work, target, email, password)
        raise upgrade.Failure(6, "owner_login_" + reason)
    if status == 403:
        raise upgrade.Failure(6, "owner_login_origin_rejected")
    if status == 429:
        raise upgrade.Failure(6, "owner_login_rate_limited")
    if status != 303 or location != "/admin":
        raise upgrade.Failure(6, "owner_login_unexpected_http_" + str(status))
    status, page = upgrade.request(client, origin, "/admin?lang=en")
    if status != 200 or b"/admin/logout" not in page:
        raise upgrade.Failure(6, "owner_login_session_dashboard_http_" + str(status))


def checked_restore(bundle, key, runtime, work):
    restored = restore(bundle, key, work / "restore")
    previous, sql = restored / "candidate", restored / DB_FILE
    runtime_now = runtime_details(runtime, previous)
    if runtime_now != json.loads((restored/"runtime.json").read_text()):
        raise upgrade.Failure(2, "legacy_dependencies")
    return previous, sql


def browser_rehearsal(bundle, key, runtime, work):
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise upgrade.Failure(2, "owner_terminal_required")
    previous, sql = checked_restore(bundle, key, runtime, work)
    before = upgrade.inspect_db(sql)
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", 8010))
        except OSError:
            port = upgrade.port_number()
        else:
            port = 8010
    with upgrade.launch(runtime, previous, work, sql, port=port, candidate=True) as origin:
        status, page = upgrade.request(build_opener(ProxyHandler({})), origin, "/admin/login?lang=en")
        if status != 200 or b'action="/admin/login"' not in page:
            raise upgrade.Failure(6, "browser_login_page")
        if upgrade.inspect_db(sql) != before:
            raise upgrade.Failure(6, "rollback_startup_changed_data")
        print(f"Isolated Admin login ready: {origin}/admin/login?lang=en", flush=True)
        try:
            input("Keep this Terminal open. Press Return here to stop the rehearsal. ")
        except (EOFError, KeyboardInterrupt):
            pass
    print("Isolated browser rehearsal stopped.")


def verify_runtime(bundle, key, runtime, work, *, owner_login=False):
    previous, sql = checked_restore(bundle, key, runtime, work)
    inspected = upgrade.inspect_db(sql)
    expected_balances = upgrade.balances(runtime, previous, work, sql, 1800000000)
    with upgrade.launch(runtime, previous, work, sql, candidate=True) as origin:
        upgrade.smoke(origin, sql, candidate=True)
    if upgrade.inspect_db(sql) != inspected:
        raise upgrade.Failure(6, "rollback_startup_changed_data")
    clone = work / "login-check.sqlite3"
    upgrade.snapshot(sql, clone)
    email, password = upgrade.fixture_user(runtime, previous, work, clone)
    with upgrade.launch(runtime, previous, work, clone, candidate=True) as origin:
        results = upgrade.smoke(origin, clone, email, password, candidate=True, admin_paths=upgrade.LEGACY_ADMIN)
    if upgrade.balances(runtime, previous, work, clone, 1800000000) != expected_balances:
        raise upgrade.Failure(6, "rollback_finances")
    if owner_login:
        if not sys.stdin.isatty() or not sys.stderr.isatty():
            raise upgrade.Failure(2, "owner_terminal_required")
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            email, password = getpass("Administrator email (hidden): "), getpass("Administrator password (hidden): ")
        owner_clone = work / "owner-login-check.sqlite3"
        upgrade.snapshot(sql, owner_clone)
        with upgrade.launch(runtime, previous, work, owner_clone, candidate=True) as origin:
            verify_owner_session(origin, runtime, previous, work, owner_clone, email, password)
        results["owner_login"] = "PASS isolated"
    return results


def verify_rejection(bundle, key, work):
    """Check authentication on disposable files without modifying the owner archive."""
    probe = upgrade.private(work / "authentication-check")
    corrupt = probe / "corrupt.mtbackup"
    shutil.copyfile(bundle, corrupt)
    corrupt.chmod(0o600)
    with corrupt.open("r+b") as stream:
        stream.seek(-1, os.SEEK_END)
        tag_byte = stream.read(1)[0]
        stream.seek(-1, os.SEEK_END)
        stream.write(bytes((tag_byte ^ 1,)))
    wrong_key = bytes((key[0] ^ 1,)) + key[1:]
    for source, trial, name in ((bundle, wrong_key, "wrong_key"), (corrupt, key, "corruption")):
        plaintext = probe / "unauthenticated.tar"
        try:
            crypto.transform(source, plaintext, trial, decrypt=True)
        except crypto.RecoveryError as error:
            if str(error) != "integrity":
                raise
        else:
            raise upgrade.Failure(3, name + "_accepted")
        finally:
            plaintext.unlink(missing_ok=True)
    shutil.rmtree(probe)
    return {"incorrect_key_rejected": True, "corruption_rejected": True}


def confirmation(words):
    if not sys.stdin.isatty() or not sys.stderr.isatty() or input(f"Type {words} to continue: ") != words:
        raise upgrade.Failure(2, "owner_confirmation")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("status","init","import","transfer","capture","verify","browser"))
    parser.add_argument("--key-id", required=True)
    parser.add_argument("--offline-dir", type=Path)
    parser.add_argument("--source-dir", type=Path)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--legacy-python", type=Path)
    parser.add_argument("--owner-login", action="store_true")
    args = parser.parse_args()
    try:
        if args.owner_login and args.action != "verify":
            raise upgrade.Failure(2, "owner_login_verify_only")
        if args.source_dir and args.action != "transfer":
            raise upgrade.Failure(2, "source_directory_transfer_only")
        if args.action == "transfer":
            if not args.source_dir or not args.offline_dir:
                raise upgrade.Failure(2, "source_and_destination_required")
            confirmation("TRANSFER RECOVERY KEY")
            transfer_copy(args.key_id, args.source_dir, args.offline_dir)
            print("Recovery key copy verified on the destination volume.")
            return
        if args.action in ("init", "import"):
            directory = offline_directory(args.offline_dir) if args.offline_dir else None
            if directory is None:
                raise upgrade.Failure(2, "offline_directory_required")
            confirmation("INITIALIZE RECOVERY KEY" if args.action == "init" else "IMPORT RECOVERY KEY")
            if args.action == "init":
                initialize(args.key_id, directory)
            else:
                from recovery_keychain import account
                account(args.key_id)
                keychain(args.key_id, read_copy(directory / (args.key_id + ".key")))
            print("Recovery key available. Eject the encrypted recovery volume.")
            return
        secret = keychain(args.key_id)
        if args.action == "status":
            print("Recovery key available.")
            return
        if not args.archive or args.archive.suffix != ".mtbackup" or not args.legacy_python or not args.legacy_python.is_absolute():
            raise upgrade.Failure(2, "explicit_archive_and_runtime_required")
        require_private(args.archive.parent)
        if args.action == "capture":
            confirmation("CAPTURE RECOVERY CAPSULE")
        else:
            item = args.archive.lstat()
            if not stat.S_ISREG(item.st_mode) or item.st_uid != os.getuid() or item.st_mode & 0o077:
                raise upgrade.Failure(2, "private_archive_required")
        with TemporaryDirectory(dir=args.archive.parent, prefix=".recovery-check-") as isolated:
            work = Path(isolated)
            if args.action == "capture":
                print(f"Encrypted recovery capsule verified and published ({capsule(upgrade.ACTIVE, args.archive, secret, str(args.legacy_python), work)} bytes).")
            elif args.action == "browser":
                browser_rehearsal(args.archive, secret, str(args.legacy_python), work)
            else:
                verified = verify_runtime(args.archive, secret, str(args.legacy_python), work, owner_login=args.owner_login)
                rejected = verify_rejection(args.archive, secret, work)
                print(json.dumps({"result":"PASS isolated candidate recovery", **verified, **rejected}))
    except (OSError, KeychainError, crypto.RecoveryError, upgrade.Failure, ValueError, RuntimeError,
            GetPassWarning, subprocess.SubprocessError) as error:
        label = error.category if isinstance(error, upgrade.Failure) else str(error) if isinstance(error, KeychainError) else type(error).__name__
        print(f"Recovery operation failed ({label}).", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()

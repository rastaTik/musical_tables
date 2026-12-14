"""Stage and verify the owner-approved Phase 6 local cutover with writes frozen."""
from base64 import urlsafe_b64encode
from contextlib import closing
from datetime import UTC, datetime
from hashlib import file_digest, sha256
from http.cookiejar import CookieJar
from importlib.metadata import distributions
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import HTTPCookieProcessor, ProxyHandler, build_opener

import local_upgrade as upgrade
import recovery_archive as archive

PHASE6 = "fd96599a4a752751f2a0dd14ce3102f459daf617"
PHASE1 = "0931c48290b070003a47ce9848238140ee643fd8"
ORIGINAL_SHA = "1be4fb5f39c97806ebb35a651b44b7a8c860f0e5ff666851a1084b1bdf58d85d"
CAPSULE_SHA = "df07e220b3e915f6b55c2bde333678aceb67a73aab7c5e0b303051010de59235"
WRAPPER = Path(__file__).with_name("phase065_acceptance_server.py").resolve()
RUNTIME = sys.executable
CAPSULE = Path.home() / "Musical-Tables-Private-Recovery/phase065-v1.mtbackup"
BLOCKED = ("/api/checkout", "/api/bookings", "/api/class-registration", "/api/stripe/webhook",
           "/admin/confirm", "/admin/calendar", "/admin/boards", "/admin/seasonal",
           "/admin/security", "/admin/backups", "/admin/forgot-password",
           "/admin/reset-password", "/admin/notifications/settings")


def require(condition, category):
    if not condition:
        raise upgrade.Failure(6, category)


def verify_preserved():
    require(archive.digest(upgrade.ACTIVE)["sha256"] == ORIGINAL_SHA, "original_checksum")
    require(archive.digest(CAPSULE)["sha256"] == CAPSULE_SHA, "capsule_checksum")


def verify_packages(source):
    details = upgrade.runtime_check(RUNTIME, source)
    total = 0
    for distribution in distributions():
        hashed = [entry for entry in (distribution.files or ()) if entry.hash]
        require(bool(hashed), "missing_package_record")
        for entry in hashed:
            with entry.locate().open("rb") as stream:
                actual = urlsafe_b64encode(file_digest(stream, entry.hash.mode).digest()).rstrip(b"=")
            require(actual.decode() == entry.hash.value, "package_record_mismatch")
            total += 1
    result = subprocess.run((RUNTIME, "-m", "pip", "check"), cwd=source,
                            env={"PATH": os.defpath, "PYTHONDONTWRITEBYTECODE": "1"},
                            capture_output=True, timeout=30)
    require(result.returncode == 0, "dependency_resolution")
    return details, total


def ensure_vacant(port):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", port))


def start(source, db, work, port):
    ensure_vacant(port)
    output = work / "server.log"
    with output.open("xb") as logs:
        child = subprocess.Popen((RUNTIME, str(WRAPPER), str(source), str(db)),
                                 cwd=source, env=upgrade.clean_env(work, db, port), stdin=subprocess.DEVNULL,
                                 stdout=logs, stderr=logs, start_new_session=True)
    return child, output


def stop(child):
    if child is None or child.poll() is not None:
        return
    child.terminate()
    try:
        child.wait(timeout=12)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait(timeout=5)


def await_ready(child, logs, source, db, work, port):
    origin = f"http://127.0.0.1:{port}"
    for _ in range(150):
        require(child.poll() is None, "server_exited")
        try:
            if upgrade.request(build_opener(ProxyHandler({})), origin, "/healthz") == (200, b'{"status": "ok"}'):
                break
        except (URLError, TimeoutError):
            pass
        time.sleep(.10)
    else:
        raise upgrade.Failure(5, "server_readiness_timeout")
    info = json.loads(logs.read_text().splitlines()[0])
    expected_version = upgrade.run(RUNTIME, source, upgrade.clean_env(work, db, port),
                                   "import observability; print(observability.source_version())")
    require(expected_version.returncode == 0 and info["source_fingerprint"] == expected_version.stdout.decode().strip()
            and info["pid"] == child.pid and info["database"] == str(db)
            and info["bind"] == ["127.0.0.1", port] and info["python"] == "3.14.10"
            and info["migration_count"] == 16 and info["business_write_guard"] and info["workers"] == []
            and not any(info[key] for key in ("external_smtp", "automatic_backups", "payment_credentials"))
            and info["environment"] == "development", "running_attestation")
    return origin, info


def verify_http(base, source, db, fixture=None):
    client = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))
    upgrade.smoke(base, db)
    for path in BLOCKED:
        require(upgrade.request(client, base, path, {"action": "verification"}) ==
                (423, b'{"error": "owner_acceptance_write_freeze"}'), "http_write_guard")
    for name in archive.assets(source):
        status, body = upgrade.request(client, base, "/" + name.removeprefix("public/"))
        require(status == 200 and sha256(body).hexdigest() == archive.digest(source / name)["sha256"], "served_media")
    if fixture is None:
        require(b'action="/admin/login"' in upgrade.request(client, base, "/admin/login?lang=en")[1], "login_form")
        return
    with closing(upgrade.readonly(db)) as conn:
        orders = [row[0] for row in conn.execute("SELECT id FROM orders")]
        documents = [tuple(row) for row in conn.execute("SELECT i.id,i.checksum FROM invoices i "
                     "JOIN invoice_documents d ON d.invoice_id=i.id")]
    for locale in ("hy", "en", "ru"):
        status, page = upgrade.request(client, base, f"/admin/login?lang={locale}", dict(zip(("email", "password"), fixture)))
        require(status == 200 and b"/admin/logout" in page, "fixture_admin_login")
        for path in upgrade.ADMIN:
            status, page = upgrade.request(client, base, f"/admin{path}?lang={locale}")
            marker = b'id="compact-offer"' if path == "/seasonal/new" else b"/admin/logout"
            require(status == 200 and marker in page, "admin_route_" + path.replace("/", "_"))
        for identifier in orders:
            status, page = upgrade.request(client, base, f"/admin/orders/{identifier}?lang={locale}")
            require(status == 200 and b"/admin/logout" in page, "existing_order")
        for identifier, checksum in documents:
            status, page = upgrade.request(client, base, f"/admin/invoices/{identifier}.pdf?lang={locale}")
            require(status == 200 and sha256(page).hexdigest() == checksum, "existing_invoice")
        status, page = upgrade.request(client, base, "/admin/confirm", {"action": "verification"})
        require(status == 423, "authenticated_write_guard")
    return {"admin_routes_per_locale": len(upgrade.ADMIN), "orders_per_locale": len(orders),
            "exact_pdfs_per_locale": len(documents), "locales": 3}


def cutover():
    os.umask(0o077)
    history = upgrade.private(upgrade.LOCAL / "history")
    change = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + "-" + secrets.token_hex(4)
    record = history / ("cutover-" + change + ".json")
    run = upgrade.private(upgrade.LOCAL / ("cutover-" + change))
    child = test_child = None
    evidence = {"status": "STARTED", "source": PHASE6, "rollback_substitute": PHASE1,
                "approval": "Owner approved substitute, temporary same-device custody, and frozen local cutover",
                "independent_offline_recovery": "PENDING", "owner_acceptance": "PENDING"}
    with upgrade.exclusive(upgrade.LOCAL):
        upgrade.preserve_run(record, evidence)
        try:
            ensure_vacant(8000)
            verify_preserved()
            require(upgrade.revision(upgrade.TARGET) == PHASE6 and upgrade.revision(upgrade.CANDIDATE) == PHASE1,
                    "release_ref")
            source, prior = run / "phase-6", run / "phase-1"
            upgrade.load_release(upgrade.TARGET, source)
            upgrade.load_release(upgrade.CANDIDATE, prior)
            versions, files = verify_packages(source)
            upgrade.media_check(source)
            original = upgrade.inspect_db(upgrade.ACTIVE)
            expected = [item.name for item in upgrade.database.migration_paths()]
            require(original["versions"] == expected[:13] and len(expected) == 16 and not original["external_smtp"],
                    "source_migration_or_smtp")
            baseline = run / "schema013-reference.sqlite3"
            upgrade.snapshot(upgrade.ACTIVE, baseline)
            require(upgrade.inspect_db(baseline) == original and upgrade.inspect_db(upgrade.ACTIVE) == original,
                    "latest_snapshot_parity")
            verify_preserved()
            target = run / "schema016.sqlite3"
            upgrade.snapshot(baseline, target)
            result = upgrade.run(RUNTIME, source, upgrade.clean_env(run, target),
                                 "import database; database.migrate(); assert database.ready()")
            require(result.returncode == 0, "migrations_014_to_016")
            upgrade.compare(original, target, expected)
            stamp = int(time.time())
            legacy = str(upgrade.ROOT / ".venv/bin/python")
            require(upgrade.balances(legacy, prior, run, baseline, stamp) ==
                    upgrade.balances(RUNTIME, source, run, target, stamp), "financial_balances")
            upgrade.verify_account_formats(RUNTIME, source, run, target)
            test = upgrade.private(run / "disposable-acceptance-test")
            cloned = test / "schema016.sqlite3"
            upgrade.snapshot(target, cloned)
            fixture = upgrade.fixture_user(RUNTIME, source, test, cloned)
            test_child, test_log = start(source, cloned, test, 18000)
            origin, _ = await_ready(test_child, test_log, source, cloned, test, 18000)
            smoke = verify_http(origin, source, cloned, fixture)
            stop(test_child)
            test_child = None
            child, logs = start(source, target, run, 8000)
            origin, attestation = await_ready(child, logs, source, target, run, 8000)
            verify_http(origin, source, target)
            upgrade.compare(original, target, expected)
            verify_preserved()
            evidence.update(status="PASS frozen local cutover", running=attestation,
                            runtime=versions, installed_record_files_verified=files,
                            smoke=smoke, db_integrity="PASS", financial_balance_parity="PASS",
                            checksums_preserved="PASS", latest_snapshot_parity="PASS",
                            original_db_sha256=ORIGINAL_SHA, capsule_sha256=CAPSULE_SHA,
                            migrations_applied=expected[13:], source_migrations=original["versions"],
                            write_freeze="PASS HTTP and SQLite guards", url=origin,
                            live_owner_login="NOT VERIFIED", fixture_login="PASS")
            upgrade.preserve_run(record, evidence)
            print(json.dumps({"history": str(record), "status": evidence["status"], "running": attestation,
                              "smoke": smoke, "record_files": files}))
        except BaseException as error:
            stop(child)
            stop(test_child)
            category = error.category if isinstance(error, upgrade.Failure) else type(error).__name__
            upgrade.preserve_run(record, {**evidence, "status": "FAIL", "category": category})
            print(json.dumps({"status": "FAIL", "history": str(record), "category": category}))
            raise SystemExit(1) from None


if __name__ == "__main__":
    cutover()

"""Read-only preflight and disposable SQLite rehearsal for the port 8000 development site."""
import argparse
from contextlib import closing, contextmanager
import fcntl
from hashlib import sha256
from http.cookiejar import CookieJar
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, Request, build_opener
import secrets

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import database
import recovery_archive as archive
from staging_migrate import manifest, sqlite_schema
from verify import locked_versions

ACTIVE = ROOT / "var" / "musical-tables.sqlite3"
TARGET = "phase-6"
CANDIDATE = "phase-1"
LOCAL = ROOT / "var" / "phase065"
ORIGINAL = {
    "booking_retries": {"browser_hash": None, "attempt": None, "expires": None, "active": None},
    "administrator_sessions": {"session_ref": None, "issued_at": None, "last_seen": None,
                               "authenticated_at": None, "remembered": 0},
}
ADDITIONS = {"administrator_mfa", "administrator_mfa_pending", "administrator_recovery_codes",
             "administrator_security_events"}
PUBLIC = ("", "catering", "catering/build-your-menu", "signature-boards", "seasonal", "weddings", "classes",
          "classes/los-angeles", "classes/yerevan", "shop", "cart", "checkout")
ADMIN = ("", "/orders", "/calendar", "/classes", "/business", "/analytics", "/customers", "/payments",
         "/payments/reconciliation", "/payments/overview", "/invoices", "/notifications", "/notifications/mailbox",
         "/notifications/settings", "/boards", "/seasonal", "/seasonal/new", "/homepage", "/accounts",
         "/security", "/system-health", "/system-logs", "/backups")
LEGACY_ADMIN = tuple(path for path in ADMIN if path not in ("/security", "/system-health", "/system-logs", "/backups"))
DISABLE_WORKERS = """
import runpy
from threading import Event, Thread
import invoices, notifications
def idle():
    handle = Thread(target=lambda: None)
    handle.start()
    return Event(), handle
invoices.start_worker = idle
notifications.start_worker = idle
runpy.run_path('server.py', run_name='__main__')
"""


class Failure(Exception):
    def __init__(self, code, category):
        self.code, self.category = code, category


def private(path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_symlink() or not path.is_dir() or path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o077:
        raise Failure(2, "private_directory")
    return path


def git(*args):
    return subprocess.check_output(("git", "-C", str(ROOT), *args), stderr=subprocess.DEVNULL)


def revision(ref):
    return git("rev-parse", "--verify", f"{ref}^{{commit}}").decode().strip()


def load_release(ref, folder):
    folder.mkdir(mode=0o700)
    with tempfile.TemporaryFile() as file:
        subprocess.run(("git", "-C", str(ROOT), "archive", revision(ref)), stdout=file, check=True)
        file.seek(0)
        with tarfile.open(fileobj=file) as release:
            release.extractall(folder, filter="data")
    return revision(ref)


def readonly(path):
    if not path.is_file():
        raise Failure(2, "source_unavailable")
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
    connection.row_factory = sqlite3.Row
    return connection


def inspect_db(path, projection=None):
    with closing(readonly(path)) as db:
        db.execute("BEGIN")
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or db.execute("PRAGMA foreign_key_check").fetchone():
            raise Failure(2, "database_integrity")
        versions = [row[0] for row in db.execute("SELECT version FROM schema_migrations ORDER BY version")]
        schema = {name: info[0] for name, info in sqlite_schema(db).items() if name != "schema_migrations"}
        facts = manifest(db, projection or schema)
        enabled, approval = db.execute("SELECT enabled,approval FROM local_smtp_settings WHERE id=1").fetchone()
    return {"versions": versions, "schema": schema, "facts": facts, "external_smtp": bool(enabled or approval)}


def snapshot(source, destination):
    if destination.exists() or destination.resolve() == ACTIVE.resolve():
        raise Failure(2, "unsafe_destination")
    limit = time.monotonic()+30

    def progress(*_):
        if time.monotonic() > limit:
            raise Failure(3, "snapshot_timeout")

    with closing(readonly(source)) as src, closing(sqlite3.connect(destination)) as dst:
        src.backup(dst, pages=256, sleep=.05, progress=progress)
    destination.chmod(0o600)


def compare(prior, destination, expected_versions):
    after = inspect_db(destination, prior["schema"])
    if after["facts"] != prior["facts"] or after["external_smtp"] != prior["external_smtp"]:
        raise Failure(6, "business_integrity")
    if after["versions"] != expected_versions or set(after["schema"]) - set(prior["schema"]) != ADDITIONS:
        raise Failure(6, "unexpected_schema")
    with closing(readonly(destination)) as db:
        for table, columns in ORIGINAL.items():
            actual = after["schema"][table][len(prior["schema"][table]):]
            if tuple(columns) != actual:
                raise Failure(6, "unexpected_columns")
            for column, value in columns.items():
                if db.execute(f'SELECT 1 FROM "{table}" WHERE "{column}" IS NOT ? LIMIT 1', (value,)).fetchone():
                    raise Failure(6, "migration_defaults")
        if any(db.execute(f'SELECT 1 FROM "{table}" LIMIT 1').fetchone() for table in ADDITIONS):
            raise Failure(6, "unexpected_business_rows")
    return after


def clean_env(work, db, port=None):
    sandbox = work / "runtime"
    sandbox.mkdir(mode=0o700, exist_ok=True)
    return {"PATH": os.defpath, "APP_ENV": "development", "SQLITE_PATH": str(db), "PYTHONNOUSERSITE": "1",
            "PYTHONDONTWRITEBYTECODE": "1", "CUSTOMER_MAIL_WORKER": "0",
            "SYSTEM_OBSERVABILITY_DIR": str(sandbox), "BACKUP_DIR": str(sandbox / "backup"),
            "PORT": str(port or 18000), "PUBLIC_URL": f"http://127.0.0.1:{port or 18000}"}


def run(runtime, source, env, code):
    return subprocess.run((runtime, "-c", code), cwd=source, env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=60)


def runtime_check(runtime, source):
    program = """import importlib.metadata as m, json, sqlite3, sys
print(json.dumps([list(sys.version_info[:3]), sqlite3.sqlite_version, {p.metadata['Name'].lower(): p.version for p in m.distributions()}]))
"""
    result = subprocess.run((runtime, "-I", "-c", program), cwd=source, check=True, capture_output=True,
                            timeout=5, env={"PATH": os.defpath})
    version, sqlite, packages = json.loads(result.stdout)
    expected = list(map(int, (source / ".python-version").read_text().strip().split(".")))
    if version != expected or tuple(map(int, sqlite.split("."))) < (3, 50, 4):
        raise Failure(2, "runtime")
    if packages != locked_versions():
        raise Failure(2, "dependencies")
    return {"python": ".".join(map(str, version)), "sqlite": sqlite, "packages": packages}


def port_number():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def request(opener, base, path, fields=None):
    data = urlencode(fields).encode() if fields is not None else None
    try:
        response = opener.open(Request(base + path, data, {"Origin": base}), timeout=3)
    except HTTPError as error:
        response = error
    with response:
        return response.status, response.read()


@contextmanager
def launch(runtime, source, work, target, *, port=None, code=DISABLE_WORKERS, candidate=False):
    port = port or port_number()
    if port == 8000:
        raise Failure(2, "active_port")
    base = f"http://127.0.0.1:{port}"
    with socket.socket() as check:
        try:
            check.bind(("127.0.0.1", port))
        except OSError as error:
            raise Failure(2, "port_occupied") from error
    proc = subprocess.Popen((runtime, "-c", code), cwd=source, env=clean_env(work, target, port),
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(200):
            if proc.poll() is not None:
                raise Failure(5, "startup")
            try:
                status, body = request(build_opener(), base, "/robots.txt" if candidate else "/healthz")
                if status == 200 and (candidate or json.loads(body) == {"status": "ok"}):
                    break
            except (URLError, ValueError, TimeoutError):
                pass
            time.sleep(.05)
        else:
            raise Failure(5, "health_timeout")
        yield base
    finally:
        if proc.poll() is None:
            proc.send_signal(2)  # The application's normal Ctrl-C path joins its workers.
            try:
                proc.wait(timeout=12)
            except subprocess.TimeoutExpired:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()


def require_free(path, needed):
    if shutil.disk_usage(path).free < needed:
        raise Failure(2, "disk_space")


def media_check(source):
    for name in archive.assets(ROOT):
        candidate = source / name
        if not candidate.is_file() or archive.digest(ROOT / name) != archive.digest(candidate):
            raise Failure(2, "required_media")


def smoke(base, target, user=None, password=None, candidate=False, admin_paths=None):
    opener = build_opener(HTTPCookieProcessor(CookieJar()))
    for lang in ("hy", "en", "ru"):
        for path in PUBLIC:
            status, page = request(opener, base, f"/{lang}/{path}")
            if status != 200 or f'lang="{lang}"'.encode() not in page:
                raise Failure(6, "public_smoke")
    for endpoint in ("/api/boards", "/api/seasonal", "/api/payment-settings"):
        status, _ = request(opener, base, endpoint)
        if status != 200:
            raise Failure(6, "catalog_smoke")
    if not candidate:
        code, readiness = request(opener, base, "/readyz")
        if code != 200 or json.loads(readiness)["status"] not in ("ready", "degraded"):
            raise Failure(6, "readiness")
    if not user:
        return
    with closing(readonly(target)) as db:
        order = db.execute("SELECT id FROM orders LIMIT 1").fetchone()
        pdf = db.execute("SELECT invoice_documents.invoice_id, invoices.checksum FROM invoice_documents "
                         "JOIN invoices ON invoices.id=invoice_documents.invoice_id LIMIT 1").fetchone()
    for lang in ("hy", "en", "ru"):
        status, page = request(opener, base, f"/admin/login?lang={lang}", {"email":user,"password":password})
        if status != 200 or b"/admin/logout" not in page:
            raise Failure(6, "administrator_login")
        pages = admin_paths or (("", "/orders", "/invoices") if candidate else ADMIN)
        for suffix in pages:
            status, page = request(opener, base, f"/admin{suffix}?lang={lang}")
            marker = b'id="compact-offer"' if suffix == "/seasonal/new" else b"/admin/logout"
            if status != 200 or marker not in page:
                raise Failure(6, "admin_route_" + suffix.replace("/", "_"))
        if order and request(opener, base, "/admin/orders/" + order[0])[0] != 200:
            raise Failure(6, "existing_order")
        if pdf:
            status, raw = request(opener, base, "/admin/invoices/" + pdf[0] + ".pdf")
            if status != 200 or sha256(raw).hexdigest() != pdf[1]:
                raise Failure(6, "existing_invoice")
    if not candidate:
        prepare = Request(base + "/api/checkout", b'{"action":"prepare"}',
                          {"Origin":base, "Content-Type":"application/json"})
        with opener.open(prepare, timeout=3) as result:
            if result.status != 200 or not json.load(result).get("attempt"):
                raise Failure(6, "checkout_prepare")
    return {"admin_routes_per_locale": len(pages), "locales": 3,
            "existing_order": bool(order), "existing_pdf": bool(pdf)}


def assert_rejected(label, expected, operation):
    try:
        operation()
    except Failure as error:
        if error.category == expected:
            return label
        raise
    raise Failure(6, "undetected_" + label)


def exclusive(folder):
    handle = os.open(folder / "deployment.lock", os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as error:
        os.close(handle)
        raise Failure(2, "deployment_locked") from error
    return os.fdopen(handle)


def preflight():
    current = inspect_db(ACTIVE)
    versions = [path.name for path in database.migration_paths()]
    if current["versions"] != versions[:len(current["versions"])] or current["external_smtp"]:
        raise Failure(2, "migration_prefix_or_smtp")
    return {"profile": "local-development-read-only", "target": revision(TARGET), "head": revision("HEAD"),
            "current_db": "SQLite", "applied": current["versions"], "pending": versions[len(current["versions"]):],
            "sqlite_bytes": ACTIVE.stat().st_size, "sqlite_mode": oct(ACTIVE.stat().st_mode & 0o777),
            "external_smtp": False, "media_count": len(archive.assets(ROOT)), "owner_approval": "required",
            "exact_rollback_provenance": "blocked", "live_apply": "blocked"}


def preserve_run(path, payload):
    import observability
    observability.atomic_json(path, payload, durable=True)
    archive.fsync_directory(path.parent)


def vault(folder, before_path, candidate):
    # This lease-scoped key is never persisted. This encrypted copy is verified during one rehearsal.
    key = secrets.token_bytes(32)
    plain, sealed, opened = (folder / name for name in ("snapshot.tar", "snapshot.sealed", "verified.tar"))
    metadata = folder / "capsule.json"
    metadata.write_text(json.dumps({"candidate_commit":revision(CANDIDATE), "exact_source":"unverified",
                                    "source_migrations":inspect_db(before_path)["versions"],
                                    "startup":{"entry":"server.py","environment":"development","listen":"loopback"},
                                    "target_lock_hashes": {file.name:archive.digest(file)["sha256"]
                                                           for file in (ROOT / "locks").glob("*.txt")}}, sort_keys=True))
    inputs = {"snapshot.sqlite3":before_path, "capsule.json":metadata,
              **{name:ROOT/name for name in archive.assets(ROOT)},
              **{f"candidate/{path.relative_to(candidate)}":path for path in candidate.rglob("*") if path.is_file()}}
    hashes = {name:archive.digest(path) for name, path in inputs.items()}
    with tarfile.open(plain, "x") as bundle:
        for name, path in sorted(inputs.items()):
            bundle.add(path, arcname=name, recursive=False)
    archive.transform(plain, sealed, key)
    plain.unlink()
    archive.transform(sealed, opened, key, decrypt=True)
    restored = folder / "verified"
    restored.mkdir(mode=0o700)
    with tarfile.open(opened) as bundle:
        bundle.extractall(restored, filter="data")
    opened.unlink()
    if any(archive.digest(restored/name) != value for name, value in hashes.items()):
        raise Failure(3, "snapshot_authentication")
    return sealed, key, restored / "snapshot.sqlite3"


def verify_account_formats(runtime, source, work, path):
    code = """
import argon2, database, json
with database.transaction() as db:
    rows = list(db.execute('SELECT password_hash FROM administrator_accounts'))
    assert rows
    for row in rows:
        assert argon2.extract_parameters(row['password_hash']).hash_len > 0
print(len(rows))
"""
    checked = run(runtime, source, clean_env(work, path), code)
    if checked.returncode:
        raise Failure(6, "administrator_hash_format")
    return int(checked.stdout)


def balances(runtime, source, work, path, instant):
    program = f"""
import database, json, reconciliation
from collections import defaultdict
fields = ('total', 'deposit', 'net_deposit', 'received', 'refunds', 'outstanding')
groups = defaultdict(lambda: {{key:0 for key in fields}})
with database.transaction() as db:
    for order in db.execute('SELECT * FROM orders'):
        values = reconciliation.finances(db, order, {instant})
        for key in fields:
            groups[order['currency']][key] += values[key]
print(json.dumps(groups))
"""
    result = run(runtime, source, clean_env(work, path), program)
    if result.returncode:
        raise Failure(6, "financial_projection")
    return json.loads(result.stdout)


def fixture_user(runtime, source, work, target):
    handle = secrets.token_hex(6) + "@example.test"
    password = secrets.token_urlsafe(24)
    code = """
import admin_auth, database, json, secrets, sys
email, password = json.load(sys.stdin)
with database.transaction(write=True) as db:
    db.execute('INSERT INTO administrator_accounts VALUES (?,?,?,?,?,?)',
               (secrets.token_hex(16),email,admin_auth.hash_password(password),'super_admin',1,admin_auth.clock()))
"""
    result = subprocess.run((runtime, "-c", code), cwd=source, env=clean_env(work, target),
                            input=json.dumps((handle, password)).encode(), stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, timeout=10)
    if result.returncode:
        raise Failure(6, "fixture_access")
    return handle, password


def failure_drills(runtime, source, work, locked_source, prior, sealed, key):
    found = []
    interrupted = work / "interrupted.sqlite3"
    snapshot(locked_source, interrupted)
    migration_failure = """
import database, os
execute = database.Database.execute
def break_before_commit(db, query, args=()):
    answer = execute(db, query, args)
    if query.startswith("INSERT INTO schema_migrations") and args and args[0].startswith("014_"):
        os._exit(42)
    return answer
database.Database.execute = break_before_commit
database.migrate()
"""
    result = run(runtime, source, clean_env(work, interrupted), migration_failure)
    if result.returncode != 42 or inspect_db(interrupted) != prior:
        raise Failure(6, "migration_interruption_undetected")
    found.append("interrupted_migration")

    read_only = work / "permission.sqlite3"
    snapshot(locked_source, read_only)
    read_only.chmod(0o400)
    if run(runtime, source, clean_env(work, read_only), "import database; database.migrate()").returncode == 0:
        raise Failure(6, "permission_undetected")
    found.append("database_permission")

    if subprocess.run((runtime, "-S", "-c", "import argon2"), cwd=source, env=clean_env(work, locked_source),
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
        raise Failure(6, "dependency_undetected")
    found.append("missing_dependency")

    old_runtime = str(ROOT / ".venv" / "bin" / "python")
    found.append(assert_rejected("incorrect_runtime", "runtime", lambda: runtime_check(old_runtime, source)))
    needed = shutil.disk_usage(work).free + 1
    found.append(assert_rejected("insufficient_disk", "disk_space", lambda: require_free(work, needed)))

    image = source / archive.assets(ROOT)[0]
    moved = image.with_suffix(".isolated-missing")
    image.rename(moved)
    try:
        found.append(assert_rejected("missing_media", "required_media", lambda: media_check(source)))
    finally:
        moved.rename(image)

    altered = work / "altered.sealed"
    shutil.copyfile(sealed, altered)
    with altered.open("r+b") as stream:
        stream.seek(96)
        value = stream.read(1)
        stream.seek(96)
        stream.write(bytes((value[0] ^ 1,)))
    for name, file, credential in (("corrupted_backup", altered, key), ("incorrect_key", sealed, secrets.token_bytes(32))):
        try:
            archive.transform(file, work / (name + ".tar"), credential, decrypt=True)
        except archive.RecoveryError as error:
            if str(error) != "integrity":
                raise
            found.append(name)
        else:
            raise Failure(6, "undetected_" + name)

    target = work / "faults.sqlite3"
    snapshot(locked_source, target)

    def start(**kwargs):
        with launch(runtime, source, work, target, **kwargs):
            pass

    found.append(assert_rejected("startup_failure", "startup", lambda: start(code="raise RuntimeError")))
    broken = DISABLE_WORKERS.replace("invoices.start_worker = idle", "invoices.start_worker = lambda: 1/0")
    found.append(assert_rejected("worker_startup_failure", "startup", lambda: start(code=broken)))
    with socket.socket() as occupied:
        occupied.bind(("127.0.0.1", 0))
        occupied.listen()
        found.append(assert_rejected("port_occupied", "port_occupied", lambda: start(port=occupied.getsockname()[1])))

    lock_dir = private(work / "concurrency")
    with exclusive(lock_dir):
        found.append(assert_rejected("concurrent_deployment", "deployment_locked", lambda: exclusive(lock_dir)))
    partial = work / "interrupted.json"
    crash = ('import os,sys; from pathlib import Path; sys.path.insert(0,sys.argv[2]); '
             'from local_upgrade import preserve_run; preserve_run(Path(sys.argv[1]), {"status":"started"}); os._exit(44)')
    exited = subprocess.run((runtime, "-c", crash, partial, ROOT / "tools"), cwd=source, env=clean_env(work, target))
    if exited.returncode != 44 or json.loads(partial.read_text()) != {"status":"started"}:
        raise Failure(6, "deployment_interruption_undetected")
    found.append("interrupted_deployment")

    with launch(runtime, source, work, target) as base:
        status, _ = request(build_opener(), base, "/upgrade-assertion-must-fail")
        if status == 200:
            raise Failure(6, "health_failure_undetected")
    found.append("failed_post_start_verification")
    return found, interrupted, target


def rehearse(runtime):
    folder = private(LOCAL)
    history = private(folder / "history")
    with exclusive(folder), tempfile.TemporaryDirectory(dir=folder, prefix="isolated-") as scratch:
        work = Path(scratch)
        record = history / (secrets.token_hex(16) + ".json")
        started = time.monotonic()
        preserve_run(record, {"status":"started", "profile":"local-development", "target":revision(TARGET)})
        try:
            return rehearse_work(runtime, work, record, started)
        except Exception as error:
            name = error.category if isinstance(error, Failure) else type(error).__name__
            preserve_run(record, {"status":"failed", "category":name, "target":revision(TARGET)})
            raise


def rehearse_work(runtime, work, record, started):
    source = work / "target"
    release = load_release(TARGET, source)
    runtime_data = runtime_check(runtime, source)
    media_check(source)
    require_free(work, max(512*1048576, 10*ACTIVE.stat().st_size))
    baseline = inspect_db(ACTIVE)
    path = work / "baseline.sqlite3"
    snapshot(ACTIVE, path)
    if inspect_db(path) != baseline:
        raise Failure(3, "concurrent_live_change")
    candidate = work / "candidate"
    load_release(CANDIDATE, candidate)
    sealed, key, checked = vault(work, path, candidate)
    if inspect_db(checked) != baseline:
        raise Failure(3, "recovery_parity")
    expected = [x.name for x in database.migration_paths()]
    new_db = work / "upgrade.sqlite3"
    snapshot(checked, new_db)
    start_migration = time.monotonic()
    if run(runtime, source, clean_env(work, new_db), "import database; database.migrate()").returncode:
        raise Failure(4, "migration")
    migration_ms = round((time.monotonic()-start_migration)*1000)
    compare(baseline, new_db, expected)

    fresh = work / "fresh.sqlite3"
    if run(runtime, source, clean_env(work, fresh), "import database; database.migrate()").returncode:
        raise Failure(4, "fresh_initialization")
    if inspect_db(fresh)["versions"] != expected:
        raise Failure(4, "fresh_history")
    formats = verify_account_formats(runtime, source, work, new_db)
    start_http = time.monotonic()
    for _ in range(2):
        with launch(runtime, source, work, new_db) as base:
            smoke(base, new_db)
        compare(baseline, new_db, expected)
    http_ms = round((time.monotonic()-start_http)*1000)
    ui_db = work / "access.sqlite3"
    snapshot(new_db, ui_db)
    account, password = fixture_user(runtime, source, work, ui_db)
    with launch(runtime, source, work, ui_db) as base:
        acceptance = smoke(base, ui_db, account, password)

    failures, interrupted, migrated = failure_drills(runtime, source, work, checked, baseline, sealed, key)
    if inspect_db(interrupted) != baseline:
        raise Failure(6, "premigration_state")
    compare(baseline, migrated, expected)
    rollback_started = time.monotonic()
    candidate_info = {"source":revision(CANDIDATE), "outcome":"PASS candidate compatibility",
                      "exact_previous_source": "BLOCKED"}
    candidate = checked.parent / "candidate"
    old_runtime = str(ROOT / ".venv" / "bin" / "python")
    for label in ("pre", "post"):
        destination = work / (label + "-candidate.sqlite3")
        snapshot(checked, destination)
        with launch(old_runtime, candidate, work, destination, candidate=True) as base:
            smoke(base, destination, candidate=True)
        if inspect_db(destination) != baseline:
            raise Failure(6, "candidate_state")
    candidate_info["duration_ms_both_scenarios"] = round((time.monotonic()-rollback_started)*1000)
    candidate_ui = work / "candidate-ui.sqlite3"
    snapshot(checked, candidate_ui)
    old_user, old_password = fixture_user(old_runtime, candidate, work, candidate_ui)
    with launch(old_runtime, candidate, work, candidate_ui, candidate=True) as base:
        candidate_info["access"] = smoke(base, candidate_ui, old_user, old_password, candidate=True, admin_paths=LEGACY_ADMIN)
    stamp = int(time.time())
    old_amounts = balances(old_runtime, candidate, work, checked, stamp)
    if balances(runtime, source, work, new_db, stamp) != old_amounts:
        raise Failure(6, "financial_projection")
    if inspect_db(ACTIVE) != baseline:
        raise Failure(6, "live_changed_during_rehearsal")

    evidence = {"status":"PASS isolated rehearsal only", "target":release, "candidate":candidate_info,
                "runtime": runtime_data, "existing_hash_formats":formats, "actual_data_integrity":"PASS",
                "recovery_capsule":"PASS ephemeral authenticated snapshot, key discarded",
                "invariant_tables":len(baseline["facts"]["tables"]),
                "row_counts":{name:values[0] for name, values in baseline["facts"]["tables"].items()},
                "financial":baseline["facts"]["financial"], "balances":old_amounts,
                "isolated_http":acceptance, "failures_detected":failures,
                "timing_ms":{"migration":migration_ms,"two_startups_smoke_shutdowns":http_ms,
                             "total":round((time.monotonic()-started)*1000)},
                "owner_approval":"required", "live_apply":"blocked"}
    preserve_run(record, evidence)
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("preflight", "dry-run"))
    parser.add_argument("--profile", required=True, choices=("local-development",))
    parser.add_argument("--runtime", type=Path)
    args = parser.parse_args()
    try:
        answer = preflight()
        if args.action == "dry-run":
            if not args.runtime or not args.runtime.is_absolute():
                raise Failure(2, "specify_isolated_runtime")
            answer.update(rehearse(args.runtime))
        print(json.dumps(answer, indent=2, sort_keys=True))
    except Failure as error:
        print(json.dumps({"result":"FAIL", "category":error.category, "code":error.code}))
        raise SystemExit(error.code)
    except Exception as error:
        print(json.dumps({"result":"FAIL", "category":type(error).__name__, "code":7}))
        raise SystemExit(7)


if __name__ == "__main__":
    main()

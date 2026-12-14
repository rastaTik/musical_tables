"""Local, allowlisted technical telemetry, independent of business audit data."""
from collections import deque
from hashlib import sha256
import json
import logging
import math
import os
from pathlib import Path
import re
import resource
import secrets
import shutil
import sqlite3
import stat
import sys
from threading import Lock, Thread
import time
from urllib.parse import urlsplit

from business import APP_ENV, DEVELOPMENT, ROOT, STAGING
import database

SLOTS = ("web", "invoice", "notification", "supervisor", "backup")
COMPONENTS = (*SLOTS, "monitor")
LEVELS = ("info", "warning", "error")
EVENTS = ("request", "worker_started", "worker_stopped", "job_ready", "job_failed", "job_retry",
          "job_uncertain", "worker_failure", "alert_open", "alert_clear", "component_started", "component_exited")
BACKUP_ALERTS = ("backup_failed", "backup_missed", "backup_stale", "backup_integrity", "backup_restore", "backup_storage")
ALERTS = ("database_unavailable", "invoice_worker", "email_worker", "invoice_age", "email_age",
          "invoice_failure", "email_uncertain", "low_disk", "http_errors", "expired_lease", "backup_worker", *BACKUP_ALERTS)
ERRORS = ("client", "server", "database", "transport", "unexpected")
WORKERS = ("invoice", "notification", "backup")
STATIC = frozenset(("/", "/healthz", "/readyz", "/robots.txt", "/api/bookings", "/api/checkout",
                    "/api/availability", "/api/boards", "/api/seasonal", "/api/payment-settings",
                    "/api/stripe/webhook", "/admin", "/admin/login", "/admin/logout", "/admin/forgot-password",
                    "/admin/reset-password", "/admin/security", "/admin/security/qr", "/admin/system-health",
                    "/admin/system-logs", "/admin/accounts", "/admin/orders", "/admin/calendar",
                    "/admin/customers", "/admin/payments", "/admin/invoices", "/admin/notifications", "/admin/backups"))
ROUTES = tuple((re.compile(pattern), label) for pattern, label in (
    (r"/(?:hy|en|ru)/order/[^/]+/invoices/[^/]+", "/:locale/order/:token/invoices/:id"),
    (r"/(?:hy|en|ru)/order/[^/]+/sync", "/:locale/order/:token/sync"),
    (r"/(?:hy|en|ru)/(?:order|pay)/[^/]+", "/:locale/private/:token"),
    (r"/api/boards/orders/[^/]+", "/api/boards/orders/:token"),
    (r"/admin/(orders|notifications|invoices|customers|accounts)/[^/]+(?:/[^/]+)?", "/admin/:section/:id"),
    (r"/admin/business/export/[^/]+", "/admin/business/export/:kind"),
    (r"/admin(?:/[^/]+){1,4}", "/admin/:action"),
    (r"/(?:hy|en|ru)(?:/.*)?", "/:locale/:page"),
    (r"/[a-z0-9_-]+\.(css|js|jpg|png)", "/:asset"),
))
SAFE_ROUTES = STATIC | {label for _, label in ROUTES} | {"/:unknown"}
ID = re.compile(r"[0-9a-f]{32}")
ACTIVE = None


def route_template(target):
    try:
        path = urlsplit(target).path
    except ValueError:
        return "/:unknown"
    if path in STATIC:
        return path
    return next((label for pattern, label in ROUTES if pattern.fullmatch(path)), "/:unknown")


def error_category(error):
    if isinstance(error, sqlite3.Error) or type(error).__module__.startswith("psycopg"):
        return "database"
    return "transport" if isinstance(error, (TimeoutError, ConnectionError)) else "unexpected"


def bounded(name, default, lower, upper):
    return min(upper, max(lower, int(os.getenv(name, str(default)))))


def database_scope():
    location = database.DATABASE_URL or str(Path(database.DB_PATH).resolve())
    return sha256(location.encode()).hexdigest()[:16]


def root_directory():
    override = os.getenv("SYSTEM_OBSERVABILITY_DIR")
    path = Path(override) if override else ROOT / "var" / "observability" / database_scope()
    if not path.is_absolute():
        raise ValueError("SYSTEM_OBSERVABILITY_DIR must be absolute.")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("Use an owner-only observability directory.")
    return path


def source_version():
    digest = sha256()
    files = [*ROOT.glob("*.py"), *database.migration_paths(),
             *(p for p in (ROOT / "public").iterdir() if p.suffix in (".js", ".css", ".html"))]
    for path in sorted(files):
        digest.update(path.relative_to(ROOT).as_posix().encode() + b"\0")
        digest.update(sha256(path.read_bytes()).digest())
    return digest.hexdigest()[:12]


def safe_record(row):
    if row.get("component") not in COMPONENTS or row.get("severity") not in LEVELS or row.get("event") not in EVENTS:
        return None
    timestamp = row.get("timestamp")
    if type(timestamp) is not int or not 0 < timestamp < 253402300799:
        return None
    record = {key: row[key] for key in ("timestamp", "component", "severity", "event")}
    checks = {
        "request_id": lambda value: isinstance(value, str) and ID.fullmatch(value),
        "job_id": lambda value: isinstance(value, str) and ID.fullmatch(value),
        "route": lambda value: isinstance(value, str) and value in SAFE_ROUTES,
        "status": lambda value: type(value) is int and 100 <= value <= 599,
        "duration_ms": lambda value: type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 86400000,
        "error": lambda value: value in ERRORS,
        "alert": lambda value: value in ALERTS,
    }
    for key, validate in checks.items():
        value = row.get(key)
        if validate(value):
            record[key] = value
    return record


class LogBook:
    def __init__(self, directory, slot, size=512*1024, copies=4, days=14):
        if slot not in SLOTS or size < 1024 or not 1 <= copies <= 10 or days < 1:
            raise ValueError("Invalid technical log configuration.")
        self.directory, self.slot, self.size, self.copies, self.days = directory, slot, size, copies, days
        self.lock, self.last_prune = Lock(), 0

    def path(self, slot, generation=0):
        return self.directory / (slot + ".jsonl" + (f".{generation}" if generation else ""))

    def emit(self, component, severity, event, **fields):
        row = safe_record(dict(fields, timestamp=int(time.time()), component=component, severity=severity, event=event))
        if not row:
            return
        line = json.dumps(row, separators=(",", ":")).encode() + b"\n"
        try:
            with self.lock:
                now = row["timestamp"]
                if now - self.last_prune >= 1800:
                    for g in range(11):
                        path = self.path(self.slot, g)
                        if path.is_file() and (g > self.copies or path.stat().st_mtime < now - self.days * 86400):
                            path.unlink()
                    self.last_prune = now
                current = self.path(self.slot)
                if current.exists() and current.stat().st_size + len(line) > self.size:
                    for generation in range(self.copies, 0, -1):
                        older = self.path(self.slot, generation - 1)
                        if older.exists():
                            older.replace(self.path(self.slot, generation))
                flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW
                with os.fdopen(os.open(current, flags, 0o600), "ab") as stream:
                    stream.write(line)
        except OSError:
            # Monitoring storage failure must never turn a committed checkout into a failed response.
            return

    def search(self, *, severity="", component="", request_id="", since=None, before=None, page=1, count=25):
        cutoff = max(since or 0, int(time.time()) - self.days*86400)
        rows = []
        for slot in SLOTS:
            for generation in range(self.copies + 1):
                try:
                    with self.path(slot, generation).open("rb") as stream:
                        for line in stream:
                            try:
                                raw = json.loads(line)
                                row = safe_record(raw) if isinstance(raw, dict) else None
                            except (ValueError, TypeError):
                                continue
                            if (row and cutoff <= row["timestamp"] and (not before or row["timestamp"] < before)
                                    and (not severity or severity == row["severity"])
                                    and (not component or component == row["component"])
                                    and (not request_id or request_id == row.get("request_id"))):
                                rows.append(row)
                except OSError:
                    continue
        # Within an individual stream, generation zero is newest and lines are append ordered.
        rows.sort(key=lambda row: -row["timestamp"])
        start = (page-1)*count
        return rows[start:start+count], max(1, math.ceil(len(rows)/count))


def atomic_json(path, payload, *, durable=False):
    temp = path.with_name(path.name + "." + secrets.token_hex(8))
    try:
        with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as stream:
            json.dump(payload, stream)
            if durable:
                stream.flush()
                os.fsync(stream.fileno())
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def read_marker(path):
    try:
        value = json.loads(path.read_bytes())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def staging_recovery_verified(action, timestamp, digest):
    try:
        atomic_json(root_directory() / f"staging-{action}.json",
                    {"scope": database_scope(), "timestamp": timestamp, "digest": digest})
    except (OSError, ValueError):
        pass


def scoped_marker(path):
    marker = read_marker(path)
    return marker if marker.get("scope") == database_scope() else {}


def current_migration(db):
    return max(database.migration_versions(db), default=None)


def worker_status(directory, name, enabled, now, *, timeout=30, grace=True):
    if enabled is False:
        return {"state": "disabled", "running": None, "heartbeat": None}
    if enabled is None:
        return {"state": "unknown", "running": None, "heartbeat": None}
    mark = scoped_marker(directory / (name + ".heartbeat.json"))
    heartbeat = mark.get("timestamp")
    if type(heartbeat) is not int or heartbeat > now:
        return {"state": "unknown" if grace else "failed", "running": None, "heartbeat": None}
    fresh = now - heartbeat <= timeout
    running = mark.get("running") is True and fresh
    return {"state": "healthy" if running else "failed", "running": running, "heartbeat": heartbeat}


def queue_summary(db, component, now):
    invoice = component == "invoice"
    table, pending, success, scope = (
        ("invoices", "'queued','rendering'", "generated", "") if invoice
        else ("notification_jobs", "'pending','retry','processing'", "sent", " WHERE delivery_scope=?")
    )
    restriction = " WHERE delivery_scope=?" if scope else ""
    extra = " AND delivery_scope=?" if scope else ""
    expected_scope = "development" if DEVELOPMENT else "production"
    row = db.execute(
        f"SELECT COUNT(CASE WHEN status IN ({pending}) THEN 1 END) AS pending, "
        f"MIN(CASE WHEN status IN ({pending}) THEN created END) AS oldest, "
        "COUNT(CASE WHEN status='failed' THEN 1 END) AS failed, "
        "COUNT(CASE WHEN status='retry' THEN 1 END) AS retry, "
        "COUNT(CASE WHEN status='uncertain' THEN 1 END) AS uncertain, "
        "COUNT(CASE WHEN status IN ('rendering','processing') AND lease_until<=? THEN 1 END) AS leases, "
        f"(SELECT MAX({success}) FROM {table}{restriction}) AS success FROM {table} "
        f"WHERE status IN ({pending},'failed','uncertain'){extra}",
        (now,) if invoice else (now, expected_scope, expected_scope)).fetchone()
    result = dict(row)
    result["age"] = max(0, now - row["oldest"]) if row["oldest"] is not None else None
    return result


class Monitor:
    def __init__(self, directory, slot="web", expected_workers=("invoice", "notification")):
        self.directory, self.slot = directory, slot
        self.expected_workers = expected_workers
        self.logs = LogBook(directory, slot, bounded("SYSTEM_LOG_BYTES", 524288, 1024, 2097152),
                            bounded("SYSTEM_LOG_COPIES", 4, 1, 10), bounded("SYSTEM_LOG_DAYS", 14, 1, 90))
        self.limits = {
            "heartbeat": bounded("SYSTEM_STALE_SECONDS", 30, 10, 3600),
            "queue": bounded("SYSTEM_QUEUE_AGE_SECONDS", 300, 10, 86400),
            "invoice": bounded("SYSTEM_INVOICE_FAILURES", 3, 1, 1000),
            "disk": bounded("SYSTEM_DISK_FREE_MB", 512, 1, 1048576) * 1048576,
            "errors": bounded("SYSTEM_ERROR_PERCENT", 10, 1, 100),
            "samples": bounded("SYSTEM_MIN_REQUESTS", 20, 1, 4096),
        }
        self.started = time.monotonic()
        self.cpu_started = time.process_time()
        self.version = source_version()
        self.expected_migrations = {path.name for path in database.migration_paths()}
        self.samples, self.sample_lock = deque(maxlen=4096), Lock()
        self.cache, self.cache_tick, self.cache_lock = None, 0, Lock()
        previous = read_marker(directory / "alerts.json").get("active", [])
        self.active_alerts = {code for code in ALERTS if isinstance(previous, list) and code in previous}
        self.pulses = {}

    def event(self, component, severity, event, **fields):
        self.logs.emit(component, severity, event, **fields)

    def request(self, target, status, duration, correlation, error=None):
        with self.sample_lock:
            self.samples.append((time.monotonic(), status, duration))
        self.event("web", "error" if status >= 500 else "warning" if status >= 400 else "info", "request",
                   route=route_template(target), status=status, duration_ms=round(duration, 3),
                   request_id=correlation, error=error or ("server" if status >= 500 else "client" if status >= 400 else None))

    def pulse(self, component, running=True):
        if component not in WORKERS:
            return
        timestamp = int(time.time())
        if running and timestamp - self.pulses.get(component, 0) < 5:
            return
        try:
            atomic_json(self.directory / (component + ".heartbeat.json"),
                        {"timestamp": timestamp, "running": running, "scope": database_scope()})
            self.pulses[component] = timestamp
        except OSError:
            pass

    def traffic(self):
        cutoff = time.monotonic() - 300
        with self.sample_lock:
            values = [(status, ms) for stamp, status, ms in self.samples if stamp >= cutoff]
        total = len(values)
        errors = sum(status >= 500 for status, _ in values)
        times = sorted(ms for _, ms in values)
        return {"requests": total, "errors": errors, "error_rate": errors / total * 100 if total else None,
                "p50": times[math.ceil(total*.50)-1] if total else None,
                "p95": times[math.ceil(total*.95)-1] if total else None}

    def resources(self):
        uptime = max(time.monotonic() - self.started, 0)
        memory = cpu = load = host_memory = disk = None
        try:
            stats = resource.getrusage(resource.RUSAGE_SELF)
            memory = stats.ru_maxrss * (1 if sys.platform == "darwin" else 1024)
            cpu = (time.process_time() - self.cpu_started) / uptime * 100 if uptime >= 1 else None
        except (OSError, ValueError):
            pass
        try:
            load = os.getloadavg()[0]
        except (AttributeError, OSError):
            pass
        try:
            host_memory = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
            if host_memory <= 0:
                host_memory = None
        except (AttributeError, OSError, ValueError):
            pass
        try:
            disk = shutil.disk_usage(self.directory).free
        except OSError:
            pass
        return {"uptime": uptime, "memory": memory, "cpu": cpu, "load": load, "host_memory": host_memory,
                "cores": os.cpu_count(), "disk": disk}

    def recent_events(self):
        rows = []
        for slot in SLOTS:
            try:
                with self.logs.path(slot).open("rb") as stream:
                    stream.seek(max(0, os.fstat(stream.fileno()).st_size - 16384))
                    for line in stream:
                        try:
                            raw = json.loads(line)
                            row = safe_record(raw) if isinstance(raw, dict) else None
                        except (TypeError, ValueError):
                            continue
                        if row and row["event"] != "request":
                            rows.append(row)
            except OSError:
                continue
        return sorted(reversed(rows), key=lambda row: -row["timestamp"])[:6]

    def snapshot(self, force=False):
        if not force and self.cache is not None and time.monotonic() - self.cache_tick < 10:
            return self.cache
        with self.cache_lock:
            if not force and self.cache is not None and time.monotonic() - self.cache_tick < 10:
                return self.cache
            result = self.collect()
            self.cache, self.cache_tick = result, time.monotonic()
            return result

    def collect(self):
        now = int(time.time())
        workers, alerts = {}, set()
        migrations, smtp = None, None
        try:
            with database.transaction() as db:
                versions = database.migration_versions(db)
                migrations = max(versions, default=None)
                db_state = "healthy" if versions == self.expected_migrations else "unavailable"
                import restricted_smtp
                smtp = restricted_smtp.active(restricted_smtp.settings(db))
                summaries = {name: queue_summary(db, name, now) for name in ("invoice", "notification")}
        except Exception:
            db_state, summaries, smtp = "unavailable", {}, None
        if db_state == "unavailable":
            alerts.add("database_unavailable")
        for name, queue in (("invoice", "invoice"), ("notification", "email")):
            status = self.worker(name, now)
            if status["state"] == "failed":
                alerts.add(queue + "_worker")
            stats = summaries.get(name, {})
            if stats.get("age") is not None and stats["age"] >= self.limits["queue"]:
                alerts.add(queue + "_age")
            if stats.get("leases"):
                alerts.add("expired_lease")
            if queue + "_age" in alerts or stats.get("failed") or stats.get("uncertain") or stats.get("leases"):
                if status["state"] == "healthy":
                    status["state"] = "degraded"
            workers[name] = dict(stats, **status)
        if summaries.get("invoice", {}).get("failed", 0) >= self.limits["invoice"]:
            alerts.add("invoice_failure")
        if summaries.get("notification", {}).get("uncertain"):
            alerts.add("email_uncertain")
        traffic, resources = self.traffic(), self.resources()
        if resources["disk"] is not None and resources["disk"] < self.limits["disk"]:
            alerts.add("low_disk")
        if traffic["requests"] >= self.limits["samples"] and traffic["error_rate"] >= self.limits["errors"]:
            alerts.add("http_errors")
        recovery = scoped_marker(self.directory / "recovery.json")
        reported = recovery.get("alerts", [])
        if isinstance(reported, list):
            alerts.update(code for code in BACKUP_ALERTS if code in reported)
        due, latest = recovery.get("next_due"), recovery.get("latest")
        if type(due) is int and now >= due + 3600 and (type(latest) is not int or latest < due):
            alerts.add("backup_missed")
        interval = recovery.get("interval")
        if type(interval) is int and type(latest) is int and now-latest > max(2, interval*2)*86400:
            alerts.add("backup_stale")
        backup_worker = self.worker("backup", now)
        if backup_worker["state"] == "failed":
            alerts.add("backup_worker")
        elif backup_worker["state"] == "healthy" and alerts.intersection(BACKUP_ALERTS):
            backup_worker["state"] = "degraded"
        for alert in sorted(alerts - self.active_alerts):
            self.event("monitor", "warning", "alert_open", alert=alert)
        for alert in sorted(self.active_alerts - alerts):
            self.event("monitor", "info", "alert_clear", alert=alert)
        if alerts != self.active_alerts:
            try:
                atomic_json(self.directory / "alerts.json", {"active": sorted(alerts)})
            except OSError:
                pass
            self.active_alerts = alerts
        import stripe_test
        return {"timestamp": now, "version": self.version, "environment": APP_ENV,
                "database": db_state, "engine": "PostgreSQL" if database.DATABASE_URL or STAGING else "SQLite",
                "migration": migrations, "smtp": False if STAGING else smtp,
                "payment": "stripe_test" if stripe_test.enabled() else "mock", "production": APP_ENV == "production",
                "workers": workers, "alerts": sorted(alerts),
                "backup": recovery.get("evidence", {}).get("backup", {}).get("timestamp"),
                "restore": recovery.get("last_restore"),
                "backup_worker": backup_worker, "backup_evidence": recovery.get("evidence", {}),
                "staging_evidence": {action: scoped_marker(self.directory / f"staging-{action}.json")
                                     for action in ("backup", "restore")},
                "traffic": traffic, "resources": resources, "events": self.recent_events()}

    def worker(self, name, now):
        timeout = self.limits["heartbeat"]
        return worker_status(self.directory, name, name in self.expected_workers, now, timeout=timeout,
                             grace=time.monotonic() - self.started <= timeout)

    def start_sampler(self, stop):
        def run():
            while not stop.is_set():
                self.snapshot()
                stop.wait(10)
        thread = Thread(target=run, daemon=True)
        thread.start()
        return thread


def configure(slot="web", expected_workers=WORKERS):
    global ACTIVE
    ACTIVE = Monitor(root_directory(), slot, expected_workers)
    return ACTIVE


def event(component, severity, name, **fields):
    if ACTIVE:
        ACTIVE.event(component, severity, name, **fields)
    elif severity in ("warning", "error") and component in COMPONENTS and name in EVENTS:
        logging.log(logging.WARNING if severity == "warning" else logging.ERROR, "%s %s", component, name)


def pulse(component, running=True):
    if ACTIVE:
        ACTIVE.pulse(component, running)


def readiness():
    if ACTIVE:
        result = ACTIVE.snapshot()
        if result["database"] != "healthy":
            return 503, "unavailable"
        state = "degraded" if result["alerts"] else "ready"
        return 200, state
    try:
        if database.ready():
            return 200, "ready"
    except Exception:
        pass
    return 503, "unavailable"

"""Persist local backup scheduling and run one encrypted recovery operation at a time."""
import argparse
from contextlib import contextmanager
from datetime import UTC, datetime, time as wall_time, timedelta
import fcntl
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
from threading import Event, Thread
import time
from zoneinfo import ZoneInfo

from business import APP_ENV, ROOT
import observability
import recovery_archive as archive

DEFAULTS = {"enabled": False, "interval": 1, "time": "03:00", "timezone": "America/Los_Angeles",
            "retention": 30, "since": 0}
ACTIONS = ("backup", "restore")
CATEGORIES = ("integrity", "key", "media", "restore", "schema", "snapshot", "tools", "destination", "storage", "interrupted")
MAX_ATTEMPTS = 3
PATH = "/admin/backups"
SUFFIX = ".mtbackup"


def evidence(row):
    if row is None:
        return {}
    return {"timestamp": row["finished"], "artifact": row["archive"] if row["action"] == "restore" else row["id"],
            "job": row["id"], "schema": row.get("schema"), "version": row.get("version"),
            "seconds": row.get("seconds"), "scope": row.get("scope")}


def private_directory(path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise archive.RecoveryError("storage")
    return path


def location():
    # Backup data, state and leases stay in the database-specific observability scope by default.
    parent = observability.root_directory()
    override = os.getenv("BACKUP_DIR")
    if override and not Path(override).is_absolute():
        raise archive.RecoveryError("storage")
    return private_directory(Path(override) if override else parent / "recovery")


@contextmanager
def lock(path, *, nonblocking=False):
    fd = os.open(path, os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | (fcntl.LOCK_NB if nonblocking else 0))
        except BlockingIOError:
            yield False
        else:
            yield True
    finally:
        os.close(fd)


def valid_settings(data, now):
    interval, retention = int(data["interval"]), int(data["retention"])
    hour, zone = data["time"], data["timezone"]
    if (not 1 <= interval <= 30 or not 1 <= retention <= 365 or
            not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", hour) or
            len(zone) > 64 or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_/+\-]*", zone)):
        raise ValueError("Invalid schedule.")
    ZoneInfo(zone)
    return dict(enabled=data.get("enabled") == "1", interval=interval, retention=retention,
                time=hour, timezone=zone, since=now)


def scheduled_at(settings, now):
    """Coalesce missed intervals to the most recent eligible local-calendar slot."""
    if not settings["enabled"]:
        return None
    zone = ZoneInfo(settings["timezone"])
    start = datetime.fromtimestamp(settings["since"], zone).date()
    today = datetime.fromtimestamp(now, zone).date()
    offset = (today - start).days
    while offset >= 0:
        offset -= offset % settings["interval"]
        day = start + timedelta(days=offset)
        slot = int(datetime.combine(day, wall_time.fromisoformat(settings["time"]), zone).timestamp())
        if settings["since"] <= slot <= now:
            return slot
        offset -= settings["interval"]
    return None


def next_schedule(settings, now):
    if not settings["enabled"]:
        return None
    zone = ZoneInfo(settings["timezone"])
    start = datetime.fromtimestamp(settings["since"], zone).date()
    today = datetime.fromtimestamp(now, zone).date()
    offset = max(0, (today - start).days)
    offset -= offset % settings["interval"]
    for days in (offset, offset + settings["interval"]):
        slot = int(datetime.combine(start + timedelta(days=days), wall_time.fromisoformat(settings["time"]), zone).timestamp())
        if slot > now and slot >= settings["since"]:
            return slot
    return None


class Recovery:
    def __init__(self, folder, monitor_dir, *, version=None):
        self.folder = private_directory(folder)
        self.bundles = private_directory(folder / "bundles")
        self.work = private_directory(folder / "work")
        self.monitor_dir = monitor_dir
        self.version = version or observability.source_version()
        self.state_file = folder / "state.json"

    @contextmanager
    def state(self, *, write=False):
        with lock(self.folder / "state.lock"):
            if self.state_file.exists():
                state = json.loads(self.state_file.read_text())
            else:
                state = {"settings": DEFAULTS.copy(), "history": [], "job": None, "slot": None}
            before = json.dumps(state, sort_keys=True) if write else None
            yield state
            if write and before != json.dumps(state, sort_keys=True):
                observability.atomic_json(self.state_file, state, durable=True)
                archive.fsync_directory(self.folder)

    def settings(self, data, timestamp=None):
        now = int(time.time()) if timestamp is None else timestamp
        result = valid_settings(data, now)
        if result["enabled"] and not archive.key_status():
            raise archive.RecoveryError("key")
        with self.state(write=True) as state:
            if all(result[key] == state["settings"][key] for key in result if key != "since"):
                return
            state["settings"], state["slot"] = result, None
            job = state["job"]
            if not result["enabled"] and job and job["slot"] and job["phase"] != "running":
                state["job"] = None

    def bundle(self, identifier):
        if not isinstance(identifier, str) or not archive.JOB_ID.fullmatch(identifier):
            raise archive.RecoveryError("destination")
        return self.bundles / (identifier + SUFFIX)

    def available(self, identifier):
        try:
            info = self.bundle(identifier).lstat()
            return (stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and info.st_nlink == 1
                    and not info.st_mode & 0o077)
        except FileNotFoundError:
            return False

    def queue(self, action, identifier=None, *, now=None):
        if action not in ACTIONS:
            raise ValueError("Invalid operation.")
        if not archive.key_status():
            raise archive.RecoveryError("key")
        with self.state(write=True) as state:
            if state["job"]:
                raise archive.RecoveryError("busy")
            if action == "restore" and (not any(row["id"] == identifier and row["action"] == "backup"
                                               and row["outcome"] == "success" for row in state["history"])
                                        or not self.available(identifier)):
                raise archive.RecoveryError("destination")
            state["job"] = self.new_job(action, identifier, int(time.time()) if now is None else now)
            return state["job"]["id"]

    @staticmethod
    def new_job(action, identifier, now, slot=None):
        return {"id": secrets.token_hex(16), "action": action, "archive": identifier, "attempt": 0,
                "phase": "queued", "next": now, "slot": slot, "requested": now}

    def finish(self, state, job, outcome, now, duration, **fields):
        record = {**job, "outcome": outcome, "finished": now, "seconds": round(duration, 3), **fields}
        state["history"] = [record, *state["history"]]
        # Retain the most recent successful restore and an index of all retained managed backups.
        restore = next((row for row in state["history"] if row["action"] == "restore" and row["outcome"] == "success"), None)
        retained = [row for row in state["history"][200:] if (row == restore or
                    row["action"] == "backup" and row["outcome"] == "success" and self.available(row["id"]))]
        state["history"] = state["history"][:200] + retained
        if outcome == "failed" and job["attempt"] < MAX_ATTEMPTS:
            state["job"] = dict(job, phase="retry", next=now + 60 * 2**(job["attempt"] - 1))
        else:
            state["job"] = None
        return record

    def clean_work(self, job):
        entry = self.work / job["id"]
        if entry.is_symlink():
            raise archive.RecoveryError("storage")
        if entry.exists():
            shutil.rmtree(entry)

    def space(self, anticipated=0):
        reserve = int(os.getenv("BACKUP_MIN_FREE_MB", "512")) * 1048576
        return shutil.disk_usage(self.folder).free >= max(1, reserve) + 7 * anticipated

    def execute(self, job, estimate):
        if job["action"] == "backup" and archive.engine() == "sqlite":
            try:
                estimate = max(estimate, Path(archive.database.DB_PATH).stat().st_size)
            except OSError as error:
                raise archive.RecoveryError("snapshot") from error
        elif job["action"] == "restore" and self.available(job["archive"]):
            estimate = max(estimate, self.bundle(job["archive"]).stat().st_size)
        if not self.space(estimate):
            raise archive.RecoveryError("storage")
        try:
            secret = archive.key()
        except OSError as error:
            raise archive.RecoveryError("key") from error
        scratch = private_directory(self.work / job["id"])
        if job["action"] == "backup":
            target = self.bundle(job["id"])
            recovered = target.exists()
            if recovered and not self.available(job["id"]):
                raise archive.RecoveryError("integrity")
            metadata = (archive.verify(scratch / "published", target, secret)[0] if recovered
                        else archive.build(scratch, target, secret, self.version))
        else:
            target = self.bundle(job["archive"])
            if not self.available(job["archive"]):
                raise archive.RecoveryError("integrity")
            metadata = archive.restore(scratch / "restore", target, secret, job["id"])
        return {"size": target.stat().st_size, "engine": metadata["engine"], "version": metadata["version"],
                "schema": max(metadata["migrations"]).split("_")[0], "revision": metadata["revision"],
                "scope": metadata.get("scope")}

    def verify_pending_cleanup(self, job):
        # A process stopped mid-restore may have left only this job's random, private database.
        if job["action"] == "restore" and archive.engine() == "postgres":
            archive.drop_destination(job["id"], archive.postgres_config())
        self.clean_work(job)

    def tick(self, now=None, *, manual_only=False):
        timestamp = int(time.time()) if now is None else now
        with lock(self.folder / "execution.lock", nonblocking=True) as obtained:
            if not obtained:
                return False
            started = time.monotonic()
            with self.state(write=True) as state:
                job = state["job"]
                if manual_only and (state["settings"]["enabled"] or (job and job["slot"] is not None)):
                    raise archive.RecoveryError("schedule")
                if job and job["phase"] == "running":
                    # Leave the interrupted state durable if cleanup itself cannot complete.
                    self.verify_pending_cleanup(job)
                    if job["action"] == "backup" and self.available(job["id"]):
                        job = state["job"] = dict(job, phase="queued", next=timestamp)
                    else:
                        self.finish(state, job, "failed", timestamp, 0, error="interrupted")
                        job = state["job"]
                slot = scheduled_at(state["settings"], timestamp)
                if job is None and slot is not None and (state["slot"] is None or slot > state["slot"]):
                    state["slot"] = slot
                    job = state["job"] = self.new_job("backup", None, timestamp, slot)
                estimate = next((row["size"] for row in state["history"]
                                 if row["action"] == "backup" and row["outcome"] == "success"), 0)
                if not job or job["next"] > timestamp:
                    job = None
                else:
                    job = state["job"] = dict(job, phase="running", attempt=job["attempt"] + 1)
            if job is None:
                self.publish_health(timestamp)
                return False
            state_error = None
            try:
                fields = self.execute(job, estimate)
            except archive.RecoveryError as error:
                state_error = str(error) if str(error) in CATEGORIES else "snapshot"
            except Exception:
                state_error = "restore" if job["action"] == "restore" else "snapshot"
            finally:
                self.clean_work(job)
            finished = int(time.time()) if now is None else timestamp
            outcome = "failed" if state_error else "success"
            with self.state(write=True) as state:
                self.finish(state, job, outcome, finished, time.monotonic()-started,
                            **({"error": state_error} if state_error else fields))
                if job["action"] == "backup" and outcome == "success" and state["settings"]["enabled"]:
                    self.prune(state, finished)
            observability.event("backup", "warning" if state_error else "info",
                                "job_failed" if state_error else "job_ready", job_id=job["id"])
            self.publish_health(finished)
            return True

    def prune(self, state, now):
        successful = [row for row in state["history"] if row["action"] == "backup"
                      and row["outcome"] == "success" and self.available(row["id"])]
        if not successful:
            return
        verified = next((row["archive"] for row in state["history"] if row["action"] == "restore"
                         and row["outcome"] == "success" and self.available(row["archive"])), None)
        protected = {successful[0]["id"], verified}
        cutoff = now - state["settings"]["retention"] * 86400
        for row in successful:
            if row["finished"] < cutoff and row["id"] not in protected:
                self.bundle(row["id"]).unlink()

    def publish_health(self, now):
        scope = observability.database_scope()
        with self.state() as state:
            jobs = state["history"]
            latest = next((row for row in jobs if row["action"] == "backup"), None)
            restore = next((row for row in jobs if row["action"] == "restore"), None)
            durable = next((row for row in jobs if row["action"] == "backup" and row["outcome"] == "success"
                            and self.available(row["id"])), None)
            slot = scheduled_at(state["settings"], now)
            stale = bool(durable and now-durable["finished"] > max(2, state["settings"]["interval"]*2)*86400)
            if not state["settings"]["enabled"]:
                stale = False
            flags = {
                "backup_failed": bool(latest and latest["outcome"] == "failed"),
                "backup_missed": bool(slot and now >= slot+3600 and (not durable or durable["finished"] < slot)),
                "backup_stale": stale,
                "backup_integrity": (any(row and row.get("error") == "integrity" for row in (latest, restore))
                                     or any(row["action"] == "backup" and row["outcome"] == "success" for row in jobs)
                                     and durable is None),
                "backup_restore": bool(restore and restore["outcome"] == "failed"),
                "backup_storage": not self.space(),
            }
            last = next((row for row in jobs if row["action"] == "restore"
                         and row["outcome"] == "success" and row.get("scope") == scope
                         and self.available(row["archive"])), None)
            scoped_backup = next((row for row in jobs if row["action"] == "backup"
                                  and row["outcome"] == "success" and row.get("scope") == scope
                                  and self.available(row["id"])), None)
        observability.atomic_json(self.monitor_dir / "recovery.json",
                                  {"timestamp": now, "scope": scope,
                                   "last_restore": last["finished"] if last else None,
                                   "latest": durable["finished"] if durable else None,
                                   "evidence": {"backup": evidence(scoped_backup), "restore": evidence(last)},
                                   "next_due": next_schedule(state["settings"], now),
                                   "interval": state["settings"]["interval"] if state["settings"]["enabled"] else None,
                                   "alerts": [name for name, active in flags.items() if active]})

    def loop(self, stop, *, manual_only=False):
        try:
            while not stop.is_set():
                observability.pulse("backup")
                try:
                    self.tick(manual_only=manual_only)
                except Exception:
                    observability.event("backup", "error", "worker_failure", error="unexpected")
                stop.wait(5)
        finally:
            observability.pulse("backup", False)


def service():
    return Recovery(location(), observability.root_directory(),
                    version=observability.ACTIVE.version if observability.ACTIVE else None)


def start():
    stop = Event()
    instance = service()
    thread = Thread(target=instance.loop, args=(stop,), daemon=True)
    thread.start()
    return stop, thread


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("backup", "verify", "recover"))
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--destination", type=Path)
    args = parser.parse_args()
    try:
        if APP_ENV not in ("development", "staging"):
            raise ValueError
        runner = service()
        if args.action == "backup":
            identifier = runner.queue("backup")
            runner.tick()
            with runner.state() as state:
                latest = next((row for row in state["history"] if row["id"] == identifier), None)
                if not latest:
                    print(f'Encrypted backup queued. ID {identifier}')
                    return
                if latest["outcome"] != "success":
                    raise archive.RecoveryError(latest["error"])
                print(f'Encrypted backup verified. ID {latest["id"]}')
            return
        with lock(runner.folder / "execution.lock", nonblocking=True) as obtained:
            if not obtained or not args.archive or not args.archive.is_file():
                raise ValueError
            job = secrets.token_hex(16)
            if args.action == "recover":
                dest = args.destination
                if not dest or not dest.is_absolute() or dest.exists() or dest.is_symlink():
                    raise ValueError
                dest.mkdir(mode=0o700)
            else:
                dest = None
            from tempfile import TemporaryDirectory
            try:
                with TemporaryDirectory(dir=runner.work) as scratch:
                    data = archive.restore(Path(scratch) / "restore", args.archive, archive.key(), job, export=dest)
            except BaseException:
                if dest is not None:
                    shutil.rmtree(dest)
                raise
            if dest is not None:
                (dest / "OFFLINE").write_text("Verified offline recovery export. See the recovery runbook.\n")
            print(f'Isolated {data["engine"]} recovery verified.')
    except Exception as error:
        category = str(error) if isinstance(error, archive.RecoveryError) else type(error).__name__
        parser.exit(1, f"Recovery operation failed ({category}).\n")


if __name__ == "__main__":
    main()

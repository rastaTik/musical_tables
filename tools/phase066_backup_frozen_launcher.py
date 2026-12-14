"""Guard the operational backup mounts and launch the frozen acceptance server."""
import os
from pathlib import Path
import plistlib
import runpy
import signal
import shutil
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event

KEY_MOUNT = Path("/Volumes/Musical-Tables-Operational-Key-v1")
STORAGE_MOUNT = Path("/Volumes/Musical-Tables-Operational-Backups-v1")
KEY_PATH = KEY_MOUNT / "private/archive.key"
BACKUP_PATH = STORAGE_MOUNT / "operational"


def private_dir(path, device):
    info = path.lstat()
    return (stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()
            and info.st_mode & 0o077 == 0 and info.st_dev == device)


def mounted_private_dir(mount, directory, device):
    return (mount.is_mount() and not mount.is_symlink()
            and mount.stat().st_dev == device and private_dir(directory, device))


def verify_encrypted_mounts():
    mounted = plistlib.loads(subprocess.check_output(("/usr/bin/hdiutil", "info", "-plist"), timeout=10))["images"]
    owner = Path.home()
    for mount, image in (
        (KEY_MOUNT, owner / "Musical-Tables-Operational-Key-Private/operational-key-v1.dmg"),
        (STORAGE_MOUNT, owner / "Musical-Tables-Operational-Backups-Private/operational-backups-v1.dmg"),
    ):
        info = image.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077
                or not any(row.get("image-encrypted") is True and row.get("image-path") == str(image)
                           and any(item.get("mount-point") == str(mount) for item in row["system-entities"])
                           for row in mounted)):
            raise RuntimeError("Expected a private encrypted image at the operational mount")


def validate_catalog(runner, archive, scope, *, allow_pending=False, schedule_policy=None):
    """Authenticate a manual-only operational catalog without editing its records."""
    try:
        info = runner.state_file.lstat()
    except FileNotFoundError:
        pass
    else:
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077 or info.st_nlink != 1:
            raise RuntimeError("Operational catalog file is not private")
    with runner.state() as state:
        pending = state["job"]
        enabled = state["settings"].get("enabled")
        approved = schedule_policy is not None and all(state["settings"].get(k) == v for k, v in schedule_policy.items())
        if ((enabled is not False and not (enabled is True and approved)) or (pending and not allow_pending)
                or not isinstance(state["history"], list)):
            raise RuntimeError("Operational catalog has a schedule or pending job")
        if pending and (not archive.JOB_ID.fullmatch(pending["id"])
                        or (pending["slot"] is not None and (not approved or pending["slot"] != state["slot"]))
                        or pending["action"] not in ("backup", "restore")
                        or pending["phase"] not in ("queued", "running", "retry")
                        or type(pending["attempt"]) is not int or not 0 <= pending["attempt"] <= 3):
            raise RuntimeError("Pending job is not a valid manual operation")
        history = state["history"]
        successes = {}
        seen = set()
        for row in history:
            identifier = row["id"]
            attempt = row["attempt"]
            if (not archive.JOB_ID.fullmatch(identifier) or type(attempt) is not int or not 1 <= attempt <= 3
                    or (identifier, attempt) in seen or row["action"] not in ("backup", "restore")
                    or row["outcome"] not in ("success", "failed")
                    or type(row["finished"]) is not int or row["finished"] < row["requested"]
                    or type(row["seconds"]) not in (int, float) or not 0 <= row["seconds"] < float("inf")):
                raise RuntimeError("Invalid operational history record")
            seen.add((identifier, attempt))
            if row["outcome"] == "success":
                if identifier in successes or row["scope"] != scope or row["engine"] != archive.engine():
                    raise RuntimeError("Duplicate or inconsistent operational success")
                successes[identifier] = row
        backups = {identifier: row for identifier, row in successes.items() if row["action"] == "backup"}
        archive_ids = set(backups)
        if pending:
            if pending["id"] in successes or (pending["action"] == "restore" and pending["archive"] not in backups):
                raise RuntimeError("Pending job does not match operational history")
            if pending["action"] == "backup" and pending["phase"] == "running" and runner.available(pending["id"]):
                archive_ids.add(pending["id"])
        if {path.name for path in runner.bundles.iterdir()} != {runner.bundle(job).name for job in archive_ids}:
            raise RuntimeError("Operational catalog and archive inventory differ")
        secret = archive.key()
        for identifier in archive_ids:
            row = backups.get(identifier)
            bundle = runner.bundle(identifier)
            if not runner.available(identifier) or (row is not None and bundle.stat().st_size != row["size"]):
                raise RuntimeError("Missing or invalid operational archive")
            with TemporaryDirectory(dir=runner.work, prefix="startup-check-") as folder:
                manifest, _ = archive.verify(Path(folder) / "verify", bundle, secret)
            if (manifest["scope"] != scope or manifest["engine"] != archive.engine()
                    or (row is not None and (max(manifest["migrations"]).split("_")[0] != row["schema"]
                                            or manifest["version"] != row["version"]))):
                raise RuntimeError("Operational archive provenance differs")
        for row in successes.values():
            if row["action"] == "restore":
                backup = backups.get(row["archive"])
                if (backup is None or row["finished"] < backup["finished"] or
                        any(row[key] != backup[key] for key in ("scope", "engine", "schema", "size", "version"))):
                    raise RuntimeError("Operational restore evidence does not match its backup")
        return len(history)


def allow_first_manual_backup(frozen, recovery):
    import backup_admin
    import database
    import server

    def empty_catalog(instance):
        with instance.state() as state:
            return (not state["settings"]["enabled"] and state["job"] is None
                    and not state["history"] and not any(instance.bundles.iterdir()))

    render = backup_admin.page

    def page(locale, instance, error=False):
        html = render(locale, instance, error)
        if instance is not None and empty_catalog(instance) and recovery.archive.key_status():
            html = html.replace('<button class="button primary" disabled>', '<button class="button primary">', 1)
        return html

    handler = frozen["AcceptanceHandler"]
    frozen_post = handler.do_POST

    def do_post(self):
        if self.path_only == recovery.PATH:
            return server.Handler.do_POST(self)
        return frozen_post(self)

    def backup_post(self, data):
        if data != {"action": "backup", "confirmed": "1"}:
            return self.json(423, {"error": "manual_first_backup_only"})
        with database.transaction() as db:
            self.guard_admin(db, "POST", recovery.PATH)
        try:
            instance = recovery.service()
            with recovery.lock(instance.folder / "first-manual.lock", nonblocking=True) as locked:
                if not locked or not empty_catalog(instance):
                    return self.json(409, {"error": "manual_backup_already_requested"})
                instance.queue("backup")
        except (OSError, recovery.archive.RecoveryError):
            return self.backup_page(error=True)
        return self.redirect(recovery.PATH)

    backup_admin.page = page
    handler.do_POST = do_post
    handler.backup_post = backup_post


def run_worker(role, recovery, monitor, runner, *, probe_only=False, scheduler=None):
    import database
    import invoices
    import notifications
    import restricted_smtp
    import stripe_test

    if (os.getenv("APP_ENV") != "development" or database.DATABASE_URL or not database.ready()
            or os.getenv("CUSTOMER_MAIL_LOCAL_CAPTURE_ONLY") != "1"
            or stripe_test.SECRET or stripe_test.SIGNING_SECRET or restricted_smtp.available()):
        raise RuntimeError("Unsafe worker launch configuration")
    with database.transaction() as db:
        settings = restricted_smtp.settings(db)
        if settings["enabled"] or settings["approval"]:
            raise RuntimeError("Clear external SMTP approval before launching workers")
    with recovery.lock(monitor.directory / (role + ".process.lock"), nonblocking=True) as locked:
        if not locked:
            raise RuntimeError("Worker role already running")
        if probe_only:
            return
        stop = Event()

        def interrupt(_signum, _frame):
            stop.set()

        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, interrupt)
        if scheduler is not None and role == "backup":
            scheduler.run(stop, recovery, monitor, runner)
        elif role == "backup":
            runner.loop(stop, manual_only=True)
        else:
            {"invoice": invoices.worker, "notification": notifications.run}[role](stop)


def main():
    release, database = map(Path, sys.argv[1:3])
    args = sys.argv[3:]
    probe_only = args == ["--probe"]
    one_shot = args == ["--manual-first-backup"]
    roles = ("invoice", "notification", "backup")
    role = next((role for role in roles if args in ([f"--worker={role}"], [f"--worker-probe={role}"])), None)
    if args and not (probe_only or one_shot or role):
        raise RuntimeError("Unsupported launcher mode")
    sys.path.insert(0, str(release))
    import observability
    import recovery
    from recovery import archive

    scheduler = None
    if os.getenv("MT_SCHEDULER_ACCEPTANCE") == "1":
        import phase066_scheduler_acceptance as scheduler
        if one_shot:
            raise RuntimeError("Use only one backup authorization mode")
    if (os.environ.get("SQLITE_PATH") != str(database) or not database.is_file()
            or database.is_symlink() or database.stat().st_uid != os.getuid()
            or database.stat().st_mode & 0o077):
        raise RuntimeError("Unexpected database file")
    verify_encrypted_mounts()
    if (os.environ.get("BACKUP_KEY_FILE") != str(KEY_PATH)
            or os.environ.get("BACKUP_DIR") != str(BACKUP_PATH)):
        raise RuntimeError("Unexpected operational paths")
    key_device, backup_device = KEY_MOUNT.stat().st_dev, STORAGE_MOUNT.stat().st_dev
    if len({key_device, backup_device, release.stat().st_dev}) != 3:
        raise RuntimeError("Expected separate mounted filesystems")

    def mount_guard(mount, directory, device, category):
        if not mounted_private_dir(mount, directory, device):
            raise archive.RecoveryError(category)

    def guarded_key():
        try:
            mount_guard(KEY_MOUNT, KEY_PATH.parent, key_device, "key")
            if KEY_PATH.lstat().st_dev != key_device:
                raise archive.RecoveryError("key")
            return key_loader()
        except OSError:
            raise archive.RecoveryError("key") from None

    def guarded_storage():
        try:
            mount_guard(STORAGE_MOUNT, BACKUP_PATH, backup_device, "storage")
        except OSError:
            raise archive.RecoveryError("storage") from None
        return BACKUP_PATH

    def guarded_private_dir(path):
        if path == BACKUP_PATH or path.is_relative_to(BACKUP_PATH):
            guarded_storage()
        return private_directory(path)

    key_loader = archive.key
    private_directory = recovery.private_directory
    archive.key = guarded_key
    recovery.location = guarded_storage
    recovery.private_directory = guarded_private_dir

    if not archive.key_status() or shutil.disk_usage(guarded_storage()).free < 1024**3:
        raise RuntimeError("Operational key or backup storage unavailable")
    # Exercise the same installed guards without unmounting the owner's images.
    from unittest.mock import patch
    is_mount = Path.is_mount
    for missing in (KEY_MOUNT, STORAGE_MOUNT):
        with patch.object(Path, "is_mount", lambda path: path != missing and is_mount(path)):
            if missing == KEY_MOUNT:
                if archive.key_status():
                    raise RuntimeError("Missing key mount accepted")
            else:
                try:
                    recovery.location()
                except archive.RecoveryError as error:
                    if str(error) != "storage":
                        raise
                else:
                    raise RuntimeError("Missing backup mount accepted")

    runner = recovery.service()
    records = validate_catalog(runner, archive, observability.database_scope(),
                               allow_pending=role == "backup" or scheduler is not None,
                               schedule_policy=scheduler.POLICY if scheduler else None)
    if one_shot and records:
        raise RuntimeError("One-time Admin backup has already been used")
    observability.atomic_json(observability.root_directory() / "backup-configuration.json",
                             {"pid": os.getpid(), "key_access": True, "encrypted_mounts_required": True,
                              "missing_key_rejected": True, "missing_storage_rejected": True,
                              "scheduling": False, "jobs": 0, "history_records": records})
    if role:
        monitor = observability.configure(slot=role, expected_workers=roles)
        run_worker(role, recovery, monitor, runner, probe_only=args == [f"--worker-probe={role}"], scheduler=scheduler)
    elif not probe_only:
        sys.argv = sys.argv[:3]
        frozen_path = Path(__file__).with_name("phase065_acceptance_server.py") if scheduler else release / "tools/phase065_acceptance_server.py"
        frozen = runpy.run_path(str(frozen_path))
        expected = tuple(filter(None, os.getenv("MT_EXPECTED_WORKERS", "").split(",")))
        if len(expected) != len(set(expected)) or not set(expected).issubset(roles) or (one_shot and expected):
            raise RuntimeError("Invalid configured worker expectations")
        configure = observability.configure
        observability.configure = lambda **_options: configure(expected_workers=expected)
        if one_shot:
            allow_first_manual_backup(frozen, recovery)
        if scheduler:
            scheduler.allow_policy(frozen, recovery)
            frozen["main"](allow_operational_schedule=True)
        else:
            frozen["main"]()


if __name__ == "__main__":
    main()

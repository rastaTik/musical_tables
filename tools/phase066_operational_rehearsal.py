"""Run the owner-approved manual backup drill on encrypted local scratch storage."""
import json
import os
from pathlib import Path
import secrets
import shutil
import sys
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

PROJECT = Path(__file__).resolve().parents[1]
DEPLOYMENT = PROJECT / "var/phase065/stabilization-20261128T112055Z-f55f107f"
RELEASE = DEPLOYMENT / "release"
ACTIVE = DEPLOYMENT / "schema016.sqlite3"
STORAGE = Path("/Volumes/Musical-Tables-Operational-Rehearsal-v1")
KEY_VOLUME = Path("/Volumes/Musical-Tables-Operational-Key-v1")
KEY = KEY_VOLUME / "private/archive.key"
QUARANTINED = {"notification_local_settings", "administrator_sessions", "administrator_resets",
               "administrator_mfa_pending", "local_smtp_checkout_tokens"}


def require(condition, check):
    if not condition:
        raise RuntimeError(check)


def main():
    os.umask(0o077)
    require(sys.version_info[:3] == (3, 14, 10), "runtime")
    require(STORAGE.is_mount() and KEY_VOLUME.is_mount() and
            len({STORAGE.stat().st_dev, KEY_VOLUME.stat().st_dev, PROJECT.stat().st_dev}) == 3,
            "separate_mounted_volumes")
    require(shutil.disk_usage(STORAGE).free >= 1024**3, "encrypted_storage_capacity")
    work = STORAGE / ("rehearsal-" + secrets.token_hex(6))
    work.mkdir(mode=0o700)
    clone = work / "schema016-source.sqlite3"
    os.chdir(RELEASE)
    os.environ.update(APP_ENV="development", SQLITE_PATH=str(clone), BACKUP_KEY_FILE=str(KEY),
                      SYSTEM_OBSERVABILITY_DIR=str(work / "monitor"), BACKUP_DIR=str(work / "backups"),
                      CUSTOMER_MAIL_WORKER="0", CUSTOMER_MAIL_LOCAL_CAPTURE_ONLY="1")
    sys.path.insert(0, str(RELEASE))

    import backup_admin
    import observability
    import recovery
    import recovery_archive as archive
    import system_admin
    import local_upgrade as upgrade
    import phase065_cutover as cutover

    require(Path(archive.__file__).resolve().parent == RELEASE, "deployed_backup_implementation")
    require(archive.key_status(), "operational_key_unavailable")
    require(observability.source_version() == "e41308757dda", "deployed_fingerprint")
    live_before = archive.digest(ACTIVE)
    cutover.verify_preserved()
    baseline = upgrade.inspect_db(ACTIVE)
    upgrade.snapshot(ACTIVE, clone)
    require(upgrade.inspect_db(clone) == baseline and len(baseline["versions"]) == 16
            and not baseline["external_smtp"], "schema016_snapshot_parity")

    monitor = observability.configure(expected_workers=())
    runner = recovery.service()
    require(runner.space(2 * ACTIVE.stat().st_size), "backup_space_reserve")
    with runner.state() as state:
        require(not state["settings"]["enabled"] and not state["history"] and state["job"] is None, "initial_catalog")
    with patch.dict(os.environ, {"BACKUP_KEY_FILE": str(work / "absent-key")}):
        require(not archive.key_status(), "missing_key_status")
        try:
            runner.queue("backup")
        except archive.RecoveryError as error:
            require(str(error) == "key", "missing_key_rejection_reason")
        else:
            raise RuntimeError("missing_key_accepted")
    with runner.state() as state:
        require(state["job"] is None and not state["history"] and not any(runner.bundles.iterdir()),
                "missing_key_created_output")

    backup_id = runner.queue("backup")
    require(runner.tick(), "backup_execution")
    bundle = runner.bundle(backup_id)
    require(runner.available(backup_id) and bundle.stat().st_mode & 0o777 == 0o600, "private_archive")
    archived = archive.digest(bundle)
    key = archive.key()
    verify_id = runner.queue("restore", backup_id)
    require(runner.tick(), "catalog_restore_execution")

    with TemporaryDirectory(dir=work, prefix="integrity-") as folder:
        scratch = Path(folder)
        bad = scratch / "altered.mtbackup"
        shutil.copyfile(bundle, bad)
        with bad.open("r+b") as stream:
            stream.seek(-1, os.SEEK_END)
            original = stream.read(1)
            stream.seek(-1, os.SEEK_END)
            stream.write(bytes([original[0] ^ 1]))
        for name, path, secret in (("wrong_key", bundle, secrets.token_bytes(32)), ("corruption", bad, key)):
            try:
                archive.verify(scratch/name, path, secret)
            except archive.RecoveryError as error:
                require(str(error) == "integrity", name + "_unexpected_reason")
            else:
                raise RuntimeError(name + "_accepted")
        export = work / "offline-restore"
        export.mkdir(mode=0o700)
        manifest = archive.restore(scratch/"export", bundle, key, secrets.token_hex(16), export=export)

    require(archive.digest(bundle) == archived, "verified_archive_changed")
    restored_db = export / archive.PAYLOAD["sqlite"]
    restored = upgrade.inspect_db(restored_db)
    expected_tables = baseline["facts"]["tables"]
    actual_tables = restored["facts"]["tables"]
    require(baseline["versions"] == restored["versions"] and baseline["schema"] == restored["schema"]
            and baseline["facts"]["financial"] == restored["facts"]["financial"]
            and set(expected_tables) == set(actual_tables) and not restored["external_smtp"], "restore_structure")
    for name, original in expected_tables.items():
        require(actual_tables[name][0] == 0 if name in QUARANTINED else actual_tables[name] == original,
                "restore_table_" + name)
    require(all(archive.digest(export/name) == archive.digest(RELEASE/name) == manifest["files"][name]
                for name in archive.assets(RELEASE)), "restored_media_parity")
    stamp = int(time.time())
    require(upgrade.balances(sys.executable, RELEASE, work, clone, stamp) ==
            upgrade.balances(sys.executable, RELEASE, work, restored_db, stamp), "restored_application_balances")

    with runner.state() as state:
        records = {row["id"]: row for row in state["history"]}
        require(set(records) == {backup_id, verify_id} and not state["settings"]["enabled"]
                and state["job"] is None and state["slot"] is None, "final_catalog")
    capture, verified = records[backup_id], records[verify_id]
    health = monitor.snapshot(force=True)
    scope = observability.database_scope()
    require(capture["outcome"] == verified["outcome"] == "success" and verified["archive"] == backup_id
            and capture["scope"] == verified["scope"] == scope
            and health["backup_evidence"]["backup"]["job"] == backup_id
            and health["backup_evidence"]["restore"]["job"] == verify_id
            and health["backup"] == capture["finished"] and health["restore"] == verified["finished"]
            and health["backup_worker"]["state"] == "disabled", "scoped_recovery_metrics")
    for locale in ("hy", "en", "ru"):
        backup_page = backup_admin.page(locale, runner)
        health_page = system_admin.health(locale, health)
        require(backup_id in backup_page and backup_id in health_page
                and "016_observability_indexes.sql" in backup_page, "localized_recovery_evidence")

    with TemporaryDirectory(dir=work, prefix="application-") as directory:
        test = Path(directory)
        db = test / "compatibility.sqlite3"
        upgrade.snapshot(restored_db, db)
        fixture = upgrade.fixture_user(sys.executable, RELEASE, test, db)
        cutover.WRAPPER = RELEASE / "tools/phase065_acceptance_server.py"
        child = None
        try:
            child, log = cutover.start(RELEASE, db, test, 18000)
            origin, attestation = cutover.await_ready(child, log, RELEASE, db, test, 18000)
            app = cutover.verify_http(origin, RELEASE, db, fixture)
            require(attestation["source_fingerprint"] == "e41308757dda" and
                    app["orders_per_locale"] == 5 and app["exact_pdfs_per_locale"] == 1, "restored_http")
        finally:
            cutover.stop(child)
    require(upgrade.inspect_db(clone) == baseline and archive.digest(ACTIVE) == live_before,
            "source_database_preservation")
    cutover.verify_preserved()
    result = {"result": "PASS isolated operational rehearsal", "encrypted_volume_run": work.name,
              "archive_bytes": archived["size"], "archive_sha256": archived["sha256"],
              "backup_seconds": capture["seconds"], "restore_seconds": verified["seconds"],
              "isolated_backup_id": backup_id, "isolated_restore_id": verify_id,
              "schema": restored["versions"][-1], "tables_verified": len(actual_tables),
              "static_media_verified": len(archive.assets(RELEASE)), "application": app,
              "missing_key_rejected": True, "wrong_key_rejected": True, "corruption_rejected": True,
              "scheduling": "disabled", "workers_started": False, "live_database_preserved": True}
    upgrade.preserve_run(work / "rehearsal-evidence.json", result)
    print(json.dumps(result))


if __name__ == "__main__":
    try:
        main()
    except BaseException as exc:
        category = str(exc) if type(exc) is RuntimeError and str(exc).replace("_", "").isalnum() else type(exc).__name__
        print(f"Operational rehearsal failed ({category}).", file=sys.stderr)
        raise SystemExit(1) from None

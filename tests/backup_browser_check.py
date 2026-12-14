"""Capture the actual trilingual Admin and health screens on a disposable site."""
from pathlib import Path
import os
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
from unittest.mock import patch

import admin_auth
import database
from backup_http_check import OWNER, PASSWORD, measure, recovery_fixture


def run(output):
    root = output.resolve()
    if not root.is_dir() or stat.S_IMODE(root.stat().st_mode) & 0o077:
        raise ValueError("Use an existing owner-only output directory.")
    with TemporaryDirectory() as folder:
        scratch = Path(folder)
        fixture = scratch / "browser-fixture.db"
        with patch.multiple(database, DATABASE_URL=None, DB_PATH=str(fixture)):
            database.migrate()
            admin_auth.bootstrap(OWNER, PASSWORD)
        compiled = scratch / "recovery-webkit"
        subprocess.run(["swiftc", "-module-cache-path",
                        os.getenv("WEBKIT_SWIFT_CACHE", str(scratch/"swift")),
                        "tests/backup_webkit.swift", "-o", compiled], check=True)
        with recovery_fixture(fixture) as (origin, runner, monitor):
            stop = Event()

            def drive():
                while not stop.is_set():
                    runner.tick()
                    monitor.snapshot(force=True)
                    stop.wait(.15)

            worker = Thread(target=drive)
            worker.start()
            try:
                subprocess.run([compiled, origin, root], check=True, timeout=85)
                measure(runner)
            finally:
                stop.set()
                worker.join(timeout=5)
        for name in ("backup", "health"):
            for locale in ("en", "hy", "ru"):
                file = root/f"{name}-{locale}.png"
                assert file.read_bytes().startswith(b"\x89PNG")
                file.chmod(0o600)
    print("PASS native confirmed backup and isolated restore and six screenshots", flush=True)


if __name__ == "__main__":
    run(Path(sys.argv[1]))

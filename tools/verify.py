"""Run the complete engineering gate using tracked source and disposable data."""
import argparse
import json
import os
from importlib.metadata import distributions
from pathlib import Path
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import quote
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
PYTHON = sys.executable


def run(step, command, cwd, env, timeout=180):
    print(f"RUN {step}", flush=True)
    subprocess.run(command, cwd=cwd, env=env, timeout=timeout, check=True)
    print(f"PASS {step}", flush=True)


def git(*args):
    return subprocess.check_output(("git", "-C", str(ROOT), *args))


def verify_checkpoint_migrations():
    names = git("ls-tree", "-rz", "--name-only", "phase-1", "--", "migrations").split(b"\0")
    paths = [name.decode() for name in names if name.endswith(b".sql")]
    if not paths:
        raise ValueError("The phase-1 checkpoint must contain the baseline migrations.")
    for name in paths:
        if (ROOT / name).read_bytes() != git("show", f"phase-1:{name}"):
            raise ValueError(f"Checkpoint migration was rewritten: {name}")
    print(f"PASS {len(paths)} immutable Phase 1 migrations", flush=True)


def locked_versions():
    expected = {}
    for lock in (ROOT / "locks").glob("*.txt"):
        for line in lock.read_text().splitlines():
            match = re.match(r"^([a-z0-9-]+)==([0-9.]+)\b", line)
            if match:
                expected[match[1]] = match[2]
    return expected


def dependencies():
    required = tuple(map(int, (ROOT / ".python-version").read_text().strip().split(".")))
    if sys.version_info[:3] != required:
        raise ValueError("Use the CPython patch version in .python-version and install its locks.")
    if sqlite3.sqlite_version_info < (3, 50, 4):
        raise ValueError("SQLite 3.50.4 or later is required for verification.")
    expected = locked_versions()
    actual = {item.metadata["Name"].lower().replace("_", "-"): item.version for item in distributions()}
    if not expected or actual != expected:
        raise ValueError("Installed package versions differ from the verification locks.")
    for name, version in sorted(expected.items()):
        endpoint = f"https://pypi.org/pypi/{quote(name, safe='')}/{quote(version, safe='')}/json"
        with urlopen(endpoint, timeout=15) as response:
            report = json.load(response)
        advisories = report["vulnerabilities"]
        if not isinstance(advisories, list) or report["info"]["version"] != version:
            raise ValueError("Unexpected vulnerability API response.")
        known = sorted(item["id"] for item in advisories if not item.get("withdrawn"))
        if known:
            print(f"Known advisories for {name} {version}: {', '.join(known)}", file=sys.stderr)
            raise ValueError("Dependency vulnerability check failed.")
    print(f"PASS lock versions and PyPI advisory lookup for {len(expected)} packages", flush=True)


def snapshot(destination):
    for raw_name in git("ls-files", "-z").split(b"\0"):
        if raw_name:
            source = ROOT / raw_name.decode()
            target = destination / source.relative_to(ROOT)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)


def verify(pg_bin):
    # Pass an explicit environment to fixture processes so local credentials cannot reach them.
    env = {"PATH": os.pathsep.join((str(pg_bin), str(Path(PYTHON).parent), os.defpath, "/usr/local/bin")),
           "APP_ENV": "development", "PYTHONPATH": ".", "PYTHONNOUSERSITE": "1"}
    run("tracked paths and secrets", (PYTHON, "tools/check_tracked.py"), ROOT, env)
    run("migration checksums", (PYTHON, "-c", "from database import migration_paths; migration_paths()"), ROOT, env)
    verify_checkpoint_migrations()
    run("dependency consistency", (PYTHON, "-m", "pip", "--isolated", "check"), ROOT, env)
    dependencies()
    pg_ctl = str(pg_bin / "pg_ctl")
    expected_programs = ("pg_ctl", "initdb", "createdb", "pg_dump", "pg_restore")
    if not all((pg_bin / name).is_file() and os.access(pg_bin / name, os.X_OK) for name in expected_programs):
        raise ValueError("Full native PostgreSQL 17 tools are required. Set --pg-bin.")
    version = subprocess.check_output((pg_ctl, "--version"), env=env, text=True).strip()
    if not re.search(r"\b17\.\d+", version):
        raise ValueError("Verification requires PostgreSQL 17.")
    print(f"Runtime: Python {sys.version.split()[0]}, SQLite {sqlite3.sqlite_version}, {version}", flush=True)

    with TemporaryDirectory(prefix="mt-ci-", dir="/tmp") as directory:
        scratch = Path(directory)
        source = scratch / "source"
        fixture = source / "var/staging/fixtures/synthetic.sqlite3"
        socket_dir, cluster = scratch / "socket", scratch / "pg"
        socket_dir.mkdir(mode=0o700)
        fixture.parent.mkdir(parents=True)
        snapshot(source)
        run("SQLite full suite and schema upgrade", (PYTHON, "-m", "unittest", "discover", "-s", "tests", "-v"), source, env)
        run("SQLite HTTP and staged synthetic fixture", (PYTHON, "tests/system_http_check.py", "--fixture-output", str(fixture)), source, env)
        run("encrypted SQLite recovery and Backup Center HTTP roles", (PYTHON, "tests/backup_http_check.py", str(fixture)), source, env)
        run("checkout lost response and restart", (PYTHON, "tests/checkout_http_check.py"), source, env)
        run("administrator permissions and recent authentication", (PYTHON, "tests/admin_security_http_check.py"), source, env)
        run("frozen recovery-code authentication and rollback", (PYTHON, "tests/frozen_recovery_http_check.py"), source, env)
        run("local observability and safe health endpoints", (PYTHON, "tests/observability_http_check.py"), source, env)
        run("TLS SMTP capture", (PYTHON, "tests/smtp_capture_check.py"), source, env)
        run("restricted TLS SMTP capture", (PYTHON, "tests/smtp_capture_check.py", "--restricted"), source, env)
        user = subprocess.check_output(("id", "-un"), env=env, text=True).strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]+", user):
            raise ValueError("An isolated PostgreSQL-compatible local user is required.")
        port = "55432"  # Socket-only cluster, with its own socket directory.
        run("initialize PostgreSQL cluster", (str(pg_bin / "initdb"), "-D", str(cluster), "-A", "trust",
            "-U", user, "--no-locale", "-E", "UTF8"), source, env)
        try:
            run("start private PostgreSQL", (pg_ctl, "-D", str(cluster), "-l", str(scratch / "postgres.log"),
                "-o", f"-h '' -k {socket_dir} -p {port}", "-w", "start"), source, env)
            cfg = f"host={socket_dir} port={port} user={user} dbname=staging_ci_"
            for suffix in ("tests", "import", "restore"):
                run(f"create PostgreSQL {suffix} database", (str(pg_bin / "createdb"), "-h", str(socket_dir),
                    "-p", port, "staging_ci_" + suffix), source, env)
            run("PostgreSQL full suite and schema upgrade", (PYTHON, "-m", "unittest", "discover", "-s", "tests", "-v"),
                source, {**env, "TEST_DATABASE_URL": cfg + "tests"})
            stage = {**env, "APP_ENV": "staging", "DATABASE_URL": cfg + "import"}
            run("synthetic import, dry run and rollback", (PYTHON, "tests/staging_migration_check.py", str(fixture)), source, stage)
            backup = str(scratch / "source.dump")
            run("verified PostgreSQL backup", (PYTHON, "staging_backup.py", "backup", backup), source, stage)
            stage["DATABASE_URL"] = cfg + "restore"
            run("verified PostgreSQL restore", (PYTHON, "staging_backup.py", "restore", backup), source, stage)
            with socket.socket() as listener:
                listener.bind(("127.0.0.1", 0))
                https_port = listener.getsockname()[1]
            cert, key, openssl = (scratch / name for name in ("https.pem", "https.key", "openssl.cnf"))
            openssl.write_text("[req]\nprompt=no\ndistinguished_name=dn\nx509_extensions=ext\n"
                               "[dn]\nCN=127.0.0.1\n[ext]\nsubjectAltName=IP:127.0.0.1\nbasicConstraints=CA:TRUE\n")
            run("generate private fixture TLS certificate", ("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                "-days", "1", "-config", str(openssl), "-keyout", str(key), "-out", str(cert)), source, stage)
            origin = f"https://127.0.0.1:{https_port}"
            stage.update(STAGING_TLS_CERT=str(cert), STAGING_TLS_KEY=str(key), STAGING_PORT=str(https_port),
                         PUBLIC_URL=origin, CUSTOMER_PUBLIC_URL=origin)
            run("restored PostgreSQL HTTPS workflows", (PYTHON, "tests/staging_runtime_check.py"), source, stage)
            run("encrypted native PostgreSQL recovery and restart cleanup", (PYTHON, "tests/backup_pg_check.py"), source,
                {**stage, "BACKUP_PG_BIN": str(pg_bin)})
        finally:
            if (cluster / "postmaster.pid").exists():
                run("stop private PostgreSQL", (pg_ctl, "-D", str(cluster), "-m", "fast", "-w", "stop"), source, env)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-bin", type=Path, required=True)
    args = parser.parse_args()
    try:
        verify(args.pg_bin.resolve())
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        if type(error) is ValueError:
            print(f"Verification failed: {error}", file=sys.stderr)
        else:
            print(f"Verification failed ({type(error).__name__}). Review the preceding step.", file=sys.stderr)
        raise SystemExit(1) from None
    print("PASS complete engineering verification")


if __name__ == "__main__":
    main()

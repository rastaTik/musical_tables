"""Native WebKit dashboard and log screenshots from the synthetic HTTP site."""
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import build_opener
import argparse
import os
import subprocess

from observability_http_check import fixture
from system_http_check import request


def run(output):
    output = output.resolve()
    if not output.is_dir() or output.stat().st_mode & 0o077:
        raise ValueError("Select an owner-only screenshot directory.")
    with TemporaryDirectory() as scratch:
        folder = Path(scratch)
        binary = folder / "observability-webkit"
        subprocess.run(["swiftc", "-module-cache-path", os.getenv("WEBKIT_SWIFT_CACHE", str(folder/"swift")),
                        "tests/observability_webkit.swift", "-o", binary], check=True)
        with fixture(folder) as (origin, _):
            code, headers, _ = request(origin, build_opener(), "/robots.txt")
            assert code == 200
            subprocess.run([binary, origin, output, headers["X-Request-ID"]], check=True, timeout=100)
    for locale in ("hy", "en", "ru"):
        for name in ("health", "logs"):
            path = output / f"{name}-{locale}.png"
            assert path.read_bytes().startswith(b"\x89PNG")
            path.chmod(0o600)
    print("PASS automatic refresh and six isolated screenshots")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    run(parser.parse_args().output)

"""Check every staged and working tracked file without printing matched values."""
import io
import re
import subprocess
from pathlib import Path, PurePosixPath

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
TEXT = {".py", ".js", ".css", ".html", ".json", ".sql", ".md", ".txt", ".swift", ".yml"}
ROOT_DOTFILES = {".gitignore", ".env.example", ".python-version"}
SECRET_PATTERNS = {
    "private key": rb"-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----",
    "Stripe key": rb"\b(?:[sr]k_(?:test|live)_|whsec_)[A-Za-z0-9]{16,}",
    "cloud or Git token": rb"\b(?:AKIA[A-Z0-9]{16}|gh[pousr]_[A-Za-z0-9]{25,}|github_pat_[A-Za-z0-9_]{25,}|xox[baprs]-[A-Za-z0-9-]{16,})",
    "JWT": rb"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}",
    "credential in URI": rb"(?i)(?:postgres(?:ql)?|smtp|https?)://[^\s/:]+:[^\s/@]+@",
    "password hash": rb"\$argon2(?:id|i|d)\$v=\d+\$",
    "literal SMTP or signing secret": rb"""(?im)\b(?:[A-Z_]*SMTP_(?:PASSWORD|PASS)|(?:CUSTOMER|INVOICE)_LINK_SECRET|STRIPE_(?:SECRET_KEY|WEBHOOK_SECRET))\b["']?[ \t]*[:=][ \t]*(?:["'][A-Za-z0-9_+/.-]{18,}["']|[A-Za-z0-9_+/.-]{18,}[ \t]*(?=$|#))""",
    "customer access URL": rb"/(?:order|pay)/[A-Za-z0-9_-]{43}(?![A-Za-z0-9_-])",
    "private local path": rb"/Users/[^/\s]+/(?:Downloads|Documents|\.codex)/",
    "received message filename": rb"\bMessage\d{10,}\.eml",
    "record-specific test invoice": rb"MT-TEST-[0-9A-Fa-f]{24}-V\d+",
}
ADDRESS = re.compile(rb"\b[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PUBLIC_SENDER = b"legacy-sender@example.test"


def git(*args):
    return subprocess.check_output(("git", "-C", str(ROOT), *args))


def permitted_path(name):
    p = PurePosixPath(name)
    if any(part.startswith(".") for part in p.parts):
        return name in ROOT_DOTFILES or p.parts[:2] == (".github", "workflows") and p.suffix == ".yml"
    if p.suffix in (".jpg", ".png"):
        return p.parent == PurePosixPath("public")
    return (p.suffix in TEXT and name != "migrations/013_restricted_local_smtp.sql"
            and (len(p.parts) == 1 or p.parts[0] in {"migrations", "tests", "tools", "locks", "public"}))


def inspect(content, name):
    if name.endswith((".jpg", ".png")):
        with Image.open(io.BytesIO(content)) as asset:
            if asset.format not in ("PNG", "JPEG") or asset.getexif() or any(
                    field in asset.info for field in ("exif", "photoshop", "xmp", "comment")):
                return {"unexpected media format or embedded metadata"}
            asset.load()
        return set()
    if b"\x00" in content:
        return {"unexpected binary contents"}
    content.decode("utf-8")
    findings = {rule for rule, pattern in SECRET_PATTERNS.items() if re.search(pattern, content)}
    for address in ADDRESS.findall(content.lower()):
        if address != PUBLIC_SENDER and not address.endswith((b".test", b"@example.com")):
            findings.add("non-fixture email")
    return findings


def main():
    records = git("ls-files", "--stage", "-z").split(b"\0")
    checked, failures = 0, []
    for record in filter(None, records):
        index, raw_name = record.split(b"\t", 1)
        mode, object_id, stage = index.decode().split()
        name = raw_name.decode("utf-8")
        file = ROOT / name
        if stage != "0" or mode not in {"100644", "100755"} or not permitted_path(name):
            failures.append((name, "unexpected path or Git index mode"))
            continue
        try:
            if file.is_symlink() or not file.is_file() or not file.resolve().is_relative_to(ROOT):
                raise ValueError("unsafe or missing working file")
            for label, contents in (("index", git("cat-file", "blob", object_id)), ("working", file.read_bytes())):
                failures.extend((name, f"{label}: {reason}") for reason in inspect(contents, name))
            checked += 1
        except (OSError, ValueError) as error:
            failures.append((name, "unreadable or invalid file or encoding (" + type(error).__name__ + ")"))
    if failures:
        for name, finding in sorted(set(failures)):
            print(f"{name!r}: {finding}")
    if not checked or failures:
        raise SystemExit("Tracked-file check failed")
    print(f"Checked {checked} tracked paths in the index and working tree")


if __name__ == "__main__":
    main()

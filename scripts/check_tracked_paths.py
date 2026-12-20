"""Check filenames only; not a content secret scanner."""
import subprocess
from pathlib import PurePosixPath

DENIED_DIRS = {".local-data", "private-data", "recordings", "transcripts"}
DENIED_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".sqlite", ".sqlite3", ".db")

def private_path(path: str) -> bool:
    p = PurePosixPath(path)
    name = p.name.lower()
    return bool(DENIED_DIRS.intersection(p.parts)) or (
        (name == ".env" or name.startswith(".env.")) and name != ".env.example"
    ) or name.endswith(DENIED_SUFFIXES) or any(
        f"{suffix}-" in name for suffix in (".sqlite", ".sqlite3", ".db")
    )

def main() -> int:
    raw = subprocess.check_output(["git", "ls-files", "-z"])
    count = sum(private_path(path) for path in raw.decode("utf-8", errors="surrogateescape").split("\0") if path)
    print(f"Tracked private-path policy: {count} offending path(s).")
    return bool(count)

if __name__ == "__main__":
    raise SystemExit(main())

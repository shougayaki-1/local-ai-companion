"""Store a requested startup preference only. No OS registration or launch."""

import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from apps.desktop import preferences


def _path() -> Path:
    return preferences._path().with_name("startup.json")


def load_startup() -> bool:
    """Only a standalone JSON true counts as an opt-in."""
    try:
        path = _path()
        if path.is_symlink() or not path.is_file():
            return False
        with path.open("rb") as stream:
            data = stream.read(65)
        return len(data) <= 64 and json.loads(data.decode("utf-8")) is True
    except (OSError, RuntimeError, ValueError):
        return False


def save_startup(enabled: bool) -> None:
    """Atomically store a single JSON boolean, independent of session consent."""
    if type(enabled) is not bool:
        raise ValueError("Startup choice must be a boolean")
    try:
        path = _path()
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        stream = NamedTemporaryFile(dir=path.parent, delete=False)
        temp = Path(stream.name)
        try:
            with stream:
                stream.write(json.dumps(enabled).encode("utf-8"))
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
    except (OSError, RuntimeError):
        raise OSError("Cannot save startup choice") from None

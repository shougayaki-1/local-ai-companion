"""Non-sensitive, explicit desktop selections separate from controller settings."""

import json
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

from apps.worker.ollama import MUSE_GLIMMER_MODEL


MODELS = (MUSE_GLIMMER_MODEL, "qwen3.5:9b")
SAMPLES = ("こんにちは、今日はいい天気ですね。", "好きな食べ物は何ですか。", "明日は何をしましょうか。")
_MAX_BYTES = 1024


def _path() -> Path:
    if sys.platform == "win32":
        root = Path(os.environ.get("LOCALAPPDATA", ""))
        if not root.is_absolute():
            raise OSError("No local app data directory")
    elif sys.platform == "darwin":
        root = Path.home() / "Library" / "Application Support"
    else:
        root = Path(os.environ.get("XDG_CONFIG_HOME", ""))
        if not root.is_absolute():
            root = Path.home() / ".config"
    return root / "LocalAICompanion" / "voice-console.json"


def _validate(model: str, index: int) -> tuple[str, int]:
    if type(model) is not str or model not in MODELS:
        raise ValueError("Unsupported model selection")
    if type(index) is not int or not 0 <= index < len(SAMPLES):
        raise ValueError("Invalid sample selection")
    return model, index


def _fields(pairs: list[tuple[str, object]]) -> dict:
    fields = dict(pairs)
    if len(pairs) != 2 or fields.keys() != {"model", "sample_index"}:
        raise ValueError("Expected exactly two selection fields")
    return fields


def load_preferences() -> tuple[str, int] | None:
    """Leave GUI defaults intact when the file is missing, unreadable or invalid."""
    try:
        path = _path()
        if path.is_symlink() or not path.is_file():
            return None
        with path.open("rb") as stream:
            data = stream.read(_MAX_BYTES + 1)
        if len(data) > _MAX_BYTES:
            return None
        fields = json.loads(data.decode("utf-8"), object_pairs_hook=_fields)
        if type(fields) is dict:
            return _validate(fields["model"], fields["sample_index"])
    except (OSError, RuntimeError, ValueError):
        return None
    return None


def save_preferences(model: str, index: int) -> None:
    """Atomically replace only the two explicitly selected options."""
    _validate(model, index)
    try:
        path = _path()
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        stream = NamedTemporaryFile(dir=path.parent, delete=False)
        temp = Path(stream.name)
        try:
            with stream:
                stream.write(json.dumps({"model": model, "sample_index": index}).encode("utf-8"))
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
    except (OSError, RuntimeError):
        raise OSError("Cannot save desktop preferences") from None

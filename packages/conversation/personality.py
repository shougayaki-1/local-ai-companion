"""Conversation style preferences only; never an authorization policy."""

from dataclasses import asdict, dataclass, replace
from enum import StrEnum
import json
import os
from pathlib import Path
import tempfile
import unicodedata

MAX_PROFILE_BYTES = 8192


class Preset(StrEnum):
    FRIEND = "friend"
    ASSISTANT = "assistant"
    HUMOROUS = "humorous"
    ADAPTIVE = "adaptive"


class Scene(StrEnum):
    NEUTRAL = "neutral"
    QUIET = "quiet"
    PLAYFUL = "playful"
    HELP = "help"


@dataclass(frozen=True, slots=True)
class Personality:
    name: str
    address_as: str
    humor: int
    energy: int
    courtesy: int
    curiosity: int
    style_note: str = ""

    def __post_init__(self) -> None:
        for key, limit in (("name", 40), ("address_as", 40), ("style_note", 1000)):
            value = getattr(self, key)
            if not isinstance(value, str) or len(value) > limit:
                raise ValueError(f"invalid {key}")
            if key == "name" and not value.strip():
                raise ValueError("name must not be blank")
            if any(
                unicodedata.category(char) in {"Cc", "Cf", "Cs"}
                and not (key == "style_note" and char in "\n\t")
                for char in value
            ):
                raise ValueError(f"invalid characters in {key}")
        for key in ("humor", "energy", "courtesy", "curiosity"):
            value = getattr(self, key)
            if type(value) is not int or not 0 <= value <= 100:
                raise ValueError(f"{key} must be an integer from 0 to 100")

    def style_preferences(self) -> dict[str, str | int]:
        """Return style-only data for the caller, not system instructions."""
        return asdict(self)


_PRESETS = {
    Preset.FRIEND: Personality("友達", "", 46, 56, 30, 58),
    Preset.ASSISTANT: Personality("助手", "", 15, 40, 85, 46),
    Preset.HUMOROUS: Personality("ユーモア", "", 82, 62, 42, 52),
    Preset.ADAPTIVE: Personality("状況適応", "", 40, 50, 55, 50),
}
_ADAPTATION = {
    Scene.NEUTRAL: {},
    Scene.QUIET: {"humor": 18, "energy": 23, "curiosity": 28},
    Scene.PLAYFUL: {"humor": 74, "energy": 65, "courtesy": 42},
    Scene.HELP: {"humor": 15, "energy": 42, "courtesy": 82},
}
_PROFILE_KEYS = frozenset(
    {"name", "address_as", "humor", "energy", "courtesy", "curiosity", "style_note"}
)


def preset_profile(
    preset: Preset = Preset.ADAPTIVE, *, scene: Scene = Scene.NEUTRAL
) -> Personality:
    """Use the scene already selected by the controller; nothing is inferred here."""
    profile = _PRESETS[Preset(preset)]
    return replace(profile, **_ADAPTATION[Scene(scene)]) if preset == Preset.ADAPTIVE else profile


def load_custom_profile(path: Path) -> Personality:
    """Read a bounded local settings file; unknown fields fail validation."""
    if path.is_symlink() or not path.is_file():
        raise ValueError("custom profile must be a regular local file")
    with path.open("rb") as infile:
        data = infile.read(MAX_PROFILE_BYTES + 1)
    if len(data) > MAX_PROFILE_BYTES:
        raise ValueError("custom profile is too large")
    record = json.loads(data)
    if not isinstance(record, dict) or record.keys() != _PROFILE_KEYS:
        raise ValueError("unexpected custom profile fields")
    return Personality(**record)


def save_custom_profile(path: Path, profile: Personality) -> None:
    """Atomically write validated local preferences; the containing folder must exist."""
    if path.is_symlink():
        raise ValueError("custom profile path must not be a symbolic link")
    payload = json.dumps(profile.style_preferences(), ensure_ascii=False) + "\n"
    # A failed save must not truncate the previous profile.
    with tempfile.NamedTemporaryFile(
        dir=path.parent, prefix=".personality-", delete=False, mode="w", encoding="utf-8"
    ) as outfile:
        temp_path = Path(outfile.name)
        try:
            outfile.write(payload)
            outfile.close()
            os.replace(temp_path, path)
        finally:
            temp_path.unlink(missing_ok=True)

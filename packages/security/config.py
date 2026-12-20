"""Validate local settings without ever loading a raw Discord token from them."""

from collections.abc import Mapping
from dataclasses import dataclass, replace
import json
from pathlib import Path
from typing import Literal, Protocol


_MAX_CONFIG_BYTES = 64 * 1024
_ENV_TOKEN = "LOCAL_AI_COMPANION_DISCORD_BOT_TOKEN"
_OS_SLOT = "discord-bot"
Provider = Literal["os_store", "environment"]


class ConfigurationError(ValueError):
    """A settings error that never embeds user-provided values."""


class CredentialError(RuntimeError):
    """A missing or unavailable credential, without provider details."""


@dataclass(frozen=True)
class LocalConfig:
    # Invariants of this local starter; these can't be enabled in JSON.
    manual_join: bool = True
    external_api_enabled: bool = False
    long_term_memory_requires_individual_consent: bool = True

    bind_host: str = "127.0.0.1"
    proactive_level: int = 50
    decision_wait_min_seconds: int = 30
    decision_wait_max_seconds: int = 180
    max_reply_chars: int = 100
    short_term_turns: int = 40
    temperature: float = 0.8
    persona: str = "adaptive"
    auto_leave_when_empty: bool = False
    distribution: str = "auto"
    credential_provider: Provider = "os_store"


_KEYS = frozenset({
    "bind_host", "proactive_level", "decision_wait_min_seconds", "decision_wait_max_seconds",
    "max_reply_chars", "short_term_turns", "temperature", "persona", "auto_leave_when_empty",
    "distribution", "credential_provider",
})
_PERSONAS = ("friend", "assistant", "humor", "adaptive")


def parse_config(data: object) -> LocalConfig:
    if not isinstance(data, dict) or data.keys() - _KEYS:
        raise ConfigurationError("Settings contain unsupported fields")
    for key, minimum, maximum in (
        ("proactive_level", 0, 100),
        ("decision_wait_min_seconds", 1, 3600),
        ("decision_wait_max_seconds", 1, 3600),
        ("max_reply_chars", 1, 100),
        ("short_term_turns", 1, 40),
    ):
        if key in data and (type(data[key]) is not int or not minimum <= data[key] <= maximum):
            raise ConfigurationError(f"{key} is out of range")
    for key, choices in (
        ("bind_host", ("127.0.0.1", "::1")),
        ("persona", _PERSONAS),
        ("distribution", ("auto", "manual")),
        ("credential_provider", ("os_store", "environment")),
    ):
        if key in data and (not isinstance(data[key], str) or data[key] not in choices):
            raise ConfigurationError(f"{key} has an unsupported value")
    if "auto_leave_when_empty" in data and type(data["auto_leave_when_empty"]) is not bool:
        raise ConfigurationError("auto_leave_when_empty must be a boolean")
    if "temperature" in data and (
        type(data["temperature"]) not in (float, int) or not 0 <= data["temperature"] <= 2
    ):
        raise ConfigurationError("temperature is out of range")
    config = replace(LocalConfig(), **data)
    if config.decision_wait_min_seconds > config.decision_wait_max_seconds:
        raise ConfigurationError("Minimum decision wait exceeds maximum")
    return config


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ConfigurationError("Settings contain a duplicate field")
        result[key] = value
    return result


def load_config(path: str | Path) -> LocalConfig:
    try:
        with Path(path).open("rb") as file:
            contents = file.read(_MAX_CONFIG_BYTES + 1)
    except OSError:
        raise ConfigurationError("Cannot read the local settings file") from None
    if len(contents) > _MAX_CONFIG_BYTES:
        raise ConfigurationError("The local settings file is too large")
    try:
        data = json.loads(contents.decode("utf-8"), object_pairs_hook=_unique_object)
    except ConfigurationError:
        raise
    except (ValueError, RecursionError):
        raise ConfigurationError("Local settings must be valid UTF-8 JSON") from None
    return parse_config(data)


class DiscordToken:
    """A redacted wrapper; only a transport adapter should unwrap it."""

    __slots__ = ("__value",)

    def __init__(self, value: str) -> None:
        self.__value = value

    def __repr__(self) -> str:
        return "DiscordToken(<redacted>)"

    __str__ = __repr__

    def __reduce_ex__(self, protocol: int) -> object:
        raise TypeError("Discord tokens cannot be serialized")

    def reveal_for_transport(self) -> str:
        return self.__value


class CredentialProvider(Protocol):
    def read(self, identifier: str) -> str | None:
        """Return the value for one explicitly selected credential slot."""


class EnvironmentCredentialProvider:
    def __init__(self, variables: Mapping[str, str]) -> None:
        self._variables = variables

    def read(self, identifier: str) -> str | None:
        if identifier != _ENV_TOKEN:
            return None
        return self._variables.get(_ENV_TOKEN)


def resolve_discord_token(
    config: LocalConfig,
    *,
    os_store: CredentialProvider | None = None,
    environment: CredentialProvider | None = None,
) -> DiscordToken:
    if config.credential_provider == "os_store":
        selected, identifier = os_store, _OS_SLOT
    elif config.credential_provider == "environment":
        selected, identifier = environment, _ENV_TOKEN
    else:
        raise CredentialError("Discord credential provider is unavailable")
    if selected is None:
        raise CredentialError("Discord credential provider is unavailable")
    try:
        secret = selected.read(identifier)
    except Exception:
        # Third-party provider diagnostics can contain secrets.
        raise CredentialError("Discord credential provider failed") from None
    if not isinstance(secret, str) or not secret or not secret.isascii() or not secret.isprintable() or any(
        character.isspace() for character in secret
    ):
        raise CredentialError("Discord credential is missing or invalid")
    return DiscordToken(secret)

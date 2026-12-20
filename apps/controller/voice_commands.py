"""Local dispatch of explicit voice commands; no Discord or network dependency."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol, TypeGuard


class VoicePort(Protocol):
    def join(self, channel_id: str) -> bool: ...

    def leave(self) -> None: ...

    def pause(self) -> None: ...

    def resume(self) -> None: ...


@dataclass(frozen=True, slots=True)
class VoiceCommand:
    """Must be built from verified interaction metadata by the future adapter."""

    action: str
    guild_id: str
    actor_id: str
    actor_voice_channel_id: str | None = None


@dataclass(frozen=True, slots=True)
class _Session:
    guild_id: str
    channel_id: str
    paused: bool = False


def _valid_id(value: object) -> TypeGuard[str]:
    return type(value) is str and 0 < len(value) <= 128 and value.isascii() and value.isprintable() and value.strip() == value


class VoiceCommands:
    """Serialize calls on the controller; the speech port still enforces consent."""

    def __init__(
        self, port: VoicePort, *, is_allowed: Callable[[VoiceCommand], bool] | None = None
    ) -> None:
        self._port = port
        self._is_allowed = is_allowed
        self._session: _Session | None = None

    def dispatch(self, command: VoiceCommand) -> str:
        """Return a Japanese-UI-independent result code, without sending messages."""
        action = command.action
        if action not in ("join", "leave", "pause", "resume"):
            return "unsupported"
        if not _valid_id(command.guild_id) or not _valid_id(command.actor_id):
            return "denied"
        if self._is_allowed is None or self._is_allowed(command) is not True:
            return "denied"

        session = self._session
        if action == "join":
            if session is not None:
                return "busy"
            channel_id = command.actor_voice_channel_id
            if not _valid_id(channel_id):
                return "voice-channel-required"
            if self._port.join(channel_id) is not True:
                return "join-unavailable"
            self._session = _Session(command.guild_id, channel_id)
            return "joined"

        if session is None:
            return "inactive"
        if session.guild_id != command.guild_id:
            return "denied"
        if action == "leave":
            self._port.leave()
            self._session = None
            return "left"
        if action == "pause":
            if session.paused:
                return "already-paused"
            self._port.pause()
            self._session = _Session(session.guild_id, session.channel_id, paused=True)
            return "paused"
        if command.actor_voice_channel_id != session.channel_id:
            return "active-voice-channel-required"
        if not session.paused:
            return "already-active"
        self._port.resume()
        self._session = _Session(session.guild_id, session.channel_id)
        return "resumed"

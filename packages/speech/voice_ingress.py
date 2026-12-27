from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeGuard


def _valid_id(value: object) -> TypeGuard[str]:
    return type(value) is str and 0 < len(value) <= 128 and value.strip() == value


@dataclass(frozen=True, slots=True)
class CapturePermit:
    """An in-process handle containing no audio, for one identified speaker."""

    channel_id: str
    speaker_id: str


class VoiceIngress:
    """Synchronous consent gate; the injected ASR callback owns any downstream work.

    Only call this from one controller execution context. Discord mapping and
    user authentication belong to the future adapter, not this class.
    """

    def __init__(self, forward_to_asr: Callable[[str, int, bytes], None]) -> None:
        self._forward = forward_to_asr
        self._channel: str | None = None
        self._paused = False
        self._consented: set[str] = set()
        self._permits: dict[str, CapturePermit] = {}

    def join(self, channel_id: str) -> bool:
        """An explicit controller command. Duplicate joins do not change state."""
        if self._channel is not None or not _valid_id(channel_id):
            return False
        self._channel = channel_id
        return True

    def leave(self) -> None:
        self._paused = False
        self._channel = None
        self._consented.clear()
        self._permits.clear()

    def pause(self) -> None:
        if self._channel is not None:
            self._paused = True
            self._permits.clear()

    def resume(self) -> None:
        if self._channel is not None:
            self._paused = False

    def set_speech_consent(self, channel_id: str, speaker_id: str, granted: bool) -> bool:
        """The adapter must derive speaker_id from the participant's own interaction."""
        if self._channel is None or self._channel != channel_id or not _valid_id(speaker_id):
            return False
        if granted is True:
            self._consented.add(speaker_id)
        elif granted is False:
            self._consented.discard(speaker_id)
            self._permits.pop(speaker_id, None)
        else:
            return False
        return True

    def begin_capture(
        self, channel_id: str, speaker_id: str | None, *, is_bot: bool | None
    ) -> CapturePermit | None:
        """Start only once speaker mapping and human status are known and trusted."""
        if (
            self._channel is None
            or self._paused
            or self._channel != channel_id
            or is_bot is not False
            or not _valid_id(speaker_id)
            or speaker_id not in self._consented
        ):
            return None
        permit = CapturePermit(channel_id, speaker_id)
        self._permits[speaker_id] = permit
        return permit

    def end_capture(self, permit: CapturePermit) -> None:
        if self._permits.get(permit.speaker_id) is permit:
            del self._permits[permit.speaker_id]

    def is_capture_current(self, permit: CapturePermit | None) -> bool:
        """Identity check for a synchronous callback returning after reentry."""
        return (
            isinstance(permit, CapturePermit)
            and _valid_id(permit.speaker_id)
            and not self._paused
            and self._channel == permit.channel_id
            and permit.speaker_id in self._consented
            and self._permits.get(permit.speaker_id) is permit
        )

    def receive(self, permit: CapturePermit | None, timestamp_ms: int, frame: bytes) -> bool:
        """Forward immediately or drop; no audio copy, queue, log or file is kept here."""
        if (
            not self.is_capture_current(permit)
            or type(timestamp_ms) is not int
            or timestamp_ms < 0
            or type(frame) is not bytes
            or not frame
        ):
            return False
        assert isinstance(permit, CapturePermit)  # narrowed by the current-capture check
        self._forward(permit.speaker_id, timestamp_ms, frame)
        return True

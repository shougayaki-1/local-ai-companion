"""Bounded, consent-scoped context for one live Controller session."""

from __future__ import annotations

from dataclasses import dataclass

DEFAULT_TURNS = 40
MAX_TEXT_CHARS = 1_000
MAX_SPEAKERS = 256


@dataclass(frozen=True, slots=True)
class ConsentStamp:
    """Internal identity of the consent in effect when input was received."""

    session: int
    revision: int
    speaker_id: str


@dataclass(frozen=True, slots=True)
class Turn:
    speaker_id: str
    occurred_ns: int
    text: str


class ShortTermMemory:
    """Single-event-loop buffer. Has no storage or external calls."""

    def __init__(self, capacity: int = DEFAULT_TURNS) -> None:
        if type(capacity) is not int or not 1 <= capacity <= DEFAULT_TURNS:
            raise ValueError("capacity must be an integer from 1 through 40")
        self._capacity = capacity
        self._session: int | None = None
        self._generation = 0
        self._revision = 0
        self._consent: dict[str, ConsentStamp] = {}
        self._turns: list[Turn] = []

    def start(self) -> int:
        """Start a new session and discard every previous turn and consent stamp."""
        self._turns.clear()
        self._consent.clear()
        self._generation += 1
        self._session = self._generation
        return self._session

    def _active(self, session: int) -> bool:
        return type(session) is int and self._session == session

    def leave(self, session: int) -> None:
        if not self._active(session):
            return
        self._session = None
        self._turns.clear()
        self._consent.clear()

    def grant(self, session: int, speaker_id: str, *, is_bot: bool) -> ConsentStamp | None:
        """Called only after trusted local consent was confirmed by the Controller."""
        if not self._active(session) or is_bot is not False or not isinstance(speaker_id, str):
            return None
        if not speaker_id.strip() or len(speaker_id) > 128:
            return None
        if speaker_id in self._consent:
            return self._consent[speaker_id]
        if len(self._consent) >= MAX_SPEAKERS:
            return None
        self._revision += 1
        stamp = ConsentStamp(session, self._revision, speaker_id)
        self._consent[speaker_id] = stamp
        return stamp

    def revoke(self, session: int, speaker_id: str) -> None:
        if not self._active(session):
            return
        self._consent.pop(speaker_id, None)
        self._turns = [turn for turn in self._turns if turn.speaker_id != speaker_id]

    def append(
        self, stamp: ConsentStamp | None, *, occurred_ns: int, text: str, is_bot: bool,
    ) -> bool:
        """Add a turn only if its captured consent stamp remains current."""
        if not isinstance(stamp, ConsentStamp) or is_bot is not False or not self._active(stamp.session):
            return False
        if self._consent.get(stamp.speaker_id) is not stamp:
            return False
        if type(occurred_ns) is not int or occurred_ns < 0:
            return False
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT_CHARS:
            return False
        self._turns.append(Turn(stamp.speaker_id, occurred_ns, text))
        self._turns.sort(key=lambda turn: turn.occurred_ns)
        del self._turns[:-self._capacity]
        return True

    def context(self, session: int) -> tuple[Turn, ...]:
        """Return structured, untrusted context in capture-time order."""
        return tuple(self._turns) if self._active(session) else ()

"""Manual-session scheduling for LLM decisions, not messages or background jobs."""

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from random import randint
from time import monotonic


class DecisionReason(StrEnum):
    ADDRESSED = "addressed"
    AUTONOMOUS = "autonomous"


@dataclass(frozen=True, slots=True)
class DecisionRequest:
    reason: DecisionReason


class SpeechSchedule:
    """Poll from the controller; a returned request never forces a reply.

    Inputs describe the current turn. Callers can retain an unanswered direct
    address while a person is speaking or a decision is in flight.
    """

    def __init__(
        self,
        *,
        initiative: int = 50,
        interval: tuple[int, int] = (30, 180),
        clock: Callable[[], float] = monotonic,
        draw: Callable[[int, int], int] = randint,
    ) -> None:
        if type(initiative) is not int or not 0 <= initiative <= 100:
            raise ValueError("initiative must be an integer from 0 to 100")
        lo, hi = interval
        if type(lo) is not int or type(hi) is not int or not 0 < lo <= hi:
            raise ValueError("interval must contain two positive seconds in order")
        self._initiative = initiative
        self._interval = interval
        self._clock = clock
        self._draw = draw
        self._joined = False
        self._paused = False
        self._due = 0.0
        self._pending: DecisionRequest | None = None

    def _rearm(self, now: float) -> None:
        self._due = now + self._draw(*self._interval)

    def join(self) -> None:
        if not self._joined:
            self._joined = True
            self._paused = False
            self._rearm(self._clock())

    def leave(self) -> None:
        self._joined = False
        self._paused = False
        self._pending = None

    def pause(self) -> None:
        if self._joined:
            self._paused = True
            self._pending = None

    def resume(self) -> None:
        if self._joined and self._paused:
            self._paused = False
            self._rearm(self._clock())

    def topic_changed(self) -> None:
        """Invalidate any outstanding decision for the previous topic."""
        self._pending = None
        if self._joined and not self._paused:
            self._rearm(self._clock())

    def request(
        self, *, addressed: bool = False, speaking: bool = False, fresh: bool = True
    ) -> DecisionRequest | None:
        if not self._joined or self._paused or speaking or not fresh or self._pending is not None:
            return None
        now = self._clock()
        if addressed:
            reason = DecisionReason.ADDRESSED
        elif now >= self._due:
            if self._initiative == 0 or self._draw(1, 100) > self._initiative:
                self._rearm(now)
                return None
            reason = DecisionReason.AUTONOMOUS
        else:
            return None
        self._rearm(now)
        self._pending = DecisionRequest(reason)
        return self._pending

    def finish(
        self, request: DecisionRequest | None, *, speaking: bool = False, fresh: bool = True
    ) -> bool:
        """Return whether this decision is still usable, never whether to post."""
        if request is None or request is not self._pending:
            return False
        self._pending = None
        return self._joined and not self._paused and fresh and not speaking

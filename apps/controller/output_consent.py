"""Controller-only synthetic output policy. No Discord send adapter."""
from collections.abc import Callable
from dataclasses import dataclass
from packages.memory.short_term import Turn


@dataclass(frozen=True, slots=True)
class OutputRoute:
    guild_id: str
    voice_id: str
    text_id: str
    audience_generation: int


class OutputConsent:
    """Separate opt-in from speech consent, pinned to one exact audience route.

    `resolve` is a trusted current authorization lookup, not channel-name
    discovery and not model data. New audience generation invalidates every
    previous grant. The callback runs after reasoning and must not yield.
    """
    def __init__(self, route: OutputRoute, resolve: Callable[[], OutputRoute | None]):
        if (type(route) is not OutputRoute or route.text_id == route.voice_id
                or not all(type(v) is str and v.isascii() and v.isdecimal() and bool(v) and v[0] != "0"
                           and len(v) <= 20 and 0 < int(v) < 2**64
                           for v in (route.guild_id, route.voice_id, route.text_id))
                or type(route.audience_generation) is not int or route.audience_generation < 0):
            raise ValueError('distinct approved text route required')
        self._route = route
        self._resolve = resolve
        self._granted: set[str] = set()
        self._revision = 0
        self._invalidated = False
        self._source_guard: Callable[[tuple[Turn, ...]], bool] | None = None

    def bind_source_guard(self, guard: Callable[[tuple[Turn, ...]], bool]) -> None:
        if self._source_guard is not None:
            raise ValueError("output policy already bound")
        self.clear()
        self._source_guard = guard

    def clear(self) -> None:
        self._revision += 1
        self._granted.clear()

    def matches(self, guild_id: str, voice_id: str) -> bool:
        return guild_id == self._route.guild_id and voice_id == self._route.voice_id

    def _current(self) -> bool:
        revision = self._revision
        if self._invalidated:
            return False
        try:
            current = self._resolve()
        except Exception:
            current = None
        if current != self._route:
            self.clear()
            self._invalidated = True
            return False
        return self._revision == revision

    def set(self, speaker: str, granted: bool) -> bool:
        # The caller must authenticate speaker's own interaction.
        if type(speaker) is not str or not speaker or len(speaker)>128 or type(granted) is not bool:
            return False
        if granted is False:
            self._revision += 1
            self._granted.discard(speaker)
            return True
        if not self._current() or len(self._granted)>=32 and speaker not in self._granted:
            return False
        self._revision += 1
        self._granted.add(speaker)
        return True

    def __call__(self, voice_id: str, context: tuple[Turn, ...]) -> tuple[str, int] | None:
        revision = self._revision
        if (not self._current() or voice_id != self._route.voice_id or not context
                or self._source_guard is None or not self._source_guard(context)
                or self._revision != revision
                or any(turn.speaker_id not in self._granted for turn in context)):
            return None
        return self._route.text_id, revision

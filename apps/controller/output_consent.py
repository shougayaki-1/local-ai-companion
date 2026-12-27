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
        if (route.text_id == route.voice_id or not route.text_id.isascii() or not route.text_id.isdecimal()
                or not 1 <= len(route.text_id) <= 20 or type(route.audience_generation) is not int):
            raise ValueError('distinct approved text route required')
        self._route = route
        self._resolve = resolve
        self._granted: set[str] = set()
        self._revision = 0

    def set(self, speaker: str, granted: bool) -> bool:
        # The caller must authenticate speaker's own interaction.
        if type(speaker) is not str or not speaker or len(speaker)>128 or type(granted) is not bool:
            return False
        if granted is False:
            self._revision += 1
            self._granted.discard(speaker)
            return True
        if self._resolve() != self._route or len(self._granted)>=32 and speaker not in self._granted:
            return False
        self._revision += 1
        self._granted.add(speaker)
        return True

    def __call__(self, voice_id: str, context: tuple[Turn, ...]) -> tuple[str, int] | None:
        if (self._resolve() != self._route or voice_id != self._route.voice_id or not context
                or any(turn.speaker_id not in self._granted for turn in context)):
            return None
        return self._route.text_id, self._revision

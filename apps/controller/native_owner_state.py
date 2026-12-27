"""Concrete single-context owner snapshot for synthetic native receive.

A future authenticated gateway must own all connection/membership/audience
mutations through this object *before* changing native state. Reads perform
no callback, I/O, native property access or user-defined equality. This does
not authenticate the gateway or supply real Discord event provenance.
"""
from dataclasses import dataclass
from typing import Protocol


class Stats(Protocol):
    successes: int
    failures: int
    passthroughs: int


class DaveSession(Protocol):
    ready: bool
    epoch: int | None
    channel_id: int
    def can_passthrough(self, user_id: int) -> bool: ...
    def get_decryption_stats(self, user_id: int, media_type: object) -> Stats | None: ...
    def decrypt(self, user_id: int, media_type: object, packet: bytes) -> bytes: ...


@dataclass(frozen=True, slots=True, eq=False)
class FreshSession:
    """Exclusive owner receipt: first established epoch, never reset/rekeyed."""
    native: DaveSession
    generation: int


@dataclass(frozen=True, slots=True)
class MemberBinding:
    guild_id: int
    voice_id: int
    user_id: int
    ssrc: int
    generation: int
    is_bot: bool


@dataclass(frozen=True, slots=True)
class OutputRoute:
    guild_id: str
    voice_id: str
    text_id: str
    audience_generation: int


@dataclass(frozen=True, slots=True, eq=False)
class OwnerSnapshot:
    generation: int
    fresh: FreshSession | None
    bindings: tuple[MemberBinding, ...]
    route: OutputRoute | None


class NativeOwnerState:
    """Single controller-owned immutable state, no effectful read providers.

    Supply trusted authenticated inputs only. Every mutation, including a
    revoke/regrant restoring identical data, replaces the snapshot. No
    transitions can occur out of band; real native event ownership is pending.
    """
    def __init__(self) -> None:
        self._snapshot = OwnerSnapshot(0, None, (), None)
        self._last_fresh_generation = -1
        self._last_route_generation = -1
        self._member_generations: dict[int, int] = {}

    def snapshot(self) -> OwnerSnapshot:
        return self._snapshot

    def _replace(self, fresh: FreshSession | None, bindings: tuple[MemberBinding, ...], route: OutputRoute | None) -> None:
        self._snapshot = OwnerSnapshot(self._snapshot.generation + 1, fresh, bindings, route)

    def set_fresh(self, fresh: FreshSession | None) -> None:
        if fresh is not None:
            if type(fresh) is not FreshSession or type(fresh.generation) is not int or fresh.generation <= self._last_fresh_generation:
                raise ValueError('fresh session generation must increase')
            self._last_fresh_generation = fresh.generation
        self._replace(fresh, self._snapshot.bindings, self._snapshot.route)

    def set_member(self, ssrc: int, binding: MemberBinding | None) -> None:
        if type(ssrc) is not int or not 0 < ssrc < 2**32:
            raise ValueError('invalid SSRC')
        bindings = tuple(b for b in self._snapshot.bindings if b.ssrc != ssrc)
        if binding is not None:
            if (type(binding) is not MemberBinding or type(binding.ssrc) is not int or binding.ssrc != ssrc
                    or any(type(v) is not int or not 0 < v < 2**64 for v in (binding.guild_id, binding.voice_id, binding.user_id))
                    or type(binding.is_bot) is not bool or type(binding.generation) is not int
                    or binding.generation <= self._member_generations.get(ssrc, -1)
                    or len(bindings) >= 32 or (ssrc not in self._member_generations and len(self._member_generations)>=256)):
                raise ValueError('invalid or stale member binding')
            self._member_generations[ssrc] = binding.generation
            bindings += (binding,)
        self._replace(self._snapshot.fresh, bindings, self._snapshot.route)

    def set_route(self, route: OutputRoute | None) -> None:
        if route is not None:
            if (type(route) is not OutputRoute or type(route.audience_generation) is not int
                    or route.audience_generation <= self._last_route_generation
                    or any(type(v) is not str or not v.isascii() or not v.isdecimal() or not 1 <= len(v) <=20
                           or v[0]=='0' or not 0 < int(v) < 2**64 for v in (route.guild_id, route.voice_id, route.text_id))
                    or route.voice_id == route.text_id):
                raise ValueError('invalid or stale audience route')
            self._last_route_generation = route.audience_generation
        self._replace(self._snapshot.fresh, self._snapshot.bindings, route)

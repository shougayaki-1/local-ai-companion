"""Dedicated pre-jitter receive boundary, synthetic native proof only.

All trusted lifecycle, consent, identity and native operations run serialized
on one controller context. A real gateway owner is not implemented. In
particular the fresh native session receipt is supplied by the owner that
created and exclusively controlled an initially inactive native session.
"""
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from apps.controller.decoded_voice_conversation import DecodedVoiceConversation
from apps.controller.output_consent import OutputConsent
from packages.speech.decoded_pcm import FRAME_BYTES
from packages.memory.short_term import Turn
from packages.speech.voice_ingress import CapturePermit

MAX_SOURCES = 8
MAX_QUEUE = 32
MAX_OPUS_BYTES = 4000
OPUS_SILENCE = b'\xf8\xff\xfe'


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


class Decoder(Protocol):
    def decode(self, data: bytes, *, fec: bool) -> bytes: ...


@dataclass(frozen=True, slots=True)
class FreshSession:
    """Trusted synthetic factory receipt, not per-packet cryptographic epoch proof.

    Native davey may accept a historical ratchet. This receipt must originate
    from exclusive ownership of a newly created session, first MLS epoch=1,
    no reset/reinit/rekey/transition. The upstream real owner is unimplemented.
    `generation` changes before *any* transition, even if epoch returns to 1.
    """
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
class _Admission:
    binding: MemberBinding
    grant: tuple[int, int]


@dataclass(slots=True)
class _Source:
    admission: _Admission
    permit: CapturePermit
    decoder: Decoder


class StrictNativeVoice:
    """No generic recorder, input buffering before consent, or actual output.

    Call only with authenticated transport ciphertext and a trusted owner of
    fresh native session/identity receipts. Real transport is not wired.
    """
    def __init__(self, *, flow: DecodedVoiceConversation, guild_id: int, voice_id: int,
                 resolve: Callable[[int], MemberBinding | None],
                 fresh_session: FreshSession,
                 current_fresh_session: Callable[[], FreshSession | None],
                 audio_media_type: object, new_decoder: Callable[[], Decoder],
                 output_consent: OutputConsent) -> None:
        if (type(output_consent) is not OutputConsent or type(fresh_session) is not FreshSession
                or type(fresh_session.generation) is not int or fresh_session.generation < 0
                or type(guild_id) is not int or not 0 < guild_id < 2**64
                or type(voice_id) is not int or not 0 < voice_id < 2**64):
            raise ValueError('explicit strict synthetic scope required')
        self._flow = flow
        self._guild = guild_id
        self._voice = voice_id
        self._policy = output_consent
        self._lifecycle = flow.strict_lifecycle(str(guild_id), str(voice_id), output_consent)
        if self._lifecycle is None:
            raise ValueError('joined strict flow with same output policy required')
        self._resolve = resolve
        self._fresh = fresh_session
        self._session = current_fresh_session
        self._media = audio_media_type
        self._new_decoder = new_decoder
        self._sources: dict[int, _Source] = {}
        self._bindings: dict[int, MemberBinding] = {}
        self._queue: deque[tuple[_Source, int, bytes]] = deque()
        self._consent: dict[int, tuple[int, int]] = {}
        self._closed = False
        self._revision = 0
        self._busy = False
        output_consent.bind_source_guard(self._output_current)

    def _output_current(self, context: tuple[Turn, ...]) -> bool:
        revision = self._revision
        for speaker in {turn.speaker_id for turn in context}:
            matches = [b for b in self._bindings.values() if str(b.user_id) == speaker]
            if len(matches) != 1:
                return False
            binding = matches[0]
            grant = self._consent.get(binding.user_id)
            if grant is None or not self._valid(_Admission(binding, grant), revision):
                return False
        return self._live() and self._revision == revision

    def _live(self) -> bool:
        return (not self._closed and self._flow.strict_lifecycle(str(self._guild), str(self._voice), self._policy) == self._lifecycle)

    def _grant(self, user_id: int) -> tuple[int, int] | None:
        if not self._live():
            return None
        return self._flow.strict_grant(str(self._guild), str(self._voice), str(user_id), self._policy)

    def set_speech_consent(self, user_id: int, granted: bool) -> bool:
        # Trusted authenticated actor==user_id, not a voice packet.
        if not self._live() or type(user_id) is not int or not 0 < user_id < 2**64 or type(granted) is not bool:
            return False
        self._revision += 1
        if granted and user_id not in self._consent and len(self._consent) >= 32:
            return False
        if not granted:
            self._consent.pop(user_id, None)
            self._bindings = {k:b for k,b in self._bindings.items() if b.user_id != user_id}
            for ssrc, source in tuple(self._sources.items()):
                if source.admission.binding.user_id == user_id:
                    self._discard(ssrc, source)
        ok = self._flow.set_speech_consent(str(self._voice), str(user_id), granted)
        if granted and ok:
            grant = self._grant(user_id)
            if grant is None:
                return False
            self._consent[user_id] = grant
        return ok

    def _discard(self, ssrc: int, source: _Source) -> None:
        # Never delete a replacement source after a reentrant callback.
        if self._sources.get(ssrc) is source:
            del self._sources[ssrc]
        self._queue = deque(item for item in self._queue if item[0] is not source)
        self._flow.discard_capture(source.permit)

    def invalidate(self, ssrc: int) -> None:
        self._revision += 1
        binding = self._bindings.pop(ssrc, None)
        source = self._sources.get(ssrc)
        if source is not None:
            self._discard(ssrc, source)
            binding = source.admission.binding
        if binding is not None:
            self.set_speech_consent(binding.user_id, False)

    def close(self) -> None:
        if self._closed:
            return
        live = self._live()
        self._closed = True
        self._revision += 1
        if live:
            self._policy.clear()
        for ssrc, source in tuple(self._sources.items()):
            self._discard(ssrc, source)
        self._queue.clear()
        self._bindings.clear()
        if live:
            for user in tuple(self._consent):
                self._flow.set_speech_consent(str(self._voice), str(user), False)
        self._consent.clear()

    def _binding(self, ssrc: int) -> MemberBinding | None:
        if not self._live() or type(ssrc) is not int or not 0 < ssrc < 2**32:
            return None
        binding = self._resolve(ssrc)
        old = self._bindings.get(ssrc)
        if old is not None and old != binding:
            self.invalidate(ssrc)
            return None
        if (type(binding) is not MemberBinding or type(binding.guild_id) is not int
                or type(binding.voice_id) is not int or type(binding.ssrc) is not int
                or binding.guild_id != self._guild or binding.voice_id != self._voice
                or binding.ssrc != ssrc or binding.is_bot is not False
                or type(binding.generation) is not int or binding.generation < 0
                or type(binding.user_id) is not int or not 0 < binding.user_id < 2**64):
            return None
        return binding

    def _native_current(self) -> bool:
        return self._session() is self._fresh and self._native_shape()

    def _native_shape(self) -> bool:
        session = self._fresh.native
        return (session.ready is True
                and type(session.channel_id) is int and session.channel_id == self._voice
                and type(session.epoch) is int and session.epoch == 1)

    def _valid(self, admission: _Admission, revision: int) -> bool:
        binding = admission.binding
        if not self._live() or self._revision != revision:
            return False
        if not self._native_current():
            self.close()
            return False
        if self._binding(binding.ssrc) != binding:
            return False
        if not self._native_shape():
            self.close()
            return False
        current = self._grant(binding.user_id)
        return (self._live() and self._revision == revision and current == admission.grant and self._consent.get(binding.user_id) == admission.grant
                and self._fresh.native.ready is True and self._fresh.native.epoch == 1)

    def _admit(self, ssrc: int, revision: int) -> _Admission | None:
        binding = self._binding(ssrc)
        if binding is None or self._revision != revision:
            return None
        grant = self._grant(binding.user_id)
        if grant is None or self._consent.get(binding.user_id) != grant:
            return None
        admission = _Admission(binding, grant)
        if not self._valid(admission, revision):
            return None
        if ssrc not in self._bindings and (len(self._bindings) >= 32 or any(b.user_id == binding.user_id for b in self._bindings.values())):
            return None
        self._bindings[ssrc] = binding
        return admission

    def receive(self, ssrc: int, timestamp_ms: int, verified_encrypted_payload: bytes) -> bool:
        if self._busy:
            return False
        self._busy = True
        revision = self._revision
        try:
            if (type(timestamp_ms) is not int or not 0 <= timestamp_ms <= 2**53
                    or type(verified_encrypted_payload) is not bytes
                    or not 3 < len(verified_encrypted_payload) <= MAX_OPUS_BYTES or len(self._queue) >= MAX_QUEUE):
                return False
            admission = self._admit(ssrc, revision)
            if admission is None:
                return False
            binding = admission.binding
            session = self._fresh.native
            if session.can_passthrough(binding.user_id) is not False or not self._valid(admission, revision):
                return False
            before = session.get_decryption_stats(binding.user_id, self._media)
            if before is None:
                return False
            previous = (before.successes, before.failures, before.passthroughs)
            if any(type(n) is not int or not 0 <= n < 2**32-1 for n in previous) or not self._valid(admission, revision):
                return False
            opus = session.decrypt(binding.user_id, self._media, verified_encrypted_payload)
            if not self._valid(admission, revision):
                return False
            after = session.get_decryption_stats(binding.user_id, self._media)
            if (after is None or (after.successes, after.failures, after.passthroughs) != (previous[0]+1, previous[1], previous[2])
                    or session.can_passthrough(binding.user_id) is not False or not self._valid(admission, revision)
                    or type(opus) is not bytes or not 3 < len(opus) <= MAX_OPUS_BYTES or opus == OPUS_SILENCE):
                return False
            source = self._sources.get(ssrc)
            if source is not None and (source.admission != admission or not self._flow.strict_capture_current(source.permit)):
                self._discard(ssrc, source)
                return False
            if source is None:
                if len(self._sources) >= MAX_SOURCES:
                    return False
                decoder = self._new_decoder()
                if not self._valid(admission, revision):
                    return False
                permit = self._flow.begin_capture(str(self._voice), str(binding.user_id), is_bot=False)
                if permit is None:
                    return False
                source = _Source(admission, permit, decoder)
                self._sources[ssrc] = source
            if not self._valid(admission, revision) or not self._flow.strict_capture_current(source.permit):
                return False
            pcm = source.decoder.decode(opus, fec=False)
            if (type(pcm) is not bytes or len(pcm) != FRAME_BYTES or not self._valid(admission, revision)
                    or self._sources.get(ssrc) is not source or not self._flow.strict_capture_current(source.permit)):
                return False
            self._queue.append((source, timestamp_ms, pcm))
            return True
        except Exception:
            self.close()
            return False
        finally:
            self._busy = False
            if not self._live():
                self.close()

    def _source_current(self, source: _Source, revision: int) -> bool:
        binding = source.admission.binding
        return (self._valid(source.admission, revision)
                and self._fresh.native.can_passthrough(binding.user_id) is False
                and self._valid(source.admission, revision)
                and self._sources.get(binding.ssrc) is source and self._flow.strict_capture_current(source.permit))

    def drain_one(self) -> bool:
        if not self._live():
            self.close()
            return False
        if self._busy or not self._queue:
            return False
        self._busy = True
        source, timestamp, frame = self._queue.popleft()
        binding = source.admission.binding
        revision = self._revision
        try:
            if not self._source_current(source, revision):
                self._discard(binding.ssrc, source)
                return False
            accepted = self._flow.receive_pcm(source.permit, timestamp, frame, channel_id=str(self._voice),
                                              speaker_id=str(binding.user_id), is_bot=False)
            if not self._source_current(source, revision):
                self.close()
                return False
            return accepted
        except Exception:
            self.close()
            return False
        finally:
            self._busy = False

    def finish(self, ssrc: int) -> bool:
        if not self._live():
            self.close()
            return False
        if self._busy:
            return False
        self._busy = True
        revision = self._revision
        source = self._sources.get(ssrc)
        try:
            if source is None or not self._source_current(source, revision) or any(item[0] is source for item in self._queue):
                return False
            self._flow.finish_capture(source.permit, channel_id=str(self._voice),
                                      speaker_id=str(source.admission.binding.user_id), is_bot=False)
            if self._sources.get(ssrc) is source:
                del self._sources[ssrc]
            if not self._valid(source.admission, revision):
                self.close()
                return False
            return True
        except Exception:
            self.close()
            return False
        finally:
            self._busy = False

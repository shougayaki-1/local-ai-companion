"""Dedicated pre-jitter DAVE/Opus receive boundary; no live transport installed.

The caller must serialize *all* trusted gateway mutations/admission/draining on
one controller context. Never call from Pycord's ordinary Sink/router threads.
Only transport-AEAD-verified RTP payloads may reach receive(). This class owns
no socket, native session creation, Discord token, microphone or file sink.
"""
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from apps.controller.decoded_voice_conversation import DecodedVoiceConversation
from packages.speech.decoded_pcm import FRAME_BYTES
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
class MemberBinding:
    """Trusted current gateway membership, not data extracted from RTP payload."""
    guild_id: int
    voice_id: int
    user_id: int
    ssrc: int
    generation: int
    is_bot: bool


@dataclass(slots=True)
class _Source:
    binding: MemberBinding
    permit: CapturePermit
    decoder: Decoder
    session: DaveSession
    epoch: int


class StrictNativeVoice:
    """Resolve before native decrypt; deliver only fresh authenticated PCM.

    `resolve` must derive MemberBinding from trusted gateway+current guild
    membership, including mapping-generation increment on *every* invalidation.
    This boundary fails closed if the trusted mapping changes. The dedicated
    native session and decoder must not be used by Pycord's generic recorder.
    All output is still #72's explicitly injected fake sink.
    """
    def __init__(self, *, flow: DecodedVoiceConversation, guild_id: int, voice_id: int,
                 resolve: Callable[[int], MemberBinding | None],
                 dave_session: Callable[[], DaveSession | None], audio_media_type: object,
                 new_decoder: Callable[[], Decoder]) -> None:
        self._flow = flow
        self._guild = guild_id
        self._voice = voice_id
        self._resolve = resolve
        self._session = dave_session
        self._media = audio_media_type
        self._new_decoder = new_decoder
        self._sources: dict[int, _Source] = {}
        self._bindings: dict[int, MemberBinding] = {}
        self._queue: deque[tuple[_Source, DaveSession, int, int, bytes]] = deque()
        self._consent: set[int] = set()
        self._closed = False
        self._session_generation: tuple[DaveSession, int] | None = None

    def set_speech_consent(self, user_id: int, granted: bool) -> bool:
        # Caller must establish authenticated actor==user_id; operator join is
        # never consent. Revocation is processed before any subsequent drain.
        if self._closed or type(user_id) is not int or not 0 < user_id < 2**64 or type(granted) is not bool:
            return False
        if granted and len(self._consent) >= 32 and user_id not in self._consent:
            return False
        if not granted:
            self._consent.discard(user_id)
            self._bindings = {ssrc: b for ssrc, b in self._bindings.items() if b.user_id != user_id}
            for ssrc, source in tuple(self._sources.items()):
                if source.binding.user_id == user_id:
                    self._discard(ssrc, revoke=False)
        ok = self._flow.set_speech_consent(str(self._voice), str(user_id), granted)
        if ok and granted:
            self._consent.add(user_id)
        return ok

    def _discard(self, ssrc: int, *, revoke: bool = True) -> None:
        binding = self._bindings.pop(ssrc, None) if revoke else None
        source = self._sources.pop(ssrc, None)
        if source is not None:
            self._queue = deque(item for item in self._queue if item[0] is not source)
            self._flow.discard_capture(source.permit)
        if revoke and (binding is not None or source is not None):
            self.set_speech_consent((binding if binding is not None else source.binding).user_id, False)

    def invalidate(self, ssrc: int) -> None:
        """Trusted gateway invalidation occurs before remap/disconnect/drain."""
        self._discard(ssrc)

    def close(self) -> None:
        for user in tuple(self._consent):
            self.set_speech_consent(user, False)
        self._queue.clear()
        self._closed = True

    def _fresh_session(self, session: DaveSession | None) -> bool:
        if (session is None or session.ready is not True or session.channel_id != self._voice
                or type(session.epoch) is not int or session.epoch < 1):
            self.close()
            return False
        old = self._session_generation
        if old is not None and (old[0] is not session or old[1] != session.epoch):
            self.close()
            return False
        self._session_generation = (session, session.epoch)
        return True

    def _binding(self, ssrc: int) -> MemberBinding | None:
        if self._closed or type(ssrc) is not int or not 0 < ssrc < 2**32:
            return None
        binding = self._resolve(ssrc)
        old = self._bindings.get(ssrc)
        if old is not None and old != binding:
            self._discard(ssrc)
        if (type(binding) is not MemberBinding or binding.guild_id != self._guild
                or binding.voice_id != self._voice or binding.ssrc != ssrc or binding.is_bot is not False
                or type(binding.generation) is not int or binding.generation < 0
                or type(binding.user_id) is not int or binding.user_id not in self._consent):
            return None
        return binding

    def receive(self, ssrc: int, timestamp_ms: int, verified_encrypted_payload: bytes) -> bool:
        """No plaintext fallback, FEC recovery, default sink or unbounded queue."""
        try:
            binding = self._binding(ssrc)
            if (binding is None or type(timestamp_ms) is not int or not 0 <= timestamp_ms <= 2**53
                    or type(verified_encrypted_payload) is not bytes
                    or not 3 < len(verified_encrypted_payload) <= MAX_OPUS_BYTES or len(self._queue) >= MAX_QUEUE):
                return False
            if ssrc not in self._bindings and (len(self._bindings) >= 32 or any(b.user_id == binding.user_id for b in self._bindings.values())):
                return False
            self._bindings[ssrc] = binding
            session = self._session()
            if not self._fresh_session(session):
                return False
            assert session is not None
            if session.can_passthrough(binding.user_id) is not False:
                return False
            epoch = session.epoch
            before = session.get_decryption_stats(binding.user_id, self._media)
            if before is None:
                return False
            previous = (before.successes, before.failures, before.passthroughs)
            if any(type(n) is not int or not 0 <= n < 2**32-1 for n in previous):
                return False
            opus = session.decrypt(binding.user_id, self._media, verified_encrypted_payload)
            after = session.get_decryption_stats(binding.user_id, self._media)
            if (after is None or (after.successes, after.failures, after.passthroughs) != (previous[0]+1, previous[1], previous[2])
                    or session is not self._session() or session.ready is not True or session.epoch != epoch
                    or session.can_passthrough(binding.user_id) is not False or self._binding(ssrc) != binding
                    or type(opus) is not bytes or not 3 < len(opus) <= MAX_OPUS_BYTES or opus == OPUS_SILENCE):
                return False
            source = self._sources.get(ssrc)
            if source is not None and (source.session is not session or source.epoch != epoch):
                self._discard(ssrc)
                return False
            if source is None:
                if len(self._sources) >= MAX_SOURCES or any(s.binding.user_id == binding.user_id for s in self._sources.values()):
                    return False
                decoder = self._new_decoder()
                permit = self._flow.begin_capture(str(self._voice), str(binding.user_id), is_bot=False)
                if permit is None:
                    return False
                source = _Source(binding, permit, decoder, session, epoch)
                self._sources[ssrc] = source
            # Pycord Opus.Decoder.decode(data, fec=False) directly, not its
            # PacketDecoder._decode_packet wrapper that turns errors into PLC.
            pcm = source.decoder.decode(opus, fec=False)
            if (self._sources.get(ssrc) is not source or type(pcm) is not bytes or len(pcm) != FRAME_BYTES or self._binding(ssrc) != binding
                    or session is not self._session() or session.ready is not True or session.epoch != epoch):
                return False
            if len(self._queue) >= MAX_QUEUE:
                return False
            self._queue.append((source, session, epoch, timestamp_ms, pcm))
            return True
        except Exception:
            # Native/mapping/decoder failure is not a frame or a PLC request.
            if type(ssrc) is int:
                self._discard(ssrc)
            return False

    def drain_one(self) -> bool:
        if not self._queue or self._closed:
            return False
        source, session, epoch, timestamp, frame = self._queue.popleft()
        binding = source.binding
        try:
            if (self._binding(binding.ssrc) != binding or self._sources.get(binding.ssrc) is not source
                    or self._session() is not session or session.ready is not True or session.epoch != epoch):
                self._discard(binding.ssrc)
                return False
            return self._flow.receive_pcm(source.permit, timestamp, frame, channel_id=str(self._voice),
                                          speaker_id=str(binding.user_id), is_bot=False)
        except Exception:
            self._discard(binding.ssrc)
            return False

    def finish(self, ssrc: int) -> bool:
        """Verified utterance end only; never infer it from disconnect/drain."""
        source = self._sources.get(ssrc)
        if (source is None or not self._fresh_session(self._session()) or self._binding(ssrc) != source.binding
                or self._session() is not source.session or source.session.ready is not True
                or source.session.epoch != source.epoch
                or any(item[0] is source for item in self._queue)):
            return False
        del self._sources[ssrc]
        self._flow.finish_capture(source.permit, channel_id=str(self._voice),
                                  speaker_id=str(source.binding.user_id), is_bot=False)
        return True

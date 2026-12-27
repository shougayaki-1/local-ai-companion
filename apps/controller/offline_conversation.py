"""Synchronous, injected demonstration of the conversation path; no live adapters."""

from collections.abc import Callable
from dataclasses import dataclass

from apps.controller.voice_commands import VoiceCommand, VoiceCommands
from packages.conversation.discord_text import DiscordTextOutput, PostStatus, TextPost
from packages.memory.short_term import MAX_TEXT_CHARS, ShortTermMemory, Turn
from packages.scheduler.speech_schedule import DecisionReason, SpeechSchedule
from packages.speech.voice_ingress import CapturePermit, VoiceIngress


@dataclass(frozen=True, slots=True)
class MockDecision:
    should_speak: bool
    message: str


class _ConversationPort:
    def __init__(self, conversation: "OfflineConversation") -> None:
        self._session = conversation

    def join(self, channel_id: str) -> bool:
        session = self._session
        if not session._ingress.join(channel_id):
            return False
        session._channel = channel_id
        session._memory_session = session._memory.start()
        session._schedule.join()
        session._revision += 1
        return True

    def leave(self) -> None:
        session = self._session
        session._ingress.leave()
        session._schedule.leave()
        session._channel = None
        if session._memory_session is not None:
            session._memory.leave(session._memory_session)
        session._memory_session = None
        session._revision += 1

    def pause(self) -> None:
        session = self._session
        session._ingress.pause()
        session._schedule.pause()
        session._revision += 1

    def resume(self) -> None:
        session = self._session
        session._ingress.resume()
        session._schedule.resume()
        session._revision += 1


class OfflineConversation:
    """Mock ASR, mock reasoning and fake output supplied by one trusted caller.

    Run in one controller context. Commands and consent are trusted interaction
    metadata, never parsed from transcripts. No persistent memory is written.
    """

    def __init__(
        self,
        *,
        transcribe: Callable[[bytes], str],
        reason: Callable[[tuple[Turn, ...], DecisionReason], MockDecision],
        sink: Callable[[TextPost], bool],
        is_command_allowed: Callable[[VoiceCommand], bool] | None = None,
        schedule: SpeechSchedule | None = None,
        fake_delivery_enabled: bool = False,
        output_channel_for: Callable[[str, tuple[Turn, ...]], tuple[str, int, int] | None] | None = None,
    ) -> None:
        self._transcribe = transcribe
        self._reason = reason
        self._output = DiscordTextOutput(sink)
        self._output_channel_for = output_channel_for
        self._delivery_enabled = fake_delivery_enabled is True
        self._schedule = schedule if schedule is not None else SpeechSchedule()
        self._channel: str | None = None
        self._revision = 0
        self._accepted_turns = 0
        self._memory = ShortTermMemory()
        self._memory_session: int | None = None
        self._receiving_permit: CapturePermit | None = None
        self._ingress = VoiceIngress(self._accept_frame)
        self._commands = VoiceCommands(_ConversationPort(self), is_allowed=is_command_allowed)

    def dispatch(self, command: VoiceCommand) -> str:
        return self._commands.dispatch(command)

    def set_speech_consent(self, channel_id: str, speaker_id: str, granted: bool) -> bool:
        if not self._ingress.set_speech_consent(channel_id, speaker_id, granted):
            return False
        if not granted and self._memory_session is not None:
            self._memory.revoke(self._memory_session, speaker_id)
            self._schedule.topic_changed()
        self._revision += 1
        return True

    def begin_capture(
        self, channel_id: str, speaker_id: str | None, *, is_bot: bool | None
    ) -> CapturePermit | None:
        return self._ingress.begin_capture(channel_id, speaker_id, is_bot=is_bot)

    @property
    def accepted_turns(self) -> int:
        """Monotonic count of accepted ASR turns; no transcript/identity disclosure."""
        return self._accepted_turns

    def is_capture_current(self, permit: CapturePermit) -> bool:
        return self._ingress.is_capture_current(permit)

    def end_capture(self, permit: CapturePermit) -> None:
        self._ingress.end_capture(permit)

    def receive(self, permit: CapturePermit | None, timestamp_ms: int, probe: bytes) -> bool:
        # VoiceIngress forwards synchronously. Keep the exact admitted handle
        # through the callback, including a nested receive during reentry.
        previous = self._receiving_permit
        self._receiving_permit = permit
        try:
            return self._ingress.receive(permit, timestamp_ms, probe)
        finally:
            self._receiving_permit = previous

    def invalidate_pending_decision(self) -> None:
        # Replacing a capture cancels an outstanding conversation decision,
        # but does not falsify another speaker's in-flight ASR permit.
        self._schedule.topic_changed()

    def topic_changed(self) -> None:
        self._revision += 1
        self._schedule.topic_changed()

    def _accept_frame(self, speaker_id: str, timestamp_ms: int, probe: bytes) -> None:
        session = self._memory_session
        permit = self._receiving_permit
        if session is None or permit is None or permit.speaker_id != speaker_id:
            return
        if not self._ingress.is_capture_current(permit):
            return
        # VoiceIngress calls this only after positive human/consent checks.
        stamp = self._memory.grant(session, speaker_id, is_bot=False)
        if stamp is None:
            return
        revision = self._revision
        try:
            transcript = self._transcribe(probe)
        except Exception:
            return
        # A helper may invalidate the local session even during this mock call.
        if (self._revision != revision or not self._ingress.is_capture_current(permit)
                or type(transcript) is not str):
            return
        text = transcript[:MAX_TEXT_CHARS].strip()
        if self._memory.append(stamp, occurred_ns=timestamp_ms * 1_000_000, text=text, is_bot=False):
            self._accepted_turns += 1
            self._revision += 1

    def consider(
        self, *, addressed: bool = False, speaking: bool = False, fresh: bool = True
    ) -> PostStatus | None:
        channel = self._channel
        session = self._memory_session
        if channel is None or session is None:
            return None
        context = self._memory.context(session)
        if not context:
            return None
        revision = self._revision
        def current_context() -> bool:
            return (self._revision == revision and self._channel == channel
                    and self._memory_session == session and self._memory.context(session) == context)
        target = None
        if self._output_channel_for is not None:
            try:
                target = self._output_channel_for(channel, context)
            except Exception:
                return None
            if target is None or not current_context():
                return None
        ticket = self._schedule.request(addressed=addressed, speaking=speaking, fresh=fresh)
        if ticket is None:
            return None
        if not current_context():
            self._schedule.finish(ticket, fresh=False)
            return None
        decision = None
        try:
            decision = self._reason(context, ticket.reason)
        except Exception:
            pass
        finally:
            current = self._schedule.finish(ticket, fresh=self._revision == revision)
        if (
            not current
            or type(decision) is not MockDecision
            or decision.should_speak is not True
            or type(decision.message) is not str
        ):
            return None
        if self._output_channel_for is not None:
            try:
                current_target = self._output_channel_for(channel, context)
            except Exception:
                return None
            if (target is None or current_target != target or type(target) is not tuple or len(target) != 3
                    or type(target[0]) is not str or target[0] == channel or not current_context()):
                return None
            channel = target[0]
        return self._output.post(channel, decision.message[:2000], enabled=self._delivery_enabled)

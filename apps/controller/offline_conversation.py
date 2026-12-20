"""Synchronous, injected demonstration of the conversation path; no live adapters."""

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

from apps.controller.voice_commands import VoiceCommand, VoiceCommands
from packages.conversation.discord_text import DiscordTextOutput, PostStatus, TextPost
from packages.scheduler.speech_schedule import DecisionReason, SpeechSchedule
from packages.speech.voice_ingress import CapturePermit, VoiceIngress


@dataclass(frozen=True, slots=True)
class ContextTurn:
    speaker_id: str
    timestamp_ms: int
    text: str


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
        session._schedule.join()
        session._revision += 1
        return True

    def leave(self) -> None:
        session = self._session
        session._ingress.leave()
        session._schedule.leave()
        session._channel = None
        session._turns.clear()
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
        reason: Callable[[tuple[ContextTurn, ...], DecisionReason], MockDecision],
        sink: Callable[[TextPost], bool],
        is_command_allowed: Callable[[VoiceCommand], bool] | None = None,
        schedule: SpeechSchedule | None = None,
        fake_delivery_enabled: bool = False,
    ) -> None:
        self._transcribe = transcribe
        self._reason = reason
        self._output = DiscordTextOutput(sink)
        self._delivery_enabled = fake_delivery_enabled is True
        self._schedule = schedule if schedule is not None else SpeechSchedule()
        self._channel: str | None = None
        self._revision = 0
        self._turns: deque[ContextTurn] = deque(maxlen=40)
        self._ingress = VoiceIngress(self._accept_frame)
        self._commands = VoiceCommands(_ConversationPort(self), is_allowed=is_command_allowed)

    def dispatch(self, command: VoiceCommand) -> str:
        return self._commands.dispatch(command)

    def set_speech_consent(self, channel_id: str, speaker_id: str, granted: bool) -> bool:
        if not self._ingress.set_speech_consent(channel_id, speaker_id, granted):
            return False
        if not granted:
            self._turns = deque(
                (turn for turn in self._turns if turn.speaker_id != speaker_id), maxlen=40
            )
            self._schedule.topic_changed()
        self._revision += 1
        return True

    def begin_capture(
        self, channel_id: str, speaker_id: str | None, *, is_bot: bool | None
    ) -> CapturePermit | None:
        return self._ingress.begin_capture(channel_id, speaker_id, is_bot=is_bot)

    def receive(self, permit: CapturePermit | None, timestamp_ms: int, probe: bytes) -> bool:
        return self._ingress.receive(permit, timestamp_ms, probe)

    def topic_changed(self) -> None:
        self._revision += 1
        self._schedule.topic_changed()

    def _accept_frame(self, speaker_id: str, timestamp_ms: int, probe: bytes) -> None:
        revision = self._revision
        try:
            transcript = self._transcribe(probe)
        except Exception:
            return
        # A helper may invalidate the local session even during this mock call.
        if self._revision != revision or type(transcript) is not str:
            return
        text = transcript[:2000].strip()
        if text:
            self._turns.append(ContextTurn(speaker_id, timestamp_ms, text))
            self._revision += 1

    def consider(
        self, *, addressed: bool = False, speaking: bool = False, fresh: bool = True
    ) -> PostStatus | None:
        channel = self._channel
        if channel is None or not self._turns:
            return None
        ticket = self._schedule.request(addressed=addressed, speaking=speaking, fresh=fresh)
        if ticket is None:
            return None
        revision = self._revision
        decision = None
        try:
            decision = self._reason(tuple(self._turns), ticket.reason)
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
        return self._output.post(channel, decision.message[:2000], enabled=self._delivery_enabled)

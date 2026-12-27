import json
import struct
import unittest
from io import BytesIO
import wave

from apps.controller.decoded_voice_conversation import DecodedVoiceConversation
from apps.controller.decoded_pcm_smoke import run_fixture
from apps.controller.voice_commands import VoiceCommand
from apps.worker.ollama import MUSE_GLIMMER_MODEL, OllamaClient
from packages.conversation.discord_text import PostStatus
from packages.memory.short_term import Turn
from packages.scheduler.speech_schedule import DecisionReason, SpeechSchedule
from packages.speech.decoded_pcm import DecodedPcmTurn, FRAME_BYTES, FRAME_SAMPLES, MAX_FRAMES
from packages.speech.voice_ingress import CapturePermit


# Fixed synthetic PCM, not speech or a recording. Channels use distinct
# values to prove the actual downmix instead of treating stereo as mono.
VOICE = struct.pack('<hhhh', 1000, 3000, -1000, -3000) * (FRAME_SAMPLES // 2)
QUIET = bytes(FRAME_BYTES)
DC = struct.pack('<hh', 5000, 5000) * FRAME_SAMPLES


class LocalFixture:
    def __init__(self, *, enabled=True, response=None, transcribe=None):
        self.wavs, self.calls, self.posts = [], [], []
        self.on_generate = None
        self.response = response or '{"should_speak":true,"message":"**了解です** @everyone"}'

        def asr(wav):
            self.wavs.append(wav)
            return transcribe(wav) if transcribe else '合成発話'

        def transport(host, port, timeout, method, path, body):
            self.calls.append((host, port, timeout, method, path, json.loads(body)))
            if self.on_generate is not None:
                self.on_generate()
            return 200, json.dumps({'done': True, 'response': self.response}).encode()

        def sink(post):
            self.posts.append(post)
            return True

        self.flow = DecodedVoiceConversation(transcribe_wav=asr,
            muse=OllamaClient(transport=transport), sink=sink,
            is_command_allowed=lambda cmd: cmd.actor_id == 'operator',
            schedule=SpeechSchedule(initiative=0, clock=lambda: 0, draw=lambda lo, hi: lo),
            fake_delivery_enabled=enabled)

    def cmd(self, action, channel='123', actor='operator', guild='guild'):
        return self.flow.dispatch(VoiceCommand(action, guild, actor, channel))

    def capture(self, speaker='human'):
        assert self.flow.set_speech_consent('123', speaker, True)
        return self.flow.begin_capture('123', speaker, is_bot=False)

    def feed(self, permit, index, frame=VOICE, speaker='human', **kwargs):
        kwargs.setdefault('channel_id', '123')
        kwargs.setdefault('is_bot', False)
        return self.flow.receive_pcm(permit, index * 20, frame, speaker_id=speaker, **kwargs)

    def finish(self, permit, speaker='human'):
        self.flow.finish_capture(permit, channel_id='123', speaker_id=speaker, is_bot=False)


class DecodedAudioBridgeTests(unittest.TestCase):
    def test_frames_to_real_wav_then_bounded_muse_and_fake_tts_sink(self):
        f = LocalFixture()
        self.assertEqual(f.cmd('join'), 'joined')
        permit = f.capture()
        for i in range(3):
            self.assertTrue(f.feed(permit, i))
        # No per-packet ASR, and a reply cannot start while speech is active.
        self.assertEqual(f.wavs, [])
        self.assertIsNone(f.flow.consider(addressed=True))
        self.assertEqual(f.calls, [])
        for i in range(3, 13):
            self.assertTrue(f.feed(permit, i, QUIET))
        self.assertEqual(len(f.wavs), 1)
        with wave.open(BytesIO(f.wavs[0]), 'rb') as source:
            self.assertEqual((source.getnchannels(), source.getsampwidth(), source.getframerate(), source.getnframes()),
                             (1, 2, 48000, 3 * FRAME_SAMPLES))
            self.assertEqual(source.readframes(4), struct.pack('<hhhh', 2000, -2000, 2000, -2000))
        self.assertEqual(f.flow.consider(addressed=True), PostStatus.ACKNOWLEDGED)
        self.assertEqual(len(f.calls), 1)
        host, port, _, method, path, payload = f.calls[0]
        self.assertEqual((host, port, method, path), ('127.0.0.1', 11434, 'POST', '/api/generate'))
        self.assertEqual(payload['model'], MUSE_GLIMMER_MODEL)
        self.assertIs(payload['think'], False)
        self.assertEqual(payload['options']['num_predict'], 64)
        self.assertIn('合成発話', payload['prompt'])
        self.assertNotIn('human', payload['prompt'])
        self.assertEqual([p.content for p in f.posts], ['了解です'])
        self.assertIsNone(f.flow.consider(addressed=True))
        self.assertEqual((len(f.calls), len(f.posts)), (1, 1))
        self.assertEqual(f.posts[0].message_body()['allowed_mentions']['parse'], [])

    def test_no_auto_join_bot_unknown_and_wrong_channel_or_mapping(self):
        f = LocalFixture()
        self.assertIsNone(f.flow.begin_capture('123', 'human', is_bot=False))
        self.assertEqual(f.cmd('join', actor='unauthorized'), 'denied')
        self.assertEqual(f.cmd('join'), 'joined')
        self.assertIsNone(f.flow.begin_capture('123', 'human', is_bot=False))
        permit = f.capture()
        self.assertIsNone(f.flow.begin_capture('123', 'human', is_bot=True))
        self.assertIsNone(f.flow.begin_capture('123', 'human', is_bot=None))
        self.assertIsNone(f.flow.begin_capture('999', 'human', is_bot=False))
        forged = CapturePermit('123', 'human')
        self.assertFalse(f.feed(forged, 0))
        self.assertTrue(f.feed(permit, 0))
        self.assertFalse(f.feed(permit, 1, speaker='different'))
        self.assertFalse(f.feed(permit, 2))  # stale mapping invalidated
        self.assertEqual(f.wavs, [])
        self.assertEqual(f.calls, [])
        self.assertEqual(f.posts, [])

    def test_pause_revoke_leave_topic_and_disconnect_discard_partial_audio(self):
        for action in ('pause', 'revoke', 'leave', 'topic', 'disconnect'):
            with self.subTest(action=action):
                f = LocalFixture()
                f.cmd('join')
                p = f.capture()
                for i in range(4):
                    f.feed(p, i)
                if action == 'revoke':
                    f.flow.set_speech_consent('123', 'human', False)
                elif action == 'topic':
                    f.flow.topic_changed()
                elif action == 'disconnect':
                    f.flow.discard_capture(p)
                else:
                    f.cmd(action)
                f.finish(p)
                self.assertFalse(f.feed(p, 5))
                self.assertIsNone(f.flow.consider(addressed=True))
                self.assertEqual((f.wavs, f.calls, f.posts), ([], [], []))

    def test_consent_regrant_rejects_old_handle_and_finish_requires_live_mapping(self):
        f = LocalFixture(); f.cmd('join')
        old = f.capture()
        f.feed(old, 0)
        f.flow.set_speech_consent('123', 'human', False)
        current = f.capture()
        self.assertFalse(f.feed(old, 1))
        for i in range(3):
            f.feed(current, i)
        f.flow.finish_capture(current, channel_id='123', speaker_id='human', is_bot=None)
        self.assertEqual(f.wavs, [])
        self.assertFalse(f.feed(current, 4))

    def test_multiple_speakers_assemble_independently_and_memory_uses_capture_order(self):
        marker = []
        def asr(_):
            marker.append(len(marker) + 1)
            return f'発話{marker[-1]}'
        f = LocalFixture(transcribe=asr); f.cmd('join')
        early, late = f.capture('a'), f.capture('b')
        for i in range(3):
            f.feed(early, i, speaker='a')
            f.feed(late, i + 10, speaker='b')
        f.finish(late, 'b')
        self.assertIsNone(f.flow.consider(addressed=True))  # early speaker still active
        f.finish(early, 'a')
        f.flow.consider(addressed=True)
        prompt = f.calls[0][-1]['prompt']
        # Late speaker was transcribed first, but first capture time orders history.
        self.assertIn('["発話2", "発話1"]', prompt)
        self.assertEqual(len(f.wavs), 2)

    def test_asr_result_lost_consent_during_callback_is_not_used(self):
        def asr(_):
            f.flow.set_speech_consent('123', 'human', False)
            return 'must not be sent to Muse'
        f = LocalFixture(transcribe=asr); f.cmd('join'); p = f.capture()
        for i in range(3):
            f.feed(p, i)
        f.finish(p)
        self.assertEqual(len(f.wavs), 1)
        self.assertIsNone(f.flow.consider(addressed=True))
        self.assertEqual((f.calls, f.posts), ([], []))

    def test_reentrant_same_speaker_capture_replacement_discards_old_asr_before_new_pcm(self):
        replacement = []
        def asr(_):
            if not replacement:
                # The old capture is still inside finish_capture -> ASR. A
                # verified new capture replaces it but receives no PCM yet.
                replacement.append(f.flow.begin_capture('123', 'human', is_bot=False))
                return 'obsolete replacement result'
            return 'fresh synthetic reply context'
        f = LocalFixture(transcribe=asr); f.cmd('join'); old = f.capture()
        for i in range(3): f.feed(old, i)
        f.finish(old)
        self.assertIsNotNone(replacement[0])
        self.assertFalse(f.feed(old, 3))
        self.assertIsNone(f.flow.consider(addressed=True))
        self.assertEqual((len(f.wavs), len(f.calls), len(f.posts)), (1, 0, 0))
        for i in range(3): f.feed(replacement[0], i)
        f.finish(replacement[0])
        self.assertEqual(f.flow.consider(addressed=True), PostStatus.ACKNOWLEDGED)
        self.assertIsNone(f.flow.consider(addressed=True))
        self.assertEqual((len(f.wavs), len(f.calls), len(f.posts)), (2, 1, 1))
        self.assertNotIn('obsolete replacement result', f.calls[0][-1]['prompt'])
        self.assertIn('fresh synthetic reply context', f.calls[0][-1]['prompt'])

    def test_unrelated_idle_capture_begin_does_not_invalidate_current_asr(self):
        other = []
        def asr(_):
            other.append(f.flow.begin_capture('123', 'other', is_bot=False))
            return 'current context'
        f = LocalFixture(transcribe=asr); f.cmd('join'); permit = f.capture()
        self.assertTrue(f.flow.set_speech_consent('123', 'other', True))
        for i in range(3): f.feed(permit, i)
        f.finish(permit)
        self.assertIsNotNone(other[0])
        self.assertEqual(f.flow.consider(addressed=True), PostStatus.ACKNOWLEDGED)
        self.assertEqual((len(f.wavs), len(f.calls), len(f.posts)), (1, 1, 1))

    def test_replacing_unrelated_idle_capture_does_not_invalidate_current_asr(self):
        replacement = []
        def asr(_):
            replacement.append(f.flow.begin_capture('123', 'other', is_bot=False))
            return 'valid ASR context'
        f = LocalFixture(transcribe=asr); f.cmd('join'); permit = f.capture()
        old_other = f.capture('other')
        for i in range(3): f.feed(permit, i)
        f.finish(permit)
        self.assertIsNotNone(replacement[0])
        self.assertFalse(f.feed(old_other, 0, speaker='other'))
        self.assertEqual(f.flow.consider(addressed=True), PostStatus.ACKNOWLEDGED)
        self.assertEqual((len(f.wavs), len(f.calls), len(f.posts)), (1, 1, 1))

    def test_capture_replacement_during_muse_invalidates_pending_before_any_new_pcm(self):
        f = LocalFixture(); f.cmd('join'); permit = f.capture()
        # Automatic silence flush retains the current stream/capture permit.
        for i in range(3): f.feed(permit, i)
        for i in range(3, 13): f.feed(permit, i, QUIET)
        replacement = []
        def replace_now():
            replacement.append(f.flow.begin_capture('123', 'human', is_bot=False))
            f.on_generate = None
        f.on_generate = replace_now
        self.assertIsNone(f.flow.consider(addressed=True))
        self.assertIsNotNone(replacement[0])
        self.assertFalse(f.feed(permit, 13))
        self.assertIsNone(f.flow.consider(addressed=True))
        self.assertEqual((len(f.wavs), len(f.calls), len(f.posts)), (1, 1, 0))
        for i in range(3): f.feed(replacement[0], i)
        f.finish(replacement[0])
        self.assertEqual(f.flow.consider(addressed=True), PostStatus.ACKNOWLEDGED)
        self.assertEqual((len(f.wavs), len(f.calls), len(f.posts)), (2, 2, 1))

    def test_new_utterance_start_during_muse_discards_old_reply_and_only_new_turn_can_reply(self):
        f = LocalFixture(); f.cmd('join'); old = f.capture()
        for i in range(3): f.feed(old, i)
        f.finish(old)
        new = f.capture()
        def speaking_now():
            self.assertTrue(f.feed(new, 100))  # start only, ASR not yet run
            f.on_generate = None
        f.on_generate = speaking_now
        self.assertIsNone(f.flow.consider(addressed=True))
        self.assertEqual((len(f.wavs), len(f.calls), len(f.posts)), (1, 1, 0))
        self.assertIsNone(f.flow.consider(addressed=True))
        for i in range(101, 103): f.feed(new, i)
        f.finish(new)
        self.assertEqual(f.flow.consider(addressed=True), PostStatus.ACKNOWLEDGED)
        self.assertIsNone(f.flow.consider(addressed=True))
        self.assertEqual((len(f.wavs), len(f.calls), len(f.posts)), (2, 2, 1))

    def test_revocation_during_muse_discards_stale_reply(self):
        f = LocalFixture(); f.cmd('join'); permit = f.capture()
        for i in range(3): f.feed(permit, i)
        f.finish(permit)
        f.on_generate = lambda: f.flow.set_speech_consent('123', 'human', False)
        self.assertIsNone(f.flow.consider(addressed=True))
        self.assertIsNone(f.flow.consider(addressed=True))
        self.assertEqual((len(f.wavs), len(f.calls), len(f.posts)), (1, 1, 0))

    def test_delivery_default_disabled_and_no_fallback_on_invalid_muse_response(self):
        f = LocalFixture(enabled=False); f.cmd('join'); p = f.capture()
        for i in range(3): f.feed(p, i)
        f.finish(p)
        self.assertEqual(f.flow.consider(addressed=True), PostStatus.DISABLED)
        self.assertEqual(f.posts, [])
        for response in ('not json', '{"should_speak":true,"should_speak":true,"message":"x"}',
                         '{"should_speak":true,"message":"x","command":"join"}',
                         '{"should_speak":false,"message":"x"}', '{"should_speak":1,"message":"x"}'):
            with self.subTest(response=response):
                f = LocalFixture(response=response); f.cmd('join'); p = f.capture()
                for i in range(3): f.feed(p, i)
                f.finish(p)
                self.assertIsNone(f.flow.consider(addressed=True))
                self.assertEqual(len(f.calls), 1)
                self.assertEqual(f.posts, [])

    def test_capture_and_consent_caps_and_frame_validation(self):
        f = LocalFixture(); f.cmd('join')
        permits = [f.capture(str(i)) for i in range(8)]
        self.assertTrue(all(permits))
        self.assertTrue(f.flow.set_speech_consent('123', '9', True))
        self.assertIsNone(f.flow.begin_capture('123', '9', is_bot=False))
        self.assertFalse(f.feed(permits[0], 0, b'x', speaker='0'))
        self.assertFalse(f.feed(permits[0], 1, speaker='0'))
        self.assertIsNotNone(f.flow.begin_capture('123', '9', is_bot=False))
        for i in range(23):
            self.assertTrue(f.flow.set_speech_consent('123', f'extra-{i}', True))
        self.assertFalse(f.flow.set_speech_consent('123', 'extra-overflow', True))
        self.assertEqual((f.wavs, f.calls, f.posts), ([], [], []))


class SmokeFixtureTests(unittest.TestCase):
    def test_simulated_stage_timestamps_distinguish_input_asr_muse_and_fake_tts(self):
        receipt = run_fixture()
        self.assertEqual(receipt['counts'], {'asr': 1, 'muse': 1, 'tts_stub': 1})
        self.assertEqual(receipt['events'], {'input_end': 60, 'asr_final': 100, 'muse_start': 100,
            'reply_final_stub': 220, 'tts_first_output_stub': 240})
        self.assertEqual(receipt['clock'], 'simulated_ms_not_measured_latency')
        self.assertIs(receipt['live_discord_mic_models_tts'], False)


class DecodedPcmTests(unittest.TestCase):
    def test_silence_dc_and_short_activity_no_utterance(self):
        x = DecodedPcmTurn()
        for i, frame in enumerate([QUIET] * 10 + [DC] * 20 + [VOICE] * 2 + [QUIET] * 10):
            self.assertIsNone(x.feed(i * 20, frame))
        self.assertFalse(x.speaking)
        self.assertIsNone(x.finish())

    def test_gap_duplicate_and_overflow_do_not_emit_truncated_utterance(self):
        for mode in ('gap', 'duplicate', 'overflow'):
            with self.subTest(mode=mode):
                x = DecodedPcmTurn()
                size = MAX_FRAMES + 1 if mode == 'overflow' else 4
                for i in range(size):
                    self.assertIsNone(x.feed(i * 20, VOICE))
                if mode == 'gap': x.feed(500, VOICE)
                if mode == 'duplicate': x.feed(60, VOICE)
                self.assertTrue(x.speaking)
                self.assertIsNone(x.finish())
                x.clear()
                self.assertFalse(x.speaking)


if __name__ == '__main__':
    unittest.main()

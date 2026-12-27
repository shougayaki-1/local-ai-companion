"""User-runnable synthetic decoded-PCM connection check; no live services."""
import json
import struct
from io import BytesIO
import wave

from apps.controller.decoded_voice_conversation import DecodedVoiceConversation
from apps.controller.voice_commands import VoiceCommand
from apps.worker.ollama import MUSE_GLIMMER_MODEL, OllamaClient
from packages.conversation.discord_text import PostStatus
from packages.scheduler.speech_schedule import SpeechSchedule
from packages.speech.decoded_pcm import FRAME_SAMPLES


def run_fixture() -> dict[str, object]:
    """Exercise real PCM/WAV handling; timings are *simulated*, not latency."""
    now = 0
    events: dict[str, int] = {}
    counts = {"asr": 0, "muse": 0, "tts_stub": 0}

    def asr(wav: bytes) -> str:
        nonlocal now
        with wave.open(BytesIO(wav), 'rb') as source:
            if (source.getnchannels(), source.getsampwidth(), source.getframerate(), source.getnframes()) != (1, 2, 48000, 3 * FRAME_SAMPLES):
                raise ValueError('invalid synthetic WAV')
        counts["asr"] += 1
        now += 40
        events["asr_final"] = now
        return 'これは合成の発話です。'

    def transport(host, port, timeout, method, path, body):
        nonlocal now
        request = json.loads(body)
        if (host, method, path, request.get('model'), request.get('think')) != (
                '127.0.0.1', 'POST', '/api/generate', MUSE_GLIMMER_MODEL, False):
            raise ValueError('invalid synthetic Muse request')
        counts["muse"] += 1
        events["muse_start"] = now
        now += 120
        events["reply_final_stub"] = now
        return 200, json.dumps({'done': True, 'response': '{"should_speak":true,"message":"確認しました。"}'}).encode()

    def tts_stub(post) -> bool:
        nonlocal now
        if post.content != '確認しました。':
            return False
        counts["tts_stub"] += 1
        now += 20
        events["tts_first_output_stub"] = now  # no real audio or Discord output
        return True

    flow = DecodedVoiceConversation(transcribe_wav=asr, muse=OllamaClient(transport=transport), sink=tts_stub,
        is_command_allowed=lambda command: command.actor_id == 'synthetic-operator',
        schedule=SpeechSchedule(initiative=0, clock=lambda: now / 1000, draw=lambda lo, hi: lo),
        fake_delivery_enabled=True)
    if flow.dispatch(VoiceCommand('join', 'synthetic-guild', 'synthetic-operator', '123')) != 'joined':
        raise RuntimeError('synthetic admission failed')
    if not flow.set_speech_consent('123', 'synthetic-speaker', True):
        raise RuntimeError('synthetic consent failed')
    permit = flow.begin_capture('123', 'synthetic-speaker', is_bot=False)
    if permit is None:
        raise RuntimeError('synthetic capture failed')
    frame = struct.pack('<hhhh', 1000, 3000, -1000, -3000) * (FRAME_SAMPLES // 2)
    for i in range(3):
        if not flow.receive_pcm(permit, i * 20, frame, channel_id='123', speaker_id='synthetic-speaker', is_bot=False):
            raise RuntimeError('synthetic frame rejected')
    now = 60
    events["input_end"] = now
    flow.finish_capture(permit, channel_id='123', speaker_id='synthetic-speaker', is_bot=False)
    if flow.consider(addressed=True) != PostStatus.ACKNOWLEDGED or flow.consider(addressed=True) is not None:
        raise RuntimeError('synthetic reply not exactly once')
    if counts != {"asr": 1, "muse": 1, "tts_stub": 1}:
        raise RuntimeError('incorrect synthetic stage counts')
    flow.dispatch(VoiceCommand('leave', 'synthetic-guild', 'synthetic-operator'))
    return {'status': 'offline_fixture_ok', 'clock': 'simulated_ms_not_measured_latency',
            'counts': counts, 'events': events, 'live_discord_mic_models_tts': False}


def main() -> None:
    print(json.dumps(run_fixture()))


if __name__ == '__main__':
    main()

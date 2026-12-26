from io import BytesIO
import unittest
import wave

from packages.speech.vad import speech_intervals, trim_wav


def wav(pcm, rate=16_000, channels=1, width=2):
    buffer = BytesIO()
    with wave.open(buffer, "wb") as stream:
        stream.setparams((channels, width, rate, 0, "NONE", "not compressed"))
        stream.writeframes(pcm)
    return buffer.getvalue()


# One 20 ms window at 16 kHz.
QUIET = bytes(640)
TONE = (b"\x00\x10" * 16 + b"\x00\xf0" * 16) * 10


class SyntheticVadTests(unittest.TestCase):
    def test_silence_dc_quiet_noise_and_short_burst(self):
        for pcm in (QUIET * 10, b"\x00\x40" * 1600, b"\x40\x00\xc0\xff" * 800,
                    QUIET * 3 + TONE * 2 + QUIET * 4):
            self.assertEqual(trim_wav(wav(pcm)), b"")

    def test_grouping_padding_and_partial_tail(self):
        pcm = QUIET * 8 + TONE * 3 + QUIET * 9 + TONE * 3 + QUIET * 12 + TONE * 3 + b"\0\0"
        self.assertEqual(speech_intervals(pcm, 16_000),
                         ((3 * 320, 28 * 320), (30 * 320, 38 * 320 + 1)))

    def test_no_cross_clip_accumulation(self):
        self.assertTrue(speech_intervals(TONE * 3, 16_000))
        for _ in range(3):
            self.assertFalse(speech_intervals(TONE * 2, 16_000))

    def test_wav_preserves_rate_and_internal_pauses(self):
        for rate in (8000, 16_000, 22_050, 44_100, 48_000):
            pad = bytes(rate // 10 * 2)
            signal = TONE * (rate // 320)
            inside = signal + pad * 3 + signal
            trimmed = trim_wav(wav(pad * 3 + inside + pad * 3, rate))
            with wave.open(BytesIO(trimmed), "rb") as stream:
                self.assertEqual(stream.getframerate(), rate)
                result = stream.readframes(stream.getnframes())
                self.assertIn(inside, result)
                self.assertLessEqual(len(result), len(inside) + len(pad) * 3)

    def test_invalid_wav(self):
        for data in (None, b"", b"RIFF", wav(b""), wav(TONE)[:-2], wav(TONE, channels=2),
                     wav(TONE, width=1), wav(TONE, 96_000), wav(TONE, 4000), wav(TONE + b"x")):
            with self.assertRaises(ValueError):
                trim_wav(data)

    def test_invalid_pcm(self):
        for data, rate in ((b"x", 16_000), (b"", True), (b"", 16_000.0),
                           (bytes(2 * 8000 * 60 + 2), 8000)):
            with self.assertRaises(ValueError):
                speech_intervals(data, rate)

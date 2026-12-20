import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import wave

from packages.speech.benchmark import BenchmarkError, measure, read_pcm


class BenchmarkTests(unittest.TestCase):
    def test_timing_and_normalized_cer_with_injected_engine(self):
        ticks = iter([0, 1, 1, 1.5, 1.5, 2])
        result = measure(bytes(32_000), lambda: lambda _pcm: "札幌!", runs=2,
                         reference="札 幌。", clock=lambda: next(ticks))
        self.assertEqual(result["audio_seconds"], 1)
        self.assertEqual(result["cold_first_result_ms"], 1500)
        self.assertEqual(result["median_cer"], 0)
        self.assertEqual(result["median_realtime_factor"], 0.5)

    def test_synthetic_cli_is_not_real_asr(self):
        response = subprocess.run([sys.executable, "-m", "packages.speech.benchmark",
                                   "--engine", "stub", "--synthetic"],
                                  capture_output=True, text=True, check=True)
        result = json.loads(response.stdout)
        self.assertEqual((result["mode"], result["audio_seconds"], result["median_cer"]),
                         ("stub_only", 0.25, None))

    def test_validates_wav_format(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.wav"
            for rate in (16_000, 8_000):
                with wave.open(str(path), "wb") as wav:
                    wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
                    wav.writeframes(bytes(32))
                if rate == 16_000:
                    self.assertEqual(read_pcm(path), bytes(32))
                else:
                    with self.assertRaisesRegex(BenchmarkError, "16 kHz"):
                        read_pcm(path)

    def test_local_model_missing_fails_without_output(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.wav"
            with wave.open(str(path), "wb") as wav:
                wav.setparams((1, 2, 16_000, 0, "NONE", "not compressed"))
                wav.writeframes(bytes(32))
            response = subprocess.run([sys.executable, "-m", "packages.speech.benchmark",
                                       "--engine", "faster", "--wav", str(path)],
                                      capture_output=True, text=True)
            self.assertEqual(response.returncode, 2)
            self.assertIn("existing local model directory", response.stderr)
            self.assertEqual(response.stdout, "")
            self.assertNotIn(str(path), response.stderr)


if __name__ == "__main__":
    unittest.main()

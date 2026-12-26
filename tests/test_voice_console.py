from concurrent.futures import Future
import json
import unittest
from unittest.mock import patch

from apps.desktop import voice_console as ui


class ConsoleTests(unittest.TestCase):
    def setUp(self):
        self.calls = []

        def submit(fn, data):
            job = Future()
            job.set_running_or_notify_cancel()
            self.calls.append((fn, data, job))
            return job

        self.s = ui.Session(submit)

    def start(self):
        self.s.consent(True)
        self.s.set_recognition(True)
        self.s.receive(ui.SAMPLES[0])

    def finish(self, value):
        self.calls[-1][2].set_result(value)
        self.s.poll()

    def test_default_closed_and_fixed_samples_only(self):
        self.s.set_recognition(True)
        self.s.receive(ui.SAMPLES[0])
        self.s.consent(True)
        self.s.receive(ui.SAMPLES[0])
        self.s.set_recognition(True)
        self.s.receive("unknown")
        self.assertFalse(self.calls)

    def test_explicit_muse_request(self):
        self.start()
        self.finish(b"wav")
        self.assertEqual(self.calls[-1][:2], (ui.recognize, b"wav"))
        self.finish("こんにちは")
        self.s.ask()
        self.assertEqual(len(self.calls), 2)
        self.s.set_reply(True)
        self.s.ask()
        fn, data, _ = self.calls[-1]
        self.assertEqual(data, "こんにちは")

        def transport(host, port, timeout, method, path, body):
            self.assertEqual(host, "127.0.0.1")
            payload = json.loads(body)
            self.assertEqual(payload["model"], ui.MUSE_GLIMMER_MODEL)
            self.assertFalse(payload["think"])
            self.assertEqual(payload["keep_alive"], 0)
            self.assertEqual(payload["options"]["num_ctx"], 2048)
            self.assertIn(data, payload["prompt"])
            return 200, b'{"done":true,"response":"hello"}'

        client = ui.OllamaClient(transport=transport)
        with patch.object(ui, "OllamaClient", return_value=client):
            self.finish(fn(data))
        self.assertEqual(self.s.answer, "hello")
        self.s.consent(False)
        self.assertFalse(self.s.text or self.s.answer)

    def test_pause_during_synthesis(self):
        self.start()
        self.s.set_recognition(False)
        self.s.set_recognition(True)
        self.finish(b"late")
        self.assertEqual(len(self.calls), 1)

    def test_silence_never_reaches_asr(self):
        with patch.object(ui, "trim_wav", return_value=b""), patch.object(ui, "speech") as speech:
            self.assertEqual(ui.recognize(b"quiet"), "")
            speech.assert_not_called()

    def test_model_selection_is_explicit_and_locked_during_generation(self):
        self.start()
        self.finish(b"wav")
        self.finish("hello")
        self.s.set_reply(True)
        self.s.select_model("other")
        self.assertEqual(self.s.model, ui.MUSE_GLIMMER_MODEL)
        self.s.select_model("qwen3.5:9b")
        self.s.ask()
        self.s.select_model(ui.MUSE_GLIMMER_MODEL)
        self.assertEqual(self.s.model, "qwen3.5:9b")
        self.finish("ok")
        self.s.select_model(ui.MUSE_GLIMMER_MODEL)
        self.assertFalse(self.s.answer)
        self.assertEqual(self.s.text, "hello")

    def test_revoke_during_asr(self):
        self.start()
        self.finish(b"wav")
        self.s.consent(False)
        self.s.consent(True)
        self.finish("late")
        self.assertFalse(self.s.text)

    def test_reply_stop_preserves_asr(self):
        self.start()
        self.finish(b"wav")
        self.finish("sample")
        self.s.set_reply(True)
        self.s.ask()
        self.s.set_reply(False)
        self.finish("late")
        self.assertFalse(self.s.answer)
        self.assertEqual(self.s.text, "sample")
        self.assertTrue(self.s.recognizing)

    def test_failure_is_redacted_and_retryable(self):
        self.start()
        self.calls[-1][2].set_exception(RuntimeError("private"))
        self.s.poll()
        self.assertNotIn("private", self.s.status)
        self.s.receive(ui.SAMPLES[0])
        self.assertEqual(len(self.calls), 2)

    def test_new_selection_cannot_send_old_text(self):
        self.start()
        self.finish(b"wav")
        self.finish("old")
        self.s.set_reply(True)
        self.s.sample_changed()
        self.s.ask()
        self.assertFalse(self.s.text or self.s.answer or self.s.job)

    def test_restart_waits_without_reviving_old_result(self):
        self.start()
        old = self.s.job
        self.s.consent(False)
        pending = Future()
        self.s.submit = lambda fn, data: pending
        self.start()
        old.set_result(b"stale")
        self.s.poll()
        self.assertIn("終了待ち", self.s.status)
        self.assertIs(self.s.job, pending)
        self.assertFalse(self.s.text)

from concurrent.futures import Future
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from apps.desktop import voice_console as ui


class DesktopSessionTests(unittest.TestCase):
    def setUp(self):
        self.history = Mock()
        self.pending = Future()
        self.pending.set_running_or_notify_cancel()
        self.session = ui.Session(lambda *_: self.pending, self.history)

    def start(self):
        self.session.consent(True)
        self.session.set_recognition(True)
        self.session.use_sample(ui.SAMPLES[1])
        self.session.set_reply(True)
        self.session.ask()

    def test_sample_is_explicit_and_never_opens_audio(self):
        self.session.use_sample(ui.SAMPLES[0])
        self.assertFalse(self.session.text)
        self.session.consent(True)
        self.session.use_sample(ui.SAMPLES[0])
        self.assertFalse(self.session.text)
        self.session.set_recognition(True)
        self.session.use_sample("untrusted")
        self.assertFalse(self.session.text)
        self.session.use_sample(ui.SAMPLES[0])
        self.assertEqual(self.session.text, ui.SAMPLES[0])
        self.assertIsNone(self.session.job)

    def test_completed_answer_added_only_once_and_erased_on_stop(self):
        self.start()
        self.pending.set_result("ok")
        self.session.poll()
        self.session.poll()
        self.history.add.assert_called_once_with(ui.SAMPLES[1], "ok", ui.MODELS[0])
        self.session.set_reply(False)
        self.history.clear.assert_called_once()
        self.assertFalse(self.session.answer)

    def test_revoke_clears_before_return_and_ignores_late_answer(self):
        self.session.on_revoke = Mock()
        self.start()
        self.session.consent(False)
        self.session.on_revoke.assert_called_once()
        self.assertFalse(self.session.text or self.session.answer)
        self.session.consent(True)
        self.pending.set_result("late")
        self.session.poll()
        self.history.add.assert_not_called()

    def test_restart_only_restores_explicit_choices(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "prefs.json"
            with patch("apps.desktop.preferences._path", return_value=path):
                self.start()
                ui.save_preferences(ui.MODELS[1], 1)
                fresh = ui.Session(Mock())
                fresh.model, index = ui.load_preferences()
                self.assertEqual((fresh.model, index), (ui.MODELS[1], 1))
                self.assertFalse(fresh.allowed or fresh.recognizing or fresh.responding)
                self.assertFalse(fresh.job or fresh.text or fresh.answer)

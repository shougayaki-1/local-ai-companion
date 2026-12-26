"""Offline recovery only. No running Ollama service required."""
from concurrent.futures import Future
import json
import unittest
from unittest.mock import Mock, patch

from apps.desktop import voice_console as ui
from apps.worker.ollama import OllamaError


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tasks = []

        def submit(fn, argument):
            future = Future()
            future.set_running_or_notify_cancel()
            self.tasks.append((fn, argument, future))
            return future

        self.history = Mock()
        self.session = ui.Session(submit, self.history)

    def test_model_list_only_requests_metadata(self):
        transport = Mock(return_value=(200, json.dumps({"models": [
            {"name": "unrelated"}, {"name": ui.MODELS[1]}, {"name": ui.MODELS[1]}
        ]}).encode()))
        client = ui.OllamaClient(timeout=4, transport=transport)
        with patch.object(ui, "OllamaClient", return_value=client):
            self.session.check_connection()
            self.session.check_connection()
            self.assertEqual(len(self.tasks), 1)
            fn, argument, job = self.tasks[0]
            job.set_result(fn(argument))
            self.session.poll()
        transport.assert_called_once_with("127.0.0.1", 11434, 4, "GET", "/api/tags", None)
        self.assertEqual(self.session.available, (ui.MODELS[1],))
        self.assertFalse(self.session.allowed)
        self.assertNotIn("unrelated", self.session.status)
        self.assertEqual(self.session.model, ui.MODELS[0])
        self.session.select_model(ui.MODELS[1])
        self.assertIn(ui.MODELS[1], self.session.status)
        self.session.select_model(ui.MODELS[0])
        self.assertIn("切り替えて", self.session.status)

    def test_no_models_is_distinct_from_bad_response(self):
        self.session.check_connection()
        self.session.job.set_result(())
        self.session.poll()
        self.assertEqual(self.session.available, ())
        self.assertIn("見つかりません", self.session.status)
        for raw in (b"{}", b'{"models":{}}', b'{"models":[null]}', b'{"models":[{"name":3}]}'):
            with self.assertRaises(OllamaError):
                ui.OllamaClient(transport=Mock(return_value=(200, raw))).installed(ui.MODELS)

    def test_recovery_requires_explicit_retry(self):
        s = self.session
        s.consent(True)
        s.set_recognition(True)
        s.set_reply(True)
        s.use_sample(ui.SAMPLES[0])
        s.ask()
        s.job.set_exception(OllamaError("private diagnostic"))
        s.poll()
        self.assertNotIn("private diagnostic", s.status)
        s.check_connection()
        s.ask()
        s.job.set_result((ui.MODELS[1],))
        s.poll()
        s.select_model(ui.MODELS[1])
        self.assertEqual(len(self.tasks), 2)
        self.assertEqual(s.text, ui.SAMPLES[0])
        self.history.add.assert_not_called()
        s.ask()
        s.ask()
        self.assertEqual(len(self.tasks), 3)
        s.job.set_result("synthetic reply")
        s.poll()
        self.history.add.assert_called_once_with(ui.SAMPLES[0], "synthetic reply", ui.MODELS[1])

    def test_stopped_check_cannot_revive_state(self):
        s = self.session
        s.check_connection()
        late = s.job
        s.consent(False)
        late.set_result(ui.MODELS)
        s.poll()
        self.assertIsNone(s.available)
        self.assertFalse(s.job or s.responding or s.allowed)

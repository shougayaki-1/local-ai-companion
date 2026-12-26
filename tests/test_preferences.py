import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from apps.desktop import preferences as prefs


class PreferencesTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.path = root / "LocalAICompanion" / "voice-console.json"
        self.enterContext(patch.object(prefs, "_path", return_value=self.path))

    def test_missing_file_does_not_create_defaults(self):
        self.assertIsNone(prefs.load_preferences())
        self.assertFalse(self.path.parent.exists())

    def test_only_selected_model_and_index_round_trip(self):
        for model in prefs.MODELS:
            for index in range(len(prefs.SAMPLES)):
                prefs.save_preferences(model, index)
                self.assertEqual(prefs.load_preferences(), (model, index))
                self.assertEqual(json.loads(self.path.read_bytes()),
                                 {"model": model, "sample_index": index})

    def test_reject_invalid_input_before_creating_files(self):
        for model, index in (("arbitrary text", 0), (None, 0), (prefs.MODELS[0], True),
                             (prefs.MODELS[0], -1), (prefs.MODELS[0], len(prefs.SAMPLES))):
            with self.assertRaises(ValueError):
                prefs.save_preferences(model, index)
        self.assertFalse(self.path.parent.exists())

    def test_invalid_files_are_ignored_without_modification(self):
        self.path.parent.mkdir()
        valid = json.dumps({"model": prefs.MODELS[0], "sample_index": 0}).encode()
        for data in (b"\xff", b"[", b"[]", b"{}", valid + b" " * 1024,
                     valid[:-1] + b', "consent": true}',
                     valid[:-1] + b', "sample_index": 1}',
                     valid[:-2] + b"false}", valid[:-2] + b"-1}",
                     valid.replace(prefs.MODELS[0].encode(), b"unknown")):
            self.path.write_bytes(data)
            self.assertIsNone(prefs.load_preferences())
            self.assertEqual(self.path.read_bytes(), data)

    def test_failed_replace_keeps_previous_file_and_cleans_up(self):
        prefs.save_preferences(prefs.MODELS[0], 0)
        with patch.object(Path, "replace", side_effect=PermissionError("private")):
            with self.assertRaises(OSError) as failure:
                prefs.save_preferences(prefs.MODELS[-1], 1)
        self.assertNotIn("private", str(failure.exception))
        self.assertEqual(prefs.load_preferences(), (prefs.MODELS[0], 0))
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

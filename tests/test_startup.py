from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from apps.desktop import preferences, startup


class StartupChoiceTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.console = root / "LocalAICompanion" / "voice-console.json"
        self.choice = self.console.with_name("startup.json")
        self.enterContext(patch.object(preferences, "_path", return_value=self.console))

    def test_missing_is_off_without_creating_files(self):
        self.assertIs(startup.load_startup(), False)
        self.assertFalse(self.choice.parent.exists())

    def test_only_boolean_saved_independently(self):
        preferences.save_preferences(preferences.MODELS[0], 0)
        original = self.console.read_bytes()
        for enabled in (True, False):
            startup.save_startup(enabled)
            self.assertIs(startup.load_startup(), enabled)
            self.assertEqual(self.choice.read_bytes(), b"true" if enabled else b"false")
            self.assertEqual(self.console.read_bytes(), original)

    def test_corrupt_or_unexpected_files_never_enable_startup(self):
        self.choice.parent.mkdir()
        for data in (b"", b"\xff", b"1", b'"true"', b"true false", b"[true]",
                     b'{"enabled":true}', b"true" + b" " * 64):
            self.choice.write_bytes(data)
            self.assertIs(startup.load_startup(), False)
            self.assertEqual(self.choice.read_bytes(), data)

    def test_non_boolean_rejected_without_writes(self):
        for value in (1, 0, "yes", None):
            with self.assertRaises(ValueError):
                startup.save_startup(value)
        self.assertFalse(self.choice.parent.exists())

    def test_failed_replace_preserves_previous_choice(self):
        startup.save_startup(False)
        with patch.object(Path, "replace", side_effect=PermissionError):
            with self.assertRaises(OSError):
                startup.save_startup(True)
        self.assertIs(startup.load_startup(), False)
        self.assertEqual(list(self.choice.parent.iterdir()), [self.choice])

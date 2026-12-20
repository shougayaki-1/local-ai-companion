"""Verify the public offline configuration check with synthetic settings."""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


class ControllerConfigCliTests(unittest.TestCase):
    def validate(self, path):
        return subprocess.run(
            [sys.executable, "-m", "apps.controller", "--validate-config", str(path)],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )

    def test_default_provider_needs_no_credential(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            path.write_text("{}", encoding="utf-8")
            result = self.validate(path)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("settings valid; no service started", result.stdout)
        self.assertEqual(result.stderr, "")

    def test_unknown_field_and_missing_file_do_not_echo_values_or_path(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "synthetic-marker.json"
            missing = self.validate(path)
            path.write_text('{"token":"synthetic-marker"}', encoding="utf-8")
            invalid = self.validate(path)
        for result, expected in ((missing, "Cannot read"), (invalid, "unsupported fields")):
            with self.subTest(expected=expected):
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, "")
                self.assertIn(expected, result.stderr)
                self.assertNotIn("synthetic-marker", result.stderr)

import subprocess
import sys
import unittest
from uuid import UUID

from packages.protocol.envelope import ErrorCode, ProtocolError, TaskEnvelope, TaskKind
from scripts.check_tracked_paths import private_path

class FoundationTest(unittest.TestCase):
    def test_controller_and_worker_smoke(self):
        for role in ("controller", "worker"):
            with self.subTest(role=role):
                result = subprocess.run(
                    [sys.executable, "-m", f"apps.{role}", "--check"],
                    check=True, capture_output=True, text=True, timeout=5,
                )
                self.assertIn(f"{role}: offline bootstrap ready; no service started", result.stdout)

    def test_worker_envelope_round_trip(self):
        envelope = TaskEnvelope(UUID("68cb1de9-4660-4cb2-af21-b8fddd06e325"), TaskKind.ASR)
        self.assertEqual(TaskEnvelope.from_bytes(envelope.to_bytes()), envelope)

    def test_version_gate(self):
        incompatible = b'{"protocol":"2.0","task_id":"68cb1de9-4660-4cb2-af21-b8fddd06e325","kind":"asr"}'
        with self.assertRaises(ProtocolError) as context:
            TaskEnvelope.from_bytes(incompatible)
        self.assertEqual(context.exception.code, ErrorCode.INCOMPATIBLE_PROTOCOL)

    def test_ordinary_malformed_header(self):
        with self.assertRaises(ProtocolError) as context:
            TaskEnvelope.from_bytes(b'{"protocol":"1.0"}')
        self.assertEqual(context.exception.code, ErrorCode.INVALID_ENVELOPE)

    def test_private_path_policy(self):
        for path in ("workspace/.env.local", "workspace/private-data/data.json", "db/dev.sqlite-wal"):
            self.assertTrue(private_path(path))
        for path in (".env.example", "docs/PRIVACY.md", "tests/test_foundation.py"):
            self.assertFalse(private_path(path))

if __name__ == "__main__":
    unittest.main()

"""Offline conformance checks for the proposed Worker header."""
import unittest
from uuid import UUID

from packages.protocol.envelope import (
    MAX_HEADER_BYTES,
    ErrorCode,
    ProtocolError,
    TaskEnvelope,
    TaskKind,
)

TASK_ID = UUID("68cb1de9-4660-4cb2-af21-b8fddd06e325")
ASR_HEADER = b'{"protocol":"1.0","task_id":"68cb1de9-4660-4cb2-af21-b8fddd06e325","kind":"asr"}'


class WorkerWireTest(unittest.TestCase):
    def test_stable_canonical_header_and_retry_identity(self):
        task = TaskEnvelope(TASK_ID, TaskKind.ASR)
        self.assertEqual(task.to_bytes(), ASR_HEADER)
        self.assertEqual(TaskEnvelope.from_bytes(ASR_HEADER).to_bytes(), ASR_HEADER)
        llm = TaskEnvelope(TASK_ID, TaskKind.LLM)
        self.assertEqual(TaskEnvelope.from_bytes(llm.to_bytes()), llm)

    def test_encoder_rejects_invalid_runtime_types(self):
        for task in (TaskEnvelope(str(TASK_ID), TaskKind.ASR), TaskEnvelope(TASK_ID, "asr")):
            with self.subTest(task=task):
                with self.assertRaisesRegex(ProtocolError, "^invalid_envelope$"):
                    task.to_bytes()

    def test_size_boundary(self):
        self.assertEqual(
            TaskEnvelope.from_bytes(ASR_HEADER.ljust(MAX_HEADER_BYTES, b" ")),
            TaskEnvelope(TASK_ID, TaskKind.ASR),
        )
        with self.assertRaisesRegex(ProtocolError, "^invalid_envelope$"):
            TaskEnvelope.from_bytes(ASR_HEADER.ljust(MAX_HEADER_BYTES + 1, b" "))

    def test_invalid_inputs_return_only_the_public_error_code(self):
        for data in (
            b"\xff",
            ASR_HEADER.replace(b'"asr"', b'"synthetic_unknown"'),
            ASR_HEADER.replace(b'"asr"', b'null'),
            ASR_HEADER.replace(b'4660-4cb2', b'4660-4CB2'),
            ASR_HEADER[:-1] + b',"kind":"asr"}',
            ASR_HEADER[:-1] + b',"payload":"synthetic_unknown"}',
        ):
            with self.subTest(data=data):
                with self.assertRaisesRegex(ProtocolError, "^invalid_envelope$") as error:
                    TaskEnvelope.from_bytes(data)
                self.assertEqual(error.exception.code, ErrorCode.INVALID_ENVELOPE)

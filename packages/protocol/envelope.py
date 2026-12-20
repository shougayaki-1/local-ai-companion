"""Offline, proposed v1 worker task identity/control envelopes."""
import json
from dataclasses import dataclass
from enum import StrEnum
from typing import Never
from uuid import UUID

PROTOCOL_VERSION = "1.0"
MAX_HEADER_BYTES = 2048

class TaskKind(StrEnum):
    ASR = "asr"
    LLM = "llm"

class ErrorCode(StrEnum):
    INVALID_ENVELOPE = "invalid_envelope"
    INCOMPATIBLE_PROTOCOL = "incompatible_protocol"
    TASK_UNAVAILABLE = "task_unavailable"
    TASK_TIMEOUT = "task_timeout"

class ProtocolError(ValueError):
    def __init__(self, code: ErrorCode) -> None:
        self.code = code
        super().__init__(code.value)

@dataclass(frozen=True, slots=True)
class TaskEnvelope:
    task_id: UUID
    kind: TaskKind

    def to_bytes(self) -> bytes:
        if not isinstance(self.task_id, UUID) or not isinstance(self.kind, TaskKind):
            _invalid()
        return json.dumps(
            {"protocol": PROTOCOL_VERSION, "task_id": str(self.task_id), "kind": self.kind.value},
            separators=(",", ":"),
        ).encode("utf-8")

    @classmethod
    def from_bytes(cls, data: bytes) -> "TaskEnvelope":
        if not isinstance(data, bytes) or len(data) > MAX_HEADER_BYTES:
            raise ProtocolError(ErrorCode.INVALID_ENVELOPE)
        try:
            raw = json.loads(data.decode("utf-8"), object_pairs_hook=_unique_fields)
        except (ValueError, RecursionError):
            raise ProtocolError(ErrorCode.INVALID_ENVELOPE) from None
        if not isinstance(raw, dict) or raw.keys() != {"protocol", "task_id", "kind"}:
            raise ProtocolError(ErrorCode.INVALID_ENVELOPE)
        if not all(isinstance(raw[key], str) for key in raw):
            raise ProtocolError(ErrorCode.INVALID_ENVELOPE)
        if raw["protocol"] != PROTOCOL_VERSION:
            raise ProtocolError(ErrorCode.INCOMPATIBLE_PROTOCOL)
        try:
            task_id = UUID(raw["task_id"])
            if str(task_id) != raw["task_id"]:
                _invalid()
            kind = TaskKind(raw["kind"])
        except ValueError:
            raise ProtocolError(ErrorCode.INVALID_ENVELOPE) from None
        return cls(task_id=task_id, kind=kind)

def _invalid() -> Never:
    raise ProtocolError(ErrorCode.INVALID_ENVELOPE)

def _unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    output: dict[str, object] = {}
    for key, value in pairs:
        if key in output:
            _invalid()
        output[key] = value
    return output

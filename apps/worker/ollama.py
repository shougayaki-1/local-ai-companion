"""Small Ollama client for an already-running service on this computer."""

from collections.abc import Callable
from dataclasses import dataclass
import http.client
import json
import re
import time


MUSE_GLIMMER_MODEL = "muse-glimmer-1.5:latest"
_MUSE_GLIMMER_ALIASES = frozenset({MUSE_GLIMMER_MODEL, "muse-glimmer-1.5"})


_LOOPBACKS = frozenset({"127.0.0.1", "::1"})
_MAX_REQUEST = 16 * 1024
_MAX_RESPONSE = 128 * 1024
_MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}\Z")
_VERSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9.+_-]{0,63}\Z")
Transport = Callable[[str, int, float, str, str, bytes | None], tuple[int, bytes]]


class OllamaError(RuntimeError):
    """The local service did not return a usable result."""


@dataclass(frozen=True)
class Generation:
    text: str
    elapsed_ms: float
    load_ms: float | None
    generated_tokens: int | None
    tokens_per_second: float | None


def _http(
    host: str, port: int, timeout: float, method: str, path: str, body: bytes | None
) -> tuple[int, bytes]:
    # Direct socket via HTTPConnection: no environment proxy and no redirects.
    connection = http.client.HTTPConnection(host, port, timeout=timeout)
    response: http.client.HTTPResponse | None = None
    deadline = time.monotonic() + timeout
    try:
        headers = {"Accept": "application/json", "Connection": "close"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        if response.status != 200:
            # Don't consume or relay arbitrary server errors.
            return response.status, b""
        chunks: list[bytes] = []
        size = 0
        # HTTPConnection may detach the socket when the response closes the
        # connection. Each underlying blocking read still has its I/O timeout.
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise OllamaError("local Ollama request timed out")
            if connection.sock is not None:
                connection.sock.settimeout(remaining)
            chunk = response.read1(min(8192, _MAX_RESPONSE + 1 - size))
            if not chunk:
                break
            size += len(chunk)
            if size > _MAX_RESPONSE:
                raise OllamaError("local Ollama response is too large")
            chunks.append(chunk)
        return response.status, b"".join(chunks)
    finally:
        if response is not None:
            response.close()
        connection.close()


def _int_or_none(value: object) -> int | None:
    return value if type(value) is int and 0 <= value <= 2**53 else None


class OllamaClient:
    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 11434,
        timeout: float = 20.0,
        *,
        transport: Transport = _http,
    ) -> None:
        if host not in _LOOPBACKS:
            raise ValueError("Ollama host must be 127.0.0.1 or ::1")
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("invalid Ollama port")
        if type(timeout) not in (int, float) or not 0 < timeout <= 120:
            raise ValueError("Ollama timeout must be greater than 0 and at most 120 seconds")
        self._host, self._port, self._timeout = host, port, timeout
        self._transport = transport

    def _json(self, method: str, path: str, payload: dict | None = None) -> dict:
        try:
            body = None if payload is None else json.dumps(
                payload, ensure_ascii=False, allow_nan=False
            ).encode("utf-8")
        except (UnicodeError, ValueError):
            raise OllamaError("local Ollama input is not valid JSON text") from None
        if body is not None and len(body) > _MAX_REQUEST:
            raise OllamaError("local Ollama request is too large")
        try:
            status, raw = self._transport(
                self._host, self._port, self._timeout, method, path, body
            )
        except (OSError, http.client.HTTPException):
            raise OllamaError("local Ollama connection failed") from None
        if status != 200:
            raise OllamaError("local Ollama returned a non-success HTTP status")
        if len(raw) > _MAX_RESPONSE:
            raise OllamaError("local Ollama response is too large")
        try:
            data = json.loads(raw.decode("utf-8"))
        except (ValueError, RecursionError):
            raise OllamaError("local Ollama returned invalid JSON") from None
        if not isinstance(data, dict) or "error" in data:
            raise OllamaError("local Ollama returned an invalid result")
        return data

    def version(self) -> str:
        version = self._json("GET", "/api/version").get("version")
        if not isinstance(version, str) or not _VERSION.fullmatch(version):
            raise OllamaError("local Ollama returned an invalid version")
        return version

    def installed(self, candidates: tuple[str, ...]) -> tuple[str, ...]:
        """Return only known choices. Never expose arbitrary service metadata."""
        models = self._json("GET", "/api/tags").get("models")
        if not isinstance(models, list):
            raise OllamaError("invalid local model list")
        names = set()
        for item in models:
            if not isinstance(item, dict) or not isinstance(item.get("name"), str):
                raise OllamaError("invalid local model entry")
            names.add(item["name"])
        return tuple(name for name in candidates if name in names)

    def generate(self, model: str, prompt: str, *, transient: bool = False) -> Generation:
        if not isinstance(model, str) or not _MODEL.fullmatch(model):
            raise ValueError("invalid Ollama model name")
        if not isinstance(prompt, str) or not prompt or len(prompt) > _MAX_REQUEST:
            raise ValueError("invalid Ollama prompt")
        started = time.monotonic()
        payload = {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "options": {"num_predict": 64},
        }
        if transient:
            payload["keep_alive"] = 0
            payload["options"]["num_ctx"] = 2048
        if model in _MUSE_GLIMMER_ALIASES or (transient and model == "qwen3.5:9b"):
            # Reserve the short generation budget for the visible reply.
            payload["think"] = False
        data = self._json("POST", "/api/generate", payload)
        elapsed_ms = (time.monotonic() - started) * 1000
        if data.get("done") is not True or not isinstance(data.get("response"), str):
            raise OllamaError("local Ollama did not complete generation")
        if not data["response"].strip():
            raise OllamaError("local Ollama returned an empty reply")
        count = _int_or_none(data.get("eval_count"))
        duration = _int_or_none(data.get("eval_duration"))
        load = _int_or_none(data.get("load_duration"))
        return Generation(
            data["response"], elapsed_ms, None if load is None else load / 1e6, count,
            count * 1e9 / duration if duration and count is not None else None,
        )

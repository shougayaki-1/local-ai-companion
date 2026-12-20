"""Run a local, file-only ASR benchmark. No transcript or input path in its report."""

from __future__ import annotations

import argparse
from collections.abc import Callable
import json
import math
import os
from pathlib import Path
import platform
import statistics
import sys
import time
import unicodedata
import wave

RATE = 16_000
MAX_FRAMES = RATE * 60
MAX_REFERENCE_BYTES = 4_096


class BenchmarkError(ValueError):
    pass


def read_pcm(path: Path) -> bytes:
    try:
        with wave.open(str(path), "rb") as wav:
            if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, RATE):
                raise BenchmarkError("WAV must be 16 kHz mono 16-bit PCM")
            frames = wav.getnframes()
            if not 0 < frames <= MAX_FRAMES:
                raise BenchmarkError("WAV duration must be greater than zero and at most 60 seconds")
            pcm = wav.readframes(frames)
            if len(pcm) != frames * 2:
                raise BenchmarkError("WAV data is truncated")
            return pcm
    except (OSError, EOFError, wave.Error):
        raise BenchmarkError("Could not read the local PCM WAV") from None


def _normalize(text: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFKC", text).casefold()
        if not c.isspace() and not unicodedata.category(c).startswith("P")
    )


def _cer(reference: str, hypothesis: str) -> float:
    source, target = _normalize(reference), _normalize(hypothesis)
    if not source:
        raise BenchmarkError("Reference needs non-punctuation text")
    if len(target) > MAX_REFERENCE_BYTES:
        raise BenchmarkError("Engine transcript is too long to score")
    previous = list(range(len(target) + 1))
    for i, a in enumerate(source, 1):
        row = [i]
        for j, b in enumerate(target, 1):
            row.append(min(row[-1] + 1, previous[j] + 1, previous[j - 1] + (a != b)))
        previous = row
    return previous[-1] / len(source)


def _peak_working_set() -> int | None:
    if sys.platform == "win32":
        # PROCESS_MEMORY_COUNTERS.PEAKWORKINGSETSIZE, not dedicated GPU memory.
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [
                ("size", wintypes.DWORD), ("page_faults", wintypes.DWORD),
                ("peak_ws", ctypes.c_size_t), ("ws", ctypes.c_size_t),
                ("peak_paged", ctypes.c_size_t), ("paged", ctypes.c_size_t),
                ("peak_nonpaged", ctypes.c_size_t), ("nonpaged", ctypes.c_size_t),
                ("pagefile", ctypes.c_size_t), ("peak_pagefile", ctypes.c_size_t),
            ]

        counters = Counters()
        counters.size = ctypes.sizeof(counters)
        get_process = ctypes.windll.kernel32.GetCurrentProcess
        get_process.restype = wintypes.HANDLE
        get_info = ctypes.windll.psapi.GetProcessMemoryInfo
        get_info.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        get_info.restype = wintypes.BOOL
        if get_info(get_process(), ctypes.byref(counters), counters.size):
            return int(counters.peak_ws)
        return None
    if sys.platform == "darwin" or sys.platform.startswith("linux"):
        import resource

        value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return int(value if sys.platform == "darwin" else value * 1024)
    return None


def measure(
    pcm: bytes, factory: Callable[[], Callable[[bytes], str]], *,
    runs: int = 3, reference: str | None = None,
    clock: Callable[[], float] = time.perf_counter,
) -> dict[str, object]:
    if not 1 <= runs <= 20:
        raise BenchmarkError("Repeat count must be 1–20")
    if not 0 < len(pcm) <= MAX_FRAMES * 2 or len(pcm) % 2:
        raise BenchmarkError("Invalid PCM buffer length")
    if reference is not None and (len(reference) > MAX_REFERENCE_BYTES or not _normalize(reference)):
        raise BenchmarkError("Reference is empty, punctuation-only or too long")
    span = len(pcm) / (2 * RATE)
    started = clock()
    transcribe = factory()
    init_time = clock() - started
    samples, errors = [], []
    for _ in range(runs):
        started = clock()
        transcript = transcribe(pcm)
        samples.append(clock() - started)
        if not isinstance(transcript, str):
            raise BenchmarkError("Engine returned an invalid transcript")
        if reference is not None:
            errors.append(_cer(reference, transcript))
    peak = _peak_working_set()
    ordered = sorted(samples)
    return {
        "audio_seconds": span, "runs": runs, "engine_init_ms": init_time * 1000,
        "first_transcription_ms": samples[0] * 1000,
        "cold_first_result_ms": (init_time + samples[0]) * 1000,
        "median_transcription_ms": statistics.median(samples) * 1000,
        "p95_transcription_ms": ordered[math.ceil(0.95 * runs) - 1] * 1000,
        "median_realtime_factor": statistics.median(samples) / span,
        "process_peak_working_set_bytes": peak,
        "median_cer": statistics.median(errors) if errors else None,
    }


def _engine(name: str, model_dir: Path | None, device: str) -> Callable[[bytes], str]:
    if name == "stub":
        return lambda _pcm: ""
    if model_dir is None or not model_dir.is_dir():
        raise BenchmarkError("An existing local model directory is required")
    os.environ["HF_HUB_OFFLINE"] = "1"
    model = model_dir.resolve()
    if not (model / "config.json").is_file():
        raise BenchmarkError("Local model config.json is missing")
    if name == "mlx":
        if not any((model / name).is_file() for name in ("model.safetensors", "weights.safetensors", "weights.npz")):
            raise BenchmarkError("Local MLX weights are missing")
        import mlx_whisper
        import numpy as np

        def transcribe(pcm: bytes) -> str:
            waveform = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
            return mlx_whisper.transcribe(
                waveform, path_or_hf_repo=str(model), language="ja",
                temperature=0.0, condition_on_previous_text=False,
            )["text"]

        return transcribe

    if not (model / "model.bin").is_file() or not (model / "tokenizer.json").is_file():
        raise BenchmarkError("Local faster-whisper model.bin and tokenizer.json are required")
    import numpy as np
    from faster_whisper import WhisperModel

    whisper = WhisperModel(
        str(model), device=device, compute_type="float32" if device == "cpu" else "float16",
        local_files_only=True,
    )

    def transcribe(pcm: bytes) -> str:
        waveform = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
        segments, _info = whisper.transcribe(
            waveform, beam_size=1, language="ja", temperature=0.0,
            condition_on_previous_text=False, vad_filter=False,
        )
        return "".join(segment.text for segment in segments)

    return transcribe


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", required=True, choices=("stub", "mlx", "faster"))
    parser.add_argument("--model-dir", type=Path)
    audio = parser.add_mutually_exclusive_group(required=True)
    audio.add_argument("--synthetic", action="store_true", help="0.25 seconds of generated silence; stub only")
    audio.add_argument("--wav", type=Path, help="Local, consented 16 kHz mono 16-bit PCM WAV")
    parser.add_argument("--reference", type=Path, help="Optional UTF-8 transcription file; never printed")
    parser.add_argument("--device", choices=("cpu", "cuda"))
    parser.add_argument("--runs", type=int, default=3)
    args = parser.parse_args(argv)
    try:
        if args.engine != "faster" and args.device is not None:
            raise BenchmarkError("--device applies only to faster")
        if args.engine == "stub" and (args.model_dir is not None or args.reference is not None):
            raise BenchmarkError("Stub has no model or speech accuracy; omit model and reference")
        if args.synthetic and args.engine != "stub":
            raise BenchmarkError("Generated silence is for the stub smoke test only")
        reference = None
        if args.reference:
            with args.reference.open("rb") as file:
                raw_reference = file.read(MAX_REFERENCE_BYTES + 1)
            if len(raw_reference) > MAX_REFERENCE_BYTES:
                raise BenchmarkError("Reference file must be at most 4096 bytes")
            reference = raw_reference.decode("utf-8")
        pcm = bytes(RATE // 2) if args.synthetic else read_pcm(args.wav)
        device = args.device or "cpu"
        report = measure(pcm, lambda: _engine(args.engine, args.model_dir, device), runs=args.runs, reference=reference)
    except BenchmarkError as exc:
        print(f"Benchmark unavailable: {exc}", file=sys.stderr)
        return 2
    except ImportError:
        print("Benchmark unavailable: optional local ASR engine is not installed", file=sys.stderr)
        return 2
    except (UnicodeError, OSError, RuntimeError, ValueError, TypeError, KeyError) as exc:
        print(f"Benchmark unavailable: local input or ASR engine failed ({type(exc).__name__})", file=sys.stderr)
        return 2
    report.update({
        "engine": args.engine, "device": device if args.engine == "faster" else None,
        "mode": "stub_only" if args.engine == "stub" else "local_model",
        "platform": platform.system(), "architecture": platform.machine(),
    })
    print(json.dumps(report, allow_nan=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

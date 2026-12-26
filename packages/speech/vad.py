"""Energy gate for individual consented synthetic clips, not a speech classifier.

Pass one speaker per call. Tones and sustained noise can also trigger this gate.
No files, shared speaker state, microphones or model downloads.
"""

from array import array
from io import BytesIO
import sys
import wave


_MAX_SECONDS = 60
_MIN_RMS = 160  # approximately -46 dBFS for signed 16-bit samples
_MIN_ACTIVE_WINDOWS = 3
_GAP_MS = 200
_PAD_MS = 100


def _active(window: array) -> bool:
    # Compare variance against squared RMS threshold, rejecting DC offsets.
    n = len(window)
    return n * sum(x * x for x in window) - sum(window) ** 2 >= (n * _MIN_RMS) ** 2


def speech_intervals(pcm: bytes, sample_rate: int) -> tuple[tuple[int, int], ...]:
    """Return half-open sample ranges in mono signed little-endian PCM16.

    Group active 20 ms windows separated by less than 200 ms of quiet.
    Discard groups with under 60 ms of activity, then pad both ends by 100 ms.
    """
    if type(sample_rate) is not int or not 8_000 <= sample_rate <= 48_000:
        raise ValueError("expected an 8–48 kHz sample rate")
    if type(pcm) is not bytes or len(pcm) % 2 or len(pcm) > 2 * sample_rate * _MAX_SECONDS:
        raise ValueError("expected up to 60 seconds of PCM16")
    samples = array("h", pcm)
    if sys.byteorder != "little":
        samples.byteswap()
    width = sample_rate // 50
    gap = sample_rate * _GAP_MS // 1000
    pad = sample_rate * _PAD_MS // 1000
    intervals = []
    start = end = count = 0
    for i in range(0, len(samples) - width + 1, width):
        if not _active(samples[i:i + width]):
            continue
        if not count or i - end >= gap:
            if count >= _MIN_ACTIVE_WINDOWS:
                intervals.append((max(0, start - pad), end + pad))
            start, count = i, 0
        end = i + width
        count += 1
    if count >= _MIN_ACTIVE_WINDOWS:
        intervals.append((max(0, start - pad), min(len(samples), end + pad)))
    return tuple(intervals)


def trim_wav(data: bytes) -> bytes:
    """Trim outer silence only. Return empty bytes when no activity survives."""
    if type(data) is not bytes:
        raise ValueError("expected WAV bytes")
    try:
        with wave.open(BytesIO(data), "rb") as source:
            if (source.getnchannels(), source.getsampwidth()) != (1, 2):
                raise ValueError("expected mono PCM16 WAV")
            rate = source.getframerate()
            frames = source.getnframes()
            if not 0 < frames <= rate * _MAX_SECONDS or rate > 48_000:
                raise ValueError("invalid WAV duration or rate")
            pcm = source.readframes(frames + 1)
            if len(pcm) != frames * 2:
                raise ValueError("invalid WAV payload length")
    except (EOFError, wave.Error, RuntimeError):
        raise ValueError("invalid WAV input") from None
    spans = speech_intervals(pcm, rate)
    if not spans:
        return b""
    output = BytesIO()
    with wave.open(output, "wb") as target:
        target.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        target.writeframes(pcm[2 * spans[0][0]:2 * spans[-1][1]])
    return output.getvalue()

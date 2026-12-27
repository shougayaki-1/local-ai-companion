"""Bounded per-speaker assembly of already-decoded Discord PCM (not a decoder).

Use only after a trusted controller has admitted a current personal capture
permit. The caller must clear this object on revocation, pause, or leave.
No files, network, Opus/DAVE implementation, model, or recording device here.
"""
from array import array
from io import BytesIO
import sys
import wave

SAMPLE_RATE = 48_000
FRAME_SAMPLES = 960  # 20 ms, per channel
FRAME_BYTES = FRAME_SAMPLES * 2 * 2  # signed little-endian stereo PCM16
MAX_FRAMES = 400  # 8 seconds per speaker
_MIN_ACTIVE = 3
_END_QUIET = 10
_RMS = 160
_MAX_GAP_MS = 60


def _mono(frame: bytes) -> array:
    stereo = array("h", frame)
    if sys.byteorder != "little":
        stereo.byteswap()
    return array("h", ((stereo[i] + stereo[i + 1]) // 2 for i in range(0, len(stereo), 2)))


def _active(samples: array) -> bool:
    # Energy only: reject DC and silence, not a speech or noise classifier.
    n = len(samples)
    return n * sum(x * x for x in samples) - sum(samples) ** 2 >= (n * _RMS) ** 2


class DecodedPcmTurn:
    """Keep one bounded, single-speaker utterance in process memory only.

    The earliest active frame determines capture time. A gap/out-of-order
    input never produces an incomplete utterance. Overflow discards the whole
    turn and waits for silence or a new capture, rather than truncating it.
    """

    def __init__(self) -> None:
        self._pcm = array("h")
        self._first: int | None = None
        self._last: int | None = None
        self._active_count = self._quiet = 0
        self._blocked = False

    @property
    def speaking(self) -> bool:
        return self._first is not None or self._blocked

    def clear(self) -> None:
        self._pcm = array("h")
        self._first = self._last = None
        self._active_count = self._quiet = 0
        self._blocked = False

    def _reset_turn(self) -> None:
        self._pcm = array("h")
        self._first = None
        self._active_count = self._quiet = 0

    def _block(self) -> None:
        self._reset_turn()
        self._blocked = True

    def feed(self, timestamp_ms: int, frame: bytes) -> tuple[int, bytes] | None:
        if (type(timestamp_ms) is not int or not 0 <= timestamp_ms <= 2**53
                or type(frame) is not bytes or len(frame) != FRAME_BYTES):
            self._block()
            return None
        previous = self._last
        if previous is not None and timestamp_ms <= previous:
            self._block()
            return None
        self._last = timestamp_ms
        if previous is not None and timestamp_ms - previous > _MAX_GAP_MS and self.speaking:
            self._block()
        mono = _mono(frame)
        active = _active(mono)
        if self._blocked:
            self._quiet = 0 if active else self._quiet + 1
            if self._quiet >= _END_QUIET:
                self._blocked = False
                self._quiet = 0
            return None
        if self._first is None:
            if not active:
                return None
            self._first = timestamp_ms
        if len(self._pcm) >= MAX_FRAMES * FRAME_SAMPLES:
            self._block()
            return None
        self._pcm.extend(mono)
        self._active_count += int(active)
        self._quiet = 0 if active else self._quiet + 1
        if self._quiet >= _END_QUIET:
            return self.finish()
        return None

    def finish(self) -> tuple[int, bytes] | None:
        """Flush only on confirmed speech end, not on a consent/scope loss."""
        first = self._first
        if self._blocked or first is None or self._active_count < _MIN_ACTIVE:
            self._reset_turn()
            return None
        # Drop trailing silence, and snapshot the bounded local PCM before
        # clearing its original buffer. The ASR callback may retain a copy;
        # native adapter cancellation and memory-only handling remain required.
        end = len(self._pcm) - self._quiet * FRAME_SAMPLES
        samples = self._pcm[:end]
        self._reset_turn()
        if sys.byteorder != "little":
            samples.byteswap()
        output = BytesIO()
        with wave.open(output, "wb") as target:
            target.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
            target.writeframes(samples.tobytes())
        return first, output.getvalue()

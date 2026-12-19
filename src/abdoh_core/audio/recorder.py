"""Record until silence. Speech is detected by the VAD, or by loudness (RMS) as a fallback."""

from collections.abc import Callable

import numpy as np

from abdoh_core.audio.mic import BYTES_PER_SECOND

MIN_THRESHOLD = 300.0
# Someone who has talked this long is saying something long: a short breath between two
# sentences ("... and then solve. So basically ...") must not end the recording.
LONG_TALK_SECONDS = 4.0
LONG_PAUSE_SECONDS = 1.2
MAX_THRESHOLD = 1500.0


def rms(block: bytes) -> float:
    samples = np.frombuffer(block, dtype=np.int16).astype(np.float32)
    return float(np.sqrt(np.mean(samples**2))) if samples.size else 0.0


def peak(block: bytes) -> int:
    """The loudest sample in the block (0 to 32768)."""
    samples = np.frombuffer(block, dtype=np.int16).astype(np.int32)
    return int(np.abs(samples).max()) if samples.size else 0


def estimate_threshold(audio: bytes, block_bytes: int = 3200) -> float:
    """Speech threshold from recent audio: a few times the background noise level."""
    blocks = [audio[i : i + block_bytes] for i in range(0, len(audio), block_bytes)]
    levels = [rms(b) for b in blocks if b]
    if not levels:
        return MIN_THRESHOLD
    noise_floor = float(np.percentile(levels, 20))
    return min(MAX_THRESHOLD, max(MIN_THRESHOLD, noise_floor * 3))


def energy_detector(threshold: float) -> Callable[[bytes], bool]:
    """Fallback speech detector: a block is speech if it's louder than threshold."""
    return lambda block: rms(block) >= threshold


def record_until_silence(
    read: Callable[[], bytes],
    is_speech: Callable[[bytes], bool],
    silence_seconds: float = 1.0,
    max_seconds: float = 10.0,
    wait_seconds: float | None = None,
    long_pause_seconds: float | None = None,
) -> bytes:
    """Read blocks until `silence_seconds` of quiet after speech, or `max_seconds` total.

    Before any speech is heard, recording stops after `wait_seconds` of quiet
    (defaults to `silence_seconds`). Once `LONG_TALK_SECONDS` of speech were heard, the pause
    that ends it is `long_pause_seconds` (if longer). Returns b"" if no speech was heard at all.
    """
    wait_seconds = silence_seconds if wait_seconds is None else wait_seconds
    # Count bytes rather than seconds to avoid float drift.
    max_bytes = round(max_seconds * BYTES_PER_SECOND)
    silence_bytes = round(silence_seconds * BYTES_PER_SECOND)
    wait_bytes = round(wait_seconds * BYTES_PER_SECOND)
    long_bytes = round(max(silence_seconds, long_pause_seconds or 0) * BYTES_PER_SECOND)
    long_talk = round(LONG_TALK_SECONDS * BYTES_PER_SECOND)
    chunks: list[bytes] = []
    total = quiet = spoken = 0
    heard_speech = False
    while total < max_bytes:
        block = read()
        chunks.append(block)
        total += len(block)
        if is_speech(block):
            heard_speech = True
            quiet = 0
            spoken += len(block)
        else:
            quiet += len(block)
        pause = long_bytes if spoken >= long_talk else silence_bytes
        if quiet >= (pause if heard_speech else wait_bytes):
            break
    return b"".join(chunks) if heard_speech else b""

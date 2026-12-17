"""What you've said so far while dictating to Codoh, as text, while you talk (story 264).

The speech models Abdoh runs (Parakeet, Canary, Whisper) take a whole recording, not a stream.
So the recording is cut into pieces at your pauses: a piece that has ended is transcribed once
and kept, and the piece you're still saying is transcribed again as it grows (every half a
second or so). With the Arabic cloud recognizer on, each transcription is also a network call:
then only the finished pieces are transcribed, so the text comes piece by piece.
"""

from collections.abc import Callable

import numpy as np

from abdoh.audio.mic import BYTES_PER_SECOND
from abdoh.audio.recorder import rms

BLOCK = BYTES_PER_SECOND // 10  # 0.1 s
PAUSE_SECONDS = 0.6  # this much quiet after some speech ends a piece
SPEECH_SECONDS = 0.8  # ... once a piece has this much speech
LONGEST_SECONDS = 15.0  # a piece longer than this is cut at its quietest moment anyway
GROWN_SECONDS = 0.5  # the piece being said is transcribed again when it grew this much
QUIETEST = 60.0  # the lowest loudness taken for talk (quiet microphones: never a fixed 300)


class LiveText:
    """`update(audio)` with the whole recording so far gives the text so far; `finish(audio)`
    the whole text, with the last piece transcribed."""

    def __init__(self, transcribe: Callable[[bytes], str], partials: bool = True):
        self.transcribe = transcribe
        self.partials = partials
        self.done = 0  # bytes of the recording already in finished pieces
        self.pieces: list[str] = []
        self.partial = ""
        self.partial_size = 0

    @property
    def text(self) -> str:
        return " ".join(p for p in [*self.pieces, self.partial] if p).strip()

    def update(self, audio: bytes) -> str:
        threshold = _threshold(audio)
        while True:
            open_ = audio[self.done :]
            cut = _cut(open_, threshold)
            if cut is None:
                break
            self._keep(open_[:cut], threshold)
            self.done += cut
            self.partial, self.partial_size = "", 0
        open_ = audio[self.done :]
        grown = len(open_) - self.partial_size >= GROWN_SECONDS * BYTES_PER_SECOND
        if self.partials and grown and _speech(open_, threshold) > 0:
            self.partial = self.transcribe(open_).strip()
            self.partial_size = len(open_)
        return self.text

    def finish(self, audio: bytes) -> str:
        self.partials = False  # the last piece is transcribed once, below
        self.update(audio)
        threshold = _threshold(audio)
        self.partial = ""
        rest = audio[self.done :]
        if len(rest) >= BYTES_PER_SECOND // 4:  # always: a quiet voice may not look like talk
            self._keep(rest, threshold, sure=True)
        self.done = len(audio)
        return self.text

    def _keep(self, piece: bytes, threshold: float, sure: bool = False) -> None:
        if sure or _speech(piece, threshold) >= 2:  # 0.2 s that sound like someone talking
            said = self.transcribe(piece).strip()
            if said:
                self.pieces.append(said)


def _threshold(audio: bytes) -> float:
    """Talk is louder than this: a few times the room's own noise."""
    levels = [rms(b) for b in _blocks(audio)]
    if not levels:
        return QUIETEST
    noise, loud = np.percentile(levels, [10, 90])
    return max(QUIETEST, min(float(noise) * 3, float(loud) / 2))  # talk without a break: still talk


def _blocks(audio: bytes) -> list[bytes]:
    return [audio[i : i + BLOCK] for i in range(0, len(audio) - len(audio) % BLOCK, BLOCK)]


def _speech(audio: bytes, threshold: float) -> int:
    return sum(1 for b in _blocks(audio) if rms(b) >= threshold)


def _cut(audio: bytes, threshold: float) -> int | None:
    """Where the first finished piece of `audio` ends (bytes), or None while it goes on."""
    blocks = _blocks(audio)
    pause, need = round(PAUSE_SECONDS * 10), round(SPEECH_SECONDS * 10)
    spoken = quiet = 0
    for i, block in enumerate(blocks):
        if rms(block) >= threshold:
            spoken += 1
            quiet = 0
        else:
            quiet += 1
            if spoken >= need and quiet >= pause:
                return (i + 1 - quiet // 2) * BLOCK  # in the middle of the pause
    longest = round(LONGEST_SECONDS * 10)
    if len(blocks) > longest:  # no pause: at the quietest moment of its second half
        start = longest // 2
        quietest = min(range(start, longest), key=lambda i: rms(blocks[i]))
        return (quietest + 1) * BLOCK
    return None

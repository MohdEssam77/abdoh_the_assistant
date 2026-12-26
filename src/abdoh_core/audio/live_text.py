"""What you've said so far while dictating, as text, while you talk.

The speech models (Parakeet, Canary, Whisper) take a whole recording, not a stream.
So the recording is cut into pieces at your pauses: a piece that has ended is transcribed once
and kept, and the piece you're still saying is transcribed again as it grows (every half a
second or so). With the Arabic cloud recognizer on, each transcription is also a network call:
then only the finished pieces are transcribed, so the text comes piece by piece.

A line break of the user's own (Shift+Enter) ends a piece too: what was said before it stays on
its line, also when they didn't pause.
"""

import re
from collections.abc import Callable

import numpy as np

from abdoh_core.audio.mic import BYTES_PER_SECOND
from abdoh_core.audio.recorder import rms

BLOCK = BYTES_PER_SECOND // 10  # 0.1 s
PAUSE_SECONDS = 0.6  # this much quiet after some speech ends a piece
SPEECH_SECONDS = 0.8  # ... once a piece has this much speech
LONGEST_SECONDS = 15.0  # a piece longer than this is cut at its quietest moment anyway
GROWN_SECONDS = 0.5  # the piece being said is transcribed again when it grew this much
QUIETEST = 60.0  # the lowest loudness taken for talk (quiet microphones: never a fixed 300)


class LiveText:
    """`update(audio)` with the whole recording so far gives the text so far; `finish(audio)`
    the whole text, with the last piece transcribed. `breaks`: where a new line starts, in bytes
    of the recording; it may grow meanwhile."""

    def __init__(
        self,
        transcribe: Callable[[bytes], str],
        partials: bool = True,
        breaks: list[int] | None = None,
    ):
        self.transcribe = transcribe
        self.partials = partials
        self.levels: list[float] = []  # how loud each block of the recording is, measured once
        self.done = 0  # bytes of the recording already in finished pieces
        self.pieces: list[str] = []
        self.breaks = breaks if breaks is not None else []
        self.broken = 0  # how many of them are in the text
        self.partial = ""
        self.partial_size = 0

    @property
    def text(self) -> str:
        said = " ".join(p for p in [*self.pieces, self.partial] if p)
        return re.sub(r" *\n *", "\n", said).strip(" ")

    def update(self, audio: bytes) -> str:
        for at in range(len(self.levels) * BLOCK, len(audio) - BLOCK + 1, BLOCK):
            self.levels.append(rms(audio[at : at + BLOCK]))
        threshold = _threshold(self.levels)
        while True:
            said = self.levels[self.done // BLOCK :]  # a piece ends between two blocks
            line = self._line_ends()
            cut = _cut(said if line is None else said[:line], threshold)
            if cut is None and line is None:
                break
            ends = cut is None  # the line's last piece
            cut = line if cut is None else cut
            if _speech(said[:cut], threshold) >= 2:  # 0.2 s that sound like someone talking
                self._keep(audio[self.done : self.done + cut * BLOCK])
            self.done += cut * BLOCK
            if ends:
                self.pieces.append("\n")
                self.broken += 1
            self.partial, self.partial_size = "", 0
        size = len(audio) - self.done
        grown = size - self.partial_size >= GROWN_SECONDS * BYTES_PER_SECOND
        if self.partials and grown and _speech(said, threshold) > 0:
            self.partial = self.transcribe(audio[self.done :]).strip()
            self.partial_size = size
        return self.text

    def _line_ends(self) -> int | None:
        """In how many blocks the next line break comes (None: there's none, or its sound isn't
        measured yet)."""
        if self.broken >= len(self.breaks):
            return None
        at = self.breaks[self.broken] // BLOCK
        return max(0, at - self.done // BLOCK) if at <= len(self.levels) else None

    def finish(self, audio: bytes) -> str:
        self.partials = False  # the last piece is transcribed once, below
        self.update(audio)
        self.partial = ""
        rest = audio[self.done :]
        if len(rest) >= BYTES_PER_SECOND // 4:  # always: a quiet voice may not look like talk
            self._keep(rest)
        self.done = len(audio)
        return self.text.rstrip()

    def _keep(self, piece: bytes) -> None:
        said = self.transcribe(piece).strip()
        if said:
            self.pieces.append(said)


def _threshold(levels: list[float]) -> float:
    """Talk is louder than this: a few times the room's own noise."""
    if not levels:
        return QUIETEST
    noise, loud = np.percentile(levels, [10, 90])
    return max(QUIETEST, min(float(noise) * 3, float(loud) / 2))  # talk without a break: still talk


def _speech(levels: list[float], threshold: float) -> int:
    return sum(1 for level in levels if level >= threshold)


def _cut(levels: list[float], threshold: float) -> int | None:
    """After how many blocks the first finished piece ends, or None while it goes on."""
    pause, need = round(PAUSE_SECONDS * 10), round(SPEECH_SECONDS * 10)
    spoken = quiet = 0
    for i, level in enumerate(levels):
        if level >= threshold:
            spoken += 1
            quiet = 0
        else:
            quiet += 1
            if spoken >= need and quiet >= pause:
                return i + 1 - quiet // 2  # in the middle of the pause
    longest = round(LONGEST_SECONDS * 10)
    if len(levels) > longest:  # no pause: at the quietest moment of its second half
        return min(range(longest // 2, longest), key=levels.__getitem__) + 1
    return None

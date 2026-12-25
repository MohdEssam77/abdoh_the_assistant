"""Abdoh sings (a wake-up call's "Sing to me"): its own voice put on the notes of "Are you
sleeping?", an old tune that belongs to nobody.

A voice says each line; what the mouth does (which frequencies are strong, moment by moment) is
kept, and its pitch is replaced by the tune's: a vocoder, in numpy only. No AI, no network, and a
few tenths of a second of work for a verse."""

from __future__ import annotations

import re
from collections.abc import Callable

import numpy as np

BEAT = 0.52  # seconds
KEY = 196.0  # Hz of the tune's first note: a height that suits high and low voices
# The tune's lines: (semitones above the first note, beats) each. Every line is sung twice.
TUNE = (
    ((0, 1), (2, 1), (4, 1), (0, 1)),
    ((4, 1), (5, 1), (7, 2)),
    ((7, 0.75), (9, 0.25), (7, 0.75), (5, 0.25), (4, 1), (0, 1)),
    ((0, 1), (-5, 1), (0, 2)),
)
_WINDOW, _HOP = 1024, 256
_SMOOTH = 170.0  # Hz: the voice's own pitch disappears in this, the vowels stay
_HISS = 4000.0  # Hz: above this an "s" or "f" is louder than below


def verse(name: str = "", own: str = "") -> list[str]:
    """The lines to sing, or your own words cut into lines (as many as the tune's)."""
    if own.strip():
        lines = [x.strip() for x in re.split(r"[.,;:!?\n]+", own) if x.strip()][:8]
        return lines if len(lines) > 1 else lines * 4
    who = name or "Sleepyhead"
    each = ("Are you sleeping?", f"{who}!", "Morning bells are ringing!", "Ding, dang, dong!")
    return [line for line in each for _ in range(2)]


def sing(lines: list[str], say: Callable[[str], tuple | None]) -> tuple[np.ndarray, int] | None:
    """The song as (samples, rate). `say(text)` gives a line in the voice, as (samples, rate),
    or None when it can't: then there's no song."""
    spoken: dict[str, np.ndarray] = {}
    rate, parts = 0, []
    for number, line in enumerate(lines):
        if line not in spoken:
            got = say(line)
            if got is None:
                return None
            rate = got[1]
            spoken[line] = _trimmed(_floats(got[0]), rate)
            if len(spoken[line]) < _WINDOW:
                return None
        # Eight lines are the tune as it goes, two of each; fewer take one line of it each
        notes = TUNE[(number // 2 if len(lines) == 8 else number) % len(TUNE)]
        parts.append(_on_notes(spoken[line], rate, notes))
    if not parts:
        return None
    song = np.concatenate(parts)
    loudest = float(np.max(np.abs(song))) or 1.0
    return (song * (0.85 / loudest)).astype(np.float32), rate


def _floats(samples) -> np.ndarray:
    samples = np.asarray(samples).reshape(-1)
    if samples.dtype.kind == "i":
        return samples.astype(np.float64) / np.iinfo(samples.dtype).max
    return samples.astype(np.float64)


def _trimmed(voice: np.ndarray, rate: int) -> np.ndarray:
    """Without the silence around it, so the first word is on the first note."""
    loud = np.flatnonzero(np.abs(voice) > 0.03 * (np.max(np.abs(voice), initial=0.0) or 1.0))
    if not len(loud):
        return voice[:0]
    edge = int(0.02 * rate)
    return voice[max(0, loud[0] - edge) : loud[-1] + edge]


def _frames(sound: np.ndarray) -> np.ndarray:
    count = 1 + max(0, len(sound) - _WINDOW) // _HOP
    at = np.arange(_WINDOW)[None, :] + _HOP * np.arange(count)[:, None]
    return np.fft.rfft(sound[at] * np.hanning(_WINDOW), axis=1)


def _on_notes(voice: np.ndarray, rate: int, notes) -> np.ndarray:
    """One line of the tune: the voice stretched over its notes."""
    seconds = BEAT * sum(beats for _, beats in notes)
    length = int(seconds * rate) + _WINDOW
    hertz = np.fft.rfftfreq(_WINDOW, 1 / rate)
    size = np.abs(_frames(np.pad(voice, (0, _WINDOW))))

    # The mouth: each moment's spectrum without the fine lines of the voice's own pitch
    width = max(1, int(round(_SMOOTH / hertz[1])))
    shape = np.hanning(2 * width + 1)
    shape /= shape.sum()
    padded = np.pad(size, ((0, 0), (width, width)), mode="edge")
    mouth = np.stack([np.convolve(row, shape, mode="valid") for row in padded])

    # Stretched over the line, with a breath at its end
    carrier, noise = _carriers(notes, rate, length)
    steps = 1 + (length - _WINDOW) // _HOP
    held = max(2, int(steps * 0.93))
    where = np.minimum(np.linspace(0, len(mouth) - 1, held), len(mouth) - 1)
    low = where.astype(int)
    part = (where - low)[:, None]
    mouth = mouth[low] * (1 - part) + mouth[np.minimum(low + 1, len(mouth) - 1)] * part
    mouth = np.concatenate([mouth, np.zeros((steps - held, mouth.shape[1]))])

    # An "s" stays a hiss, a vowel gets the note
    high = np.sum(mouth[:, hertz >= _HISS] ** 2, axis=1)
    rest = np.sum(mouth[:, hertz < _HISS] ** 2, axis=1) + 1e-12
    hiss = np.clip(high / rest - 0.5, 0.0, 1.0)[:, None]
    made = mouth * (carrier[:steps] * (1 - hiss) + noise[:steps] * hiss)

    out, weight = np.zeros(length + _WINDOW), np.zeros(length + _WINDOW)
    window = np.hanning(_WINDOW)
    for i, piece in enumerate(np.fft.irfft(made, _WINDOW, axis=1)):
        out[i * _HOP : i * _HOP + _WINDOW] += piece * window
        weight[i * _HOP : i * _HOP + _WINDOW] += window**2
    out = out / np.maximum(weight, 0.1)
    return out[: int(seconds * rate)]


def _carriers(notes, rate: int, length: int) -> tuple[np.ndarray, np.ndarray]:
    """What the mouth shapes: the tune as a bright tone (every overtone equally strong), and
    noise. As spectra, frame by frame."""
    pitch = np.concatenate(
        [np.full(int(beats * BEAT * rate), KEY * 2 ** (tone / 12)) for tone, beats in notes]
    )
    pitch = np.pad(pitch, (0, max(0, length - len(pitch))), mode="edge")[:length]
    glide = int(0.05 * rate)  # from note to note like a voice, not like an organ
    pitch = np.convolve(np.pad(pitch, glide, mode="edge"), np.ones(glide) / glide, "same")
    pitch = pitch[glide : glide + length]
    time = np.arange(length) / rate
    pitch = pitch * (1 + 0.008 * np.sin(2 * np.pi * 5.2 * time))  # vibrato
    phase = 2 * np.pi * np.cumsum(pitch) / rate
    top = int(min(rate / 2, 9000) / pitch.min())
    tone = np.zeros(length)
    for n in range(1, top + 1):  # each overtone in a phase of its own: no clicks
        tone += np.cos(n * phase + np.pi * n * n / top) * (n * pitch < rate / 2)
    noise = np.random.default_rng(7).normal(size=length)
    tone, noise = _frames(tone), _frames(noise)
    return tone / np.mean(np.abs(tone)), noise / np.mean(np.abs(noise))

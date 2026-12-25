"""Abdoh sings a wake-up call: the notes are the tune's, whatever the voice's own pitch is."""

import numpy as np

from abdoh import song

RATE = 22050


def voice(text):
    """A made-up voice: a buzz at 120 Hz, as 16-bit samples with silence around it."""
    time = np.arange(int(0.8 * RATE)) / RATE
    buzz = sum(np.sin(2 * np.pi * 120 * n * time) / n for n in range(1, 30))
    return np.pad((buzz * 8000).astype(np.int16), 2000), RATE


def pitch(samples):
    size = np.abs(np.fft.rfft(samples * np.hanning(len(samples)), 2 * len(samples))) ** 2
    alike = np.fft.irfft(size)
    low, high = RATE // 420, RATE // 110
    return RATE / (low + np.argmax(alike[low:high]))


def test_a_verse_is_on_the_tunes_notes():
    made, rate = song.sing(song.verse("Mo"), voice)
    assert rate == RATE and made.dtype == np.float32 and 0.5 < np.max(np.abs(made)) <= 1
    at = 0.0
    for line in (0, 0, 1, 1):
        for tone, beats in song.TUNE[line]:
            seconds = beats * song.BEAT
            part = made[int((at + 0.3 * seconds) * rate) : int((at + 0.75 * seconds) * rate)]
            want = song.KEY * 2 ** (tone / 12)
            assert abs(12 * np.log2(pitch(part) / want)) < 0.6, (line, tone)
            at += seconds


def test_the_words():
    assert "Mo!" in song.verse("Mo") and len(song.verse()) == 8
    assert song.verse("Mo", "Get up, the gym is waiting!") == ["Get up", "the gym is waiting"]
    assert song.verse("", "Yalla") == ["Yalla"] * 4


def test_a_voice_that_cant():
    assert song.sing(["Hello"], lambda text: None) is None
    assert song.sing(["Hello"], lambda text: (np.zeros(9000, np.int16), RATE)) is None

"""The trailer's spoken lines, made with Abdoh's own speech code, plus their loudness per frame.

The person speaks with Kokoro's "Michael", Abdoh with the Piper voice the app uses ("Ryan").
Writes public/audio/trailer/<id>.wav and src/trailer_voices.json (each line's length and its
loudness at 30 fps, which the waveforms in the video follow).

    ..\\.venv\\Scripts\\python tools\\trailer_voices.py
"""

import json
import os
import sys
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
VIDEO = HERE.parent
sys.path.insert(0, str(VIDEO.parent / "src"))

from abdoh.download import fetch  # noqa: E402
from abdoh.speech import kokoro_voice  # noqa: E402
from abdoh.speech.piper_voice import _synthesize, load_voice  # noqa: E402

OUT = VIDEO / "public" / "audio" / "trailer"
KOKORO = HERE / "work" / "kokoro"
RYAN = Path(os.environ["APPDATA"]) / "Abdoh" / "models" / "piper" / "en_US-ryan-medium.onnx"
FPS = 30

PERSON = {
    "p_hey": "Hey Abdoh.",
    "p_movie": "Movie mode.",
    "p_remind": "Remind me to call mom at six.",
    "p_codoh": "The forecast shows NaN. Find out why, and fix it.",
    "p_teach": "Act as my math teacher.",
    "p_wait": "Wait.",
    "p_remember": "Remember, my sister is called Maya.",
}
ABDOH = {
    "a_movie": "Enjoy the film.",
    "a_remind": "Okay. I'll remind you at six.",
    "a_watch": "That's your phone number. This field wants your tax ID.",
    "a_codoh": "Fixed. The three forecast tests pass now.",
    "a_teach": "Sure. Let's solve it, step by step.",
    "a_long": "The French Revolution began in seventeen eighty-nine, when the people of Paris "
    "stormed the Bastille, and the old order",
    "a_remember": "Got it. I'll remember that.",
    "a_call": "Hi! I'm here. What do you need?",
}


def trim(audio: np.ndarray, rate: int) -> np.ndarray:
    """Cut the silence at both ends, keeping 30 ms."""
    x = np.abs(audio.astype(np.float32)) / 32768
    loud = np.where(x > 0.02)[0]
    if not len(loud):
        return audio
    pad = int(0.03 * rate)
    return audio[max(0, loud[0] - pad) : loud[-1] + pad]


def envelope(audio: np.ndarray, rate: int) -> list[float]:
    x = audio.astype(np.float32) / 32768
    hop = rate // FPS
    n = len(x) // hop + 1
    rms = [float(np.sqrt(np.mean(x[i * hop : (i + 1) * hop] ** 2) + 1e-12)) for i in range(n)]
    peak = max(rms) or 1.0
    return [round(min(1.0, r / peak), 3) for r in rms]


def save(name: str, audio: np.ndarray, rate: int, meta: dict, who: str, text: str) -> None:
    audio = trim(np.asarray(audio), rate)
    OUT.mkdir(parents=True, exist_ok=True)
    with wave.open(str(OUT / f"{name}.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(audio.astype(np.int16).tobytes())
    meta[name] = {"who": who, "text": text, "dur": round(len(audio) / rate, 3),
                  "env": envelope(audio, rate)}  # fmt: skip
    print(f"{name}: {len(audio) / rate:.2f}s")


def main() -> None:
    if not kokoro_voice.ready(KOKORO):
        print("Downloading Kokoro (325 MB) ...")
        fetch(kokoro_voice.DOWNLOAD, KOKORO, lambda d, t: None)
    meta: dict = {}
    person = load_voice(kokoro_voice.voice_file(KOKORO, "am_michael"))
    for name, text in PERSON.items():
        save(name, *person.synthesize_audio(text, 1.0), meta, "person", text)
    abdoh = load_voice(RYAN)
    for name, text in ABDOH.items():
        save(name, *_synthesize(abdoh, text, 1.0), meta, "abdoh", text)
    (VIDEO / "src" / "trailer_voices.json").write_text(json.dumps(meta), encoding="utf-8")


if __name__ == "__main__":
    main()

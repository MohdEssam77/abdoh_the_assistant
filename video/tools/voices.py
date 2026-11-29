"""Make the video's spoken lines with Abdoh's own speech code.

The person speaks with Kokoro's "Michael" (downloaded once into tools/work/kokoro, the same files
the app downloads); Abdoh answers with the Piper voice the app uses ("Ryan").

    ..\\.venv\\Scripts\\python tools\\voices.py
"""

import os
import sys
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

from abdoh.download import fetch  # noqa: E402
from abdoh.speech import kokoro_voice  # noqa: E402
from abdoh.speech.piper_voice import load_voice  # noqa: E402

OUT = HERE.parent / "public" / "audio"
KOKORO = HERE / "work" / "kokoro"
RYAN = Path(os.environ["APPDATA"]) / "Abdoh" / "models" / "piper" / "en_US-ryan-medium.onnx"

PERSON = {
    "p_hey": "Hey Abdoh.",
    "p_back": "I'm back.",
    "p_work": "Work mode.",
    "p_remind": "Remind me to call mom at six.",
}
ABDOH = {
    "a_welcome": "Welcome back! The lights are on.",
    "a_work": "Work mode is on. VS Code is open, and here's some jazz.",
    "a_remind": "Okay. I'll remind you at six.",
    "a_watch": "That's your phone number. This field wants your tax ID.",
    "a_call": "Hi! I'm here. What do you need?",
}


def save(name: str, audio, rate: int) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with wave.open(str(OUT / f"{name}.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(audio.tobytes())
    print(f"{name}: {len(audio) / rate:.2f}s")


def main() -> None:
    if not kokoro_voice.ready(KOKORO):
        print("Downloading Kokoro (325 MB) ...")
        fetch(kokoro_voice.DOWNLOAD, KOKORO, lambda d, t: None)
    person = load_voice(kokoro_voice.voice_file(KOKORO, "am_michael"))
    for name, text in PERSON.items():
        save(name, *person.synthesize_audio(text, 1.0))
    abdoh = load_voice(RYAN)
    from abdoh.speech.piper_voice import _synthesize

    for name, text in ABDOH.items():
        save(name, *_synthesize(abdoh, text, 1.0))


if __name__ == "__main__":
    main()

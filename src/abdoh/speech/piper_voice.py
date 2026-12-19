"""A natural voice for every language: Piper (piper-tts, offline, on the CPU).

Each language has a voice (a ~60 MB model in <app_dir>/models/piper, or bundled with the app).
English is bundled; German and other languages are downloaded from Hugging Face
(rhasspy/piper-voices) the first time they're needed, while the Windows voice speaks meanwhile.
A sentence is made in about a twentieth of the time it takes to say, then played in short
blocks, so `stop()` cuts it off at once and `pause()`/`resume()` go on from about where it was.

Piper is GPL-3.0 licensed (it includes espeak-ng); each voice has its own license on its model
card. Kokoro's English voices ("kokoro:af_heart", speech/kokoro_voice.py) are played here too.
"""

import gc
import logging
import threading
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path

import numpy as np

from abdoh.audio.devices import stream_closed, stream_opened
from abdoh.speech.tts import Speaker, text_language

log = logging.getLogger(__name__)

VOICES_DIR = "models/piper"  # relative to the app folder
# The voice for each language unless you chose another (Settings has choices for English and
# German). All "medium" quality: natural and fast.
DEFAULT_VOICES = {
    "en": "en_US-lessac-medium",
    "de": "de_DE-thorsten-medium",
    "ar": "ar_JO-kareem-medium",
    "fr": "fr_FR-siwis-medium",
    "es": "es_ES-davefx-medium",
    "it": "it_IT-paola-medium",
    "tr": "tr_TR-dfki-medium",
    "ru": "ru_RU-irina-medium",
    "nl": "nl_NL-pim-medium",
    "pt": "pt_BR-faber-medium",
    "pl": "pl_PL-gosia-medium",
    "zh": "zh_CN-huayan-medium",
    "hi": "hi_IN-priyamvada-medium",
    "fa": "fa_IR-amir-medium",
    "sv": "sv_SE-lisa-medium",
}
ENGLISH_VOICES = (
    "en_US-lessac-medium",
    "en_US-amy-medium",
    "en_US-ryan-medium",
    "en_US-joe-medium",
    "en_US-kristin-medium",
    "en_GB-alan-medium",
    "en_GB-cori-medium",
    "en_GB-jenny_dioco-medium",
)
# Your English voice can also be one of Kokoro's (speech/kokoro_voice.py).
ENGLISH_VOICES += (
    "kokoro:af_heart",
    "kokoro:af_bella",
    "kokoro:am_michael",
    "kokoro:am_fenrir",
    "kokoro:bf_emma",
    "kokoro:bm_george",
)
GERMAN_VOICES = ("de_DE-thorsten-medium", "de_DE-kerstin-medium")
URL = "https://huggingface.co/rhasspy/piper-voices/resolve/main/{path}{ext}?download=true"
NORMAL_RATE = 175  # words a minute that Piper's own speed stands for
BLOCK_SECONDS = 0.05  # played in blocks this long: how quickly it stops
RESUME_BACK_SECONDS = 0.4  # after a pause, go on from a little before where it stopped
RETRY_SECONDS = 600  # a voice that couldn't be downloaded is tried again after this long


def voice_path(name: str) -> str:
    """Where a voice lives in the piper-voices repository: en/en_US/lessac/medium/en_US-..."""
    parts = name.split("-")
    code, quality, speaker = parts[0], parts[-1], "-".join(parts[1:-1])
    return f"{code.split('_')[0]}/{code}/{speaker}/{quality}/{name}"


def download_voice(name: str, folder: Path, fetch=None, progress=None) -> Path:
    """Download a voice (its .onnx model and .onnx.json settings) into `folder`.
    `progress(done, total)` hears how the model (about 60 MB) is coming along."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    fetch = fetch or _fetch
    for ext in (".onnx.json", ".onnx"):  # the model last: its presence means "ready"
        target = folder / f"{name}{ext}"
        partial = target.with_name(target.name + ".part")
        extra = {"progress": progress} if progress is not None and ext == ".onnx" else {}
        fetch(URL.format(path=voice_path(name), ext=ext), partial, **extra)
        partial.replace(target)
    return folder / f"{name}.onnx"


def _fetch(url: str, target: Path, progress=None) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": "Abdoh-voice-download"})
    with urllib.request.urlopen(request, timeout=60) as response, open(target, "wb") as f:
        total = int(response.headers.get("Content-Length") or 0)
        done = 0
        while chunk := response.read(1 << 20):
            f.write(chunk)
            done += len(chunk)
            if progress is not None:
                progress(done, total)


def _load_piper(path: Path):
    from piper_tts import PiperVoice

    return PiperVoice.load(str(path))


def _synthesize(voice, text: str, length_scale: float) -> tuple[np.ndarray, int]:
    from piper_tts import SynthesisConfig

    chunks = list(voice.synthesize(text, syn_config=SynthesisConfig(length_scale=length_scale)))
    if not chunks:
        return np.zeros(0, dtype=np.int16), 22050
    audio = b"".join(chunk.audio_int16_bytes for chunk in chunks)
    return np.frombuffer(audio, dtype=np.int16), chunks[0].sample_rate


def wav_bytes(audio: np.ndarray, rate: int) -> bytes:
    """Mono 16-bit audio as a WAV file."""
    import io
    import wave

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(int(rate))
        out.writeframes(np.asarray(audio, dtype="<i2").tobytes())
    return buffer.getvalue()


class SoundOutput:
    """Plays mono 16-bit audio through the default speakers (sounddevice)."""

    def open(self, rate: int):
        import sounddevice as sd

        stream_opened()  # no device reload while it plays (audio/devices.py)
        try:
            stream = sd.OutputStream(samplerate=rate, channels=1, dtype="int16", latency="low")
            stream.start()
        except Exception:
            stream_closed()
            raise
        return _Counted(stream)


class _Counted:
    """An output stream that tells audio/devices.py when it's closed."""

    def __init__(self, stream):
        self._stream = stream
        self._closed = False

    def __getattr__(self, name):
        return getattr(self._stream, name)

    def close(self) -> None:
        try:
            self._stream.close()
        finally:
            if not self._closed:
                self._closed = True
                stream_closed()


class PiperSpeaker(Speaker):
    """Speaks with Piper; `fallback` (the Windows voice) speaks what Piper can't yet: a
    language whose voice is still downloading, or if Piper fails. `find(name)` returns the path
    of an installed voice or None; downloads go to `folder`."""

    def __init__(
        self,
        find: Callable[[str], Path | None],
        folder: Path,
        rate: int = NORMAL_RATE,
        voices: dict[str, str] | None = None,
        fallback: Speaker | None = None,
        load=_load_piper,
        synthesize=_synthesize,
        output=None,
        download=download_voice,
    ):
        self.rate = rate
        self.voices = dict(voices or {})  # your choices: language -> voice name
        self.fallback = fallback
        self._find = find
        self._folder = Path(folder)
        self._load = load
        self._synthesize = synthesize
        self._output = output or SoundOutput()
        self._download = download
        self._loaded: dict[str, object] = {}
        self._lock = threading.Lock()  # loading a voice
        self._downloading: set[str] = set()
        self._tried: dict[str, float] = {}  # when each voice download was last started
        # Hears how a voice download goes: (voice name, percent), and (name, None) when done.
        self.on_download: Callable[[str, int | None], None] | None = None
        # Hears when Abdoh's voice starts (True) and stops (False) coming out of the speakers.
        self.on_playing: Callable[[bool], None] | None = None
        self._stop = threading.Event()
        self._pause = threading.Event()
        self._resume = threading.Event()
        self._speaking = False
        self._fallback_paused = False
        self._language = ""

    # ----- what the daemon sets -----

    @property
    def language(self) -> str:
        return self._language

    @language.setter
    def language(self, value: str) -> None:
        self._language = value
        if self.fallback is not None:
            self.fallback.language = value

    @property
    def on_missing_voice(self):
        return getattr(self.fallback, "on_missing_voice", None)

    @on_missing_voice.setter
    def on_missing_voice(self, callback) -> None:
        if self.fallback is not None and hasattr(self.fallback, "on_missing_voice"):
            self.fallback.on_missing_voice = callback

    def configure(self, rate=None, voice=None, voices: dict[str, str] | None = None) -> None:
        """Change the speed, the Windows voice (the fallback) or your Piper voices."""
        if rate is not None:
            self.rate = rate
        if voices is not None:
            self._change_voices(dict(voices))
        configure = getattr(self.fallback, "configure", None)
        if configure:
            configure(rate=rate, voice=voice)

    def _change_voices(self, voices: dict[str, str]) -> None:
        """Your new choices: a voice you no longer use leaves memory right away (60 to 120 MB
        each), and the one that replaces it gets ready in the background, as at the start."""
        languages = set(self.voices) | set(voices)
        before = {language: self.voice_name(language) for language in languages}
        self.voices = voices
        changed = [lang for lang in languages if self.voice_name(lang) != before[lang]]
        in_use = {self.voice_name(lang) for lang in languages | set(DEFAULT_VOICES)}
        with self._lock:
            gone = [before[lang] for lang in changed if before[lang] in self._loaded]
            for name in gone:
                if name not in in_use:
                    del self._loaded[name]
        if not gone:
            return
        log.info("Let go of the voice %s", ", ".join(gone))
        gc.collect()
        ready = [lang for lang in changed if before[lang] in gone]

        def run() -> None:
            for language in ready:
                self._voice_for(language)

        threading.Thread(target=run, name="abdoh-voices", daemon=True).start()

    warm_languages = ("en", "de")

    def warm_up(self) -> None:
        """Load the English voice now (the first reply is quicker), and download the voices for
        `warm_languages` that aren't here yet. In the background."""

        def run() -> None:
            for language in self.warm_languages:
                self._voice_for(language)

        threading.Thread(target=run, name="abdoh-voices", daemon=True).start()
        warm = getattr(self.fallback, "warm_up", None)
        if warm:
            warm()

    # ----- speaking -----

    def prepare(self, text: str):
        """Synthesize `text` ahead of playback so sentence N+1 is ready the instant sentence N
        finishes playing. Returns `(audio_or_source, rate)`, or `None` to fall back to `say()`."""
        if not text.strip():
            return None
        language = text_language(text, self.language)
        voice = self._voice_for(language)
        if voice is None:
            return None
        streamed = getattr(voice, "stream_audio", None)
        if streamed is not None:
            try:
                return streamed(text, self._length_scale())
            except Exception as e:
                log.warning("%s; the voice on this computer says it", e)
                voice = self._voice_named(DEFAULT_VOICES.get(language))
                if voice is None:
                    return None
        try:
            own = getattr(voice, "synthesize_audio", None)
            scale = self._length_scale()
            return own(text, scale) if own else self._synthesize(voice, text, scale)
        except Exception:
            log.exception("Piper couldn't prepare that; falling back to say()")
            return None

    def play_prepared(self, prepared) -> None:
        """Play audio previously synthesized by `prepare()`."""
        if prepared is None:
            return
        self._stop.clear()
        audio, rate = prepared
        self._play(audio, rate)

    def say(self, text: str) -> None:
        if not text.strip():
            return
        self._stop.clear()
        language = text_language(text, self.language)
        voice = self._voice_for(language)
        streamed = getattr(voice, "stream_audio", None)  # a Munsit voice, in the cloud
        if streamed is not None:
            try:
                source, rate = streamed(text, self._length_scale())
            except Exception as e:
                log.warning("%s; the voice on this computer says it", e)
                voice = self._voice_named(DEFAULT_VOICES.get(language))
            else:
                self._play(source, rate)
                return
        if voice is not None:
            try:
                own = getattr(voice, "synthesize_audio", None)  # a Kokoro voice makes its own
                scale = self._length_scale()
                audio, rate = own(text, scale) if own else self._synthesize(voice, text, scale)
            except Exception:
                log.exception("Piper couldn't say that; using the Windows voice")
            else:
                self._play(audio, rate)
                return
        if self.fallback is not None and not self._stop.is_set():
            self.fallback.say(text)

    def render(self, text: str) -> bytes | None:
        """The sentence in this voice as a WAV file, for the phone (abdoh/phone), or None if
        no natural voice can say it yet: the phone's own voice says it then."""
        if not text.strip():
            return None
        voice = self._voice_for(text_language(text, self.language))
        if voice is None:
            return None
        own = getattr(voice, "synthesize_audio", None)  # Kokoro and Munsit make their own
        scale = self._length_scale()
        try:
            audio, rate = own(text, scale) if own else self._synthesize(voice, text, scale)
        except Exception as e:
            if getattr(voice, "stream_audio", None) is None:
                raise
            log.warning("%s; the voice on this computer says it", e)  # Munsit
            local = self._voice_named(DEFAULT_VOICES.get(text_language(text, self.language)))
            if local is None:
                return None
            audio, rate = self._synthesize(local, text, scale)
        return wav_bytes(audio, rate) if len(audio) else None

    def stop(self) -> None:
        self._stop.set()
        if self.fallback is not None:
            self.fallback.stop()

    def pause(self) -> bool:
        if self._speaking:
            self._resume.clear()
            self._pause.set()
            return True
        if self.fallback is not None and self.fallback.pause():
            self._fallback_paused = True
            return True
        return False

    def resume(self) -> None:
        if self._fallback_paused:
            self._fallback_paused = False
            self.fallback.resume()
        self._pause.clear()
        self._resume.set()

    def _playing(self, on: bool) -> None:
        """Tell `on_playing` (the voice watch) that Abdoh's voice started or stopped coming out."""
        hook = self.on_playing
        if hook is not None:
            try:
                hook(on)
            except Exception:
                log.debug("on_playing failed", exc_info=True)

    def _length_scale(self) -> float:
        return max(0.5, min(2.0, NORMAL_RATE / max(1, self.rate)))

    def _play(self, audio, rate: int) -> None:
        """Play `audio`: all of it (an array), or speech still arriving (munsit_voice.Growing:
        it plays as it comes)."""
        source = audio if hasattr(audio, "finished") else _Whole(audio)
        block = max(1, int(rate * BLOCK_SECONDS))
        self._speaking = True
        stream = None
        try:
            stream = self._output.open(rate)
            self._playing(True)
            position = 0
            while True:
                if self._stop.is_set():
                    stream.abort()
                    return
                done = source.finished.is_set()
                if len(source) - position < block and not done:
                    time.sleep(0.01)  # more is on its way
                    continue
                if position >= len(source):
                    break
                if self._pause.is_set():
                    stream.abort()  # quiet at once, without what was still queued
                    self._playing(False)
                    while not (self._resume.wait(0.05) or self._stop.is_set()):
                        pass
                    self._pause.clear()
                    self._resume.clear()
                    if self._stop.is_set():
                        return
                    position = max(0, position - int(rate * RESUME_BACK_SECONDS))
                    stream.start()
                    self._playing(True)
                stream.write(source.part(position, position + block))
                position += block
            stream.stop()  # lets the last blocks play out
        except Exception:
            log.exception("Couldn't play Piper's speech")
        finally:
            stop = getattr(source, "stop", None)
            if stop is not None:
                stop()  # stopped halfway: no more of it is fetched
            self._playing(False)
            self._speaking = False
            self._pause.clear()
            if stream is not None:
                try:
                    stream.close()
                except Exception:
                    pass

    # ----- voices -----

    def voice_name(self, language: str) -> str | None:
        return self.voices.get(language) or DEFAULT_VOICES.get(language)

    def _voice_for(self, language: str):
        """The loaded voice for this language, or None (not available yet: it downloads in the
        background, or there is no Piper voice for it)."""
        return self._voice_named(self.voice_name(language))

    def _voice_named(self, name: str | None):
        if name is None:
            return None
        with self._lock:
            if name in self._loaded:
                return self._loaded[name]
            path = self._find(name)
            if path is None:
                self._fetch(name)
                return None
            try:
                started = time.perf_counter()
                voice = self._load(path)
            except Exception:
                log.exception("Couldn't load the voice %s", name)
                return None
            log.info("Loaded the voice %s in %.1fs", name, time.perf_counter() - started)
            self._loaded[name] = voice
            return voice

    def _fetch(self, name: str) -> None:
        if name in self._downloading:
            return
        if time.monotonic() - self._tried.get(name, -RETRY_SECONDS) < RETRY_SECONDS:
            return  # it just failed (offline?): not on every sentence
        self._tried[name] = time.monotonic()
        self._downloading.add(name)

        tell = self.on_download
        shown = {"percent": 0}  # 0 is said when it starts

        def progress(done: int, total: int) -> None:
            percent = min(99, done * 100 // total) if total else 0
            if tell is not None and percent != shown["percent"]:
                shown["percent"] = percent
                tell(name, percent)

        def run() -> None:
            try:
                log.info("Downloading the voice %s", name)
                if tell is not None:
                    tell(name, 0)
                    self._download(name, self._folder, progress=progress)
                else:
                    self._download(name, self._folder)
                log.info("Voice %s is ready", name)
            except Exception as e:
                log.warning("Couldn't download the voice %s: %s", name, e)
            finally:
                self._downloading.discard(name)
                if tell is not None:
                    tell(name, None)

        threading.Thread(target=run, name="abdoh-voice-download", daemon=True).start()


class _Whole:
    """Speech that's all here (what _play plays, like munsit_voice.Growing)."""

    def __init__(self, audio: np.ndarray):
        self._audio = audio
        self.finished = threading.Event()
        self.finished.set()

    def __len__(self) -> int:
        return len(self._audio)

    def part(self, start: int, end: int) -> np.ndarray:
        return self._audio[start:end]


def load_voice(path: Path):
    """A Piper voice (.onnx), or a Kokoro one (its style file, .bin)."""
    if Path(path).suffix == ".bin":
        from abdoh.speech.kokoro_voice import KokoroVoice

        return KokoroVoice.load(path)
    return _load_piper(path)


def piper_available() -> bool:
    try:
        import piper_tts  # noqa: F401
    except Exception:
        return False
    return True


def make_voice(cfg) -> Speaker:
    """The voice the settings ask for: Piper, with the Windows voice standing in where Piper
    can't speak yet; or the Windows voice alone (tts_engine: windows, or no Piper)."""
    from abdoh.speech.tts import make_speaker

    windows = make_speaker(cfg.tts_rate, cfg.tts_voice)
    if cfg.tts_engine != "piper" or not piper_available():
        return windows

    from abdoh.speech import kokoro_voice as kokoro
    from abdoh.speech import munsit_voice as munsit

    def find(name: str) -> Path | str | None:
        if munsit.is_munsit(name):
            return name  # in the cloud (your_voices only names it with the key there)
        if kokoro.is_kokoro(name):
            folder = cfg.resolve(kokoro.FOLDER)
            return kokoro.voice_file(folder, name) if kokoro.ready(folder) else None
        path = cfg.resolve(f"{VOICES_DIR}/{name}.onnx")  # downloaded, or bundled with the app
        return path if path.exists() and path.with_name(path.name + ".json").exists() else None

    def download(name: str, folder: Path, progress=None) -> Path:
        if kokoro.is_kokoro(name):  # the model and all its voices, about 330 MB
            from abdoh.download import fetch

            target = cfg.app_dir / kokoro.FOLDER
            fetch(kokoro.DOWNLOAD, target, on_progress=progress or (lambda done, total: None))
            return kokoro.voice_file(target, name)
        extra = {"progress": progress} if progress is not None else {}
        return download_voice(name, folder, **extra)

    speaker = PiperSpeaker(
        find,
        cfg.app_dir / VOICES_DIR,
        cfg.tts_rate,
        voices=your_voices(cfg),
        fallback=windows,
        load=lambda path: (
            munsit.MunsitVoice(cfg.munsit_api_key, munsit.voice_id(path))
            if munsit.is_munsit(path)
            else load_voice(path)
        ),
        download=download,
    )
    speaker.warm_languages = tuple(dict.fromkeys(["en", "de", *cfg.languages]))
    return speaker


def your_voices(cfg) -> dict[str, str]:
    voices = {"en": cfg.piper_voice_en, "de": cfg.piper_voice_de}
    arabic = getattr(cfg, "piper_voice_ar", "")
    from abdoh.speech.munsit_voice import is_munsit

    if arabic and (not is_munsit(arabic) or getattr(cfg, "munsit_api_key", None)):
        voices["ar"] = arabic  # a Munsit voice only with its key: else Piper's
    return voices

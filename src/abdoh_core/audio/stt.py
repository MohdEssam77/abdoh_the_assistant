"""Speech-to-text, on this computer.

Two engines behind one small interface (`transcribe(audio) -> text`):

- **Parakeet** (NVIDIA Parakeet TDT 0.6b v3, through onnx-asr): English, German and 23 other
  European languages, detected by itself. Older installs have v2 (English only); it still works.
- **Whisper** (faster-whisper): any language. Used for languages Parakeet doesn't have
  (Arabic, Turkish, Hindi, ...), when its model isn't there, or when you choose it.
"""

import gc
import logging
import os
import re
import threading
from collections.abc import Callable
from pathlib import Path

import numpy as np

from abdoh_core.paths import writable_models_dir

log = logging.getLogger(__name__)

# Whisper sizes that have an English-only version (more accurate for English, same speed).
ENGLISH_ONLY = {"tiny", "base", "small", "medium"}
ENGLISH_FALLBACK = "base"  # Whisper size for English when Parakeet can't be used
PARAKEET = "nemo-parakeet-tdt-0.6b-v3"
PARAKEET_DIR = "models/parakeet-tdt-0.6b-v3"
PARAKEET_V2 = "nemo-parakeet-tdt-0.6b-v2"  # English only: what older installs shipped
PARAKEET_V2_DIR = "models/parakeet-tdt-0.6b-v2"
# The 25 languages of Parakeet v3 (NVIDIA's model card).
PARAKEET_LANGUAGES = frozenset(
    "bg hr cs da nl en et fi fr de el hu it lv lt mt pl pt ro sk sl es sv ru uk".split()
)
# With several languages Parakeet is used for these two: they can be told apart from the text.
PARAKEET_MIXES = frozenset({"en", "de"})
PARAKEET_FILES = (
    "config.json",
    "vocab.txt",
    "nemo128.onnx",
    "decoder_joint-model.int8.onnx",
    "encoder-model.int8.onnx",
)
WHISPER_FILES = ("model.bin", "config.json")
# The full model on the graphics card (abdoh_core/audio/gpu.py): DirectML, on the most capable
# card (not a laptop's built-in graphics), with the processor for what DirectML can't run.
GPU_PROVIDERS = [
    (
        "DmlExecutionProvider",
        {"performance_preference": "high_performance", "device_filter": "gpu"},
    ),
    "CPUExecutionProvider",
]
# Quiet recordings (a microphone turned down in Windows) are brought up to this peak level,
# but never amplified more than MAX_GAIN (that would only amplify noise).
TARGET_PEAK = 0.9
MAX_GAIN = 100.0

# Everyday German words that aren't English words too, to hear a German sentence in Latin letters.
GERMAN_WORDS = frozenset(
    "ich du er sie es wir ihr und oder aber auch nicht kein keine ein eine einen einem der das dem "
    "ist sind bin bist habe hast haben hatte wird werden kann kannst muss soll gibt geht "
    "mit von zu auf aus bei nach für über um im zum zur vom beim ans mir dir mich dich uns euch "
    "sich mein dein sein wie wo wer wann warum weil wenn dass noch schon nur sehr ja nein "
    "danke bitte hallo guten morgen heute gestern jetzt hier dort gut gern genau vielleicht "
    "doch mal denn dann wirklich ganz mehr immer nichts alles etwas".split()
)
# Everyday English words that aren't words in German (or the other languages in Latin letters).
ENGLISH_WORDS = frozenset(
    "the and for with from are it its be been have not but you your they their our this that "
    "these those could would should about if what when who which how".split()
)
_LETTERS_RE = re.compile(r"[^\W\d_]+(?:'[^\W\d_]+)?")


def _count_words(text: str) -> tuple[int, int, int]:
    """How many German words, English words and words of any kind are in `text`."""
    words = [w.lower() for w in _LETTERS_RE.findall(text)]
    german, english = (
        sum(w in known or w.split("'")[0] in known for w in words)
        for known in (GERMAN_WORDS, ENGLISH_WORDS)
    )
    return german, english, len(words)


def looks_german(text: str) -> bool:
    """Is this Latin-letter sentence German? Two German function words (and more of them than
    English ones), or one in a very short sentence ("Ja.", "Guten Morgen!")."""
    german, english, words = _count_words(text)
    return german > english and (german >= 2 or words <= 3)


def looks_english(text: str) -> bool:
    """Is this Latin-letter text surely English? A few English function words, spread over all of
    it: an English title in a French sentence isn't enough."""
    german, english, words = _count_words(text)
    return english >= 3 and english > german and english * 12 >= words


def resolve_model_path(cfg, rel_path: str) -> Path:
    """Resolve a model path through ``cfg.resolve_model`` if present, else ``cfg.resolve``."""
    resolver = getattr(cfg, "resolve_model", None)
    if callable(resolver):
        return Path(resolver(rel_path))
    fallback = getattr(cfg, "resolve", None)
    if callable(fallback):
        return Path(fallback(rel_path))
    return Path(cfg.app_dir) / rel_path


def download_model_path(cfg, rel_path: str) -> Path:
    """Target directory where a newly downloaded model should be written."""
    target_root = getattr(cfg, "writable_models_dir", None)
    if target_root is None:
        target_root = writable_models_dir(cfg.app_dir)
    p = Path(rel_path)
    if p.parts and p.parts[0].lower() == "models":
        sub = Path(*p.parts[1:]) if len(p.parts) > 1 else None
        return Path(target_root) / sub if sub is not None else Path(target_root)
    return Path(cfg.app_dir) / p


def whisper_threads(cores: int | None = None) -> int:
    """Threads for Whisper: half the processor's, 4 to 8."""
    cores = cores if cores is not None else os.cpu_count() or 4
    return max(4, min(8, cores // 2))


def model_name(size: str, languages: list[str]) -> str:
    """'base' for English only -> 'base.en'; other languages keep the multilingual model."""
    return f"{size}.en" if languages == ["en"] and size in ENGLISH_ONLY else size


def model_folder(name: str) -> str:
    """Where a Whisper model lives, relative to the app/models folder."""
    return f"models/faster-whisper-{name}"


def is_complete(folder: Path, files: tuple[str, ...] = WHISPER_FILES) -> bool:
    """A model folder with every file, none empty (an interrupted download leaves empty files)."""
    folder = Path(folder)
    return all((folder / f).is_file() and (folder / f).stat().st_size > 0 for f in files)


def to_float(audio: bytes) -> np.ndarray:
    return np.frombuffer(audio, dtype=np.int16).astype(np.float32) / 32768.0


def level(samples: np.ndarray) -> np.ndarray:
    """The same audio at a healthy volume (see TARGET_PEAK)."""
    peak = float(np.abs(samples).max()) if samples.size else 0.0
    if peak <= 0:
        return samples
    return samples * min(TARGET_PEAK / peak, MAX_GAIN)


# Fast local gate before calling Munsit Cloud: skip waiting on cloud Arabic ASR when local
# Parakeet/Whisper already produced clean, unambiguous English or German speech.
_LATIN_EN_DE = re.compile(r"^[A-Za-z0-9ÄÖÜäöüß\s.,?!'\"-:;/()&%$€@#+\-]+$")
_WORD_RE = re.compile(r"[A-Za-zÄÖÜäöüß']+")
_SINGLE_EN_DE = frozenset(
    {
        "yes",
        "yeah",
        "yep",
        "no",
        "nope",
        "ok",
        "okay",
        "alright",
        "thanks",
        "thank",
        "bye",
        "goodbye",
        "hello",
        "hi",
        "hey",
        "stop",
        "pause",
        "resume",
        "play",
        "cancel",
        "done",
        "mute",
        "unmute",
        "louder",
        "quieter",
        "next",
        "previous",
        "back",
        "forward",
        "refresh",
        "reload",
        "enter",
        "return",
        "escape",
        "esc",
        "tab",
        "space",
        "backspace",
        "delete",
        "click",
        "scroll",
        "copy",
        "paste",
        "cut",
        "undo",
        "redo",
        "save",
        "close",
        "open",
        "up",
        "down",
        "left",
        "right",
        "repeat",
        "help",
        "wait",
        "quiet",
        "hush",
        "continue",
        "ja",
        "nein",
        "danke",
        "bitte",
        "hallo",
        "tschüss",
        "stopp",
        "weiter",
        "zurück",
        "fertig",
    }
)
_EN_DE_WORDS = _SINGLE_EN_DE | frozenset(
    {
        "i",
        "i'm",
        "i've",
        "i'll",
        "i'd",
        "you",
        "you're",
        "your",
        "yours",
        "we",
        "we're",
        "our",
        "they",
        "them",
        "their",
        "he",
        "she",
        "it",
        "it's",
        "its",
        "this",
        "that",
        "that's",
        "these",
        "those",
        "here",
        "there",
        "me",
        "my",
        "mine",
        "him",
        "her",
        "us",
        "a",
        "an",
        "the",
        "and",
        "or",
        "but",
        "so",
        "if",
        "then",
        "than",
        "because",
        "while",
        "of",
        "to",
        "in",
        "on",
        "at",
        "for",
        "from",
        "with",
        "about",
        "into",
        "over",
        "under",
        "by",
        "as",
        "out",
        "off",
        "all",
        "any",
        "some",
        "more",
        "most",
        "much",
        "many",
        "very",
        "just",
        "only",
        "also",
        "too",
        "again",
        "still",
        "already",
        "now",
        "today",
        "tomorrow",
        "yesterday",
        "tonight",
        "morning",
        "afternoon",
        "evening",
        "night",
        "week",
        "month",
        "year",
        "time",
        "date",
        "day",
        "hour",
        "hours",
        "minute",
        "minutes",
        "second",
        "seconds",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "am",
        "do",
        "does",
        "did",
        "don't",
        "doesn't",
        "didn't",
        "have",
        "has",
        "had",
        "haven't",
        "can",
        "can't",
        "cannot",
        "could",
        "couldn't",
        "will",
        "won't",
        "would",
        "wouldn't",
        "should",
        "shouldn't",
        "must",
        "may",
        "might",
        "need",
        "want",
        "like",
        "know",
        "think",
        "see",
        "look",
        "watch",
        "listen",
        "hear",
        "tell",
        "say",
        "said",
        "ask",
        "check",
        "find",
        "search",
        "show",
        "read",
        "write",
        "type",
        "send",
        "make",
        "take",
        "give",
        "get",
        "got",
        "go",
        "going",
        "come",
        "put",
        "set",
        "turn",
        "switch",
        "start",
        "end",
        "finish",
        "keep",
        "let",
        "use",
        "run",
        "try",
        "move",
        "drag",
        "press",
        "hit",
        "select",
        "double",
        "zoom",
        "minimize",
        "maximize",
        "what",
        "what's",
        "who",
        "where",
        "when",
        "why",
        "how",
        "which",
        "whose",
        "not",
        "never",
        "nothing",
        "everything",
        "something",
        "anything",
        "please",
        "sorry",
        "good",
        "great",
        "nice",
        "cool",
        "perfect",
        "awesome",
        "fine",
        "sure",
        "really",
        "well",
        "new",
        "old",
        "big",
        "small",
        "long",
        "short",
        "fast",
        "slow",
        "high",
        "low",
        "full",
        "first",
        "last",
        "one",
        "two",
        "three",
        "four",
        "five",
        "six",
        "seven",
        "eight",
        "nine",
        "ten",
        "hundred",
        "percent",
        "volume",
        "sound",
        "music",
        "song",
        "video",
        "screen",
        "window",
        "tab",
        "page",
        "site",
        "browser",
        "file",
        "folder",
        "email",
        "mail",
        "message",
        "calendar",
        "schedule",
        "event",
        "meeting",
        "timer",
        "alarm",
        "reminder",
        "remind",
        "weather",
        "news",
        "note",
        "notes",
        "light",
        "lights",
        "lamp",
        "lamps",
        "mode",
        "control",
        "laptop",
        "computer",
        "phone",
        "button",
        "field",
        "link",
        "menu",
        "settings",
        "points",
        "grades",
        "course",
        "homework",
        "ich",
        "du",
        "er",
        "sie",
        "es",
        "wir",
        "ihr",
        "mir",
        "mich",
        "dir",
        "dich",
        "uns",
        "mein",
        "meine",
        "meinen",
        "dein",
        "deine",
        "sein",
        "seine",
        "unser",
        "unsere",
        "der",
        "die",
        "das",
        "den",
        "dem",
        "des",
        "ein",
        "eine",
        "einen",
        "einem",
        "einer",
        "und",
        "oder",
        "aber",
        "denn",
        "weil",
        "wenn",
        "dass",
        "als",
        "wie",
        "wer",
        "wo",
        "wann",
        "warum",
        "welche",
        "welcher",
        "welches",
        "hier",
        "dort",
        "da",
        "im",
        "auf",
        "aus",
        "bei",
        "beim",
        "mit",
        "nach",
        "von",
        "vom",
        "vor",
        "zu",
        "zum",
        "zur",
        "für",
        "über",
        "unter",
        "um",
        "durch",
        "gegen",
        "ohne",
        "ist",
        "sind",
        "war",
        "waren",
        "bin",
        "bist",
        "seid",
        "haben",
        "habe",
        "hast",
        "hat",
        "hatte",
        "kann",
        "kannst",
        "können",
        "könnte",
        "willst",
        "wollen",
        "möchte",
        "muss",
        "musst",
        "müssen",
        "soll",
        "sollen",
        "wird",
        "werden",
        "wurde",
        "macht",
        "machen",
        "mach",
        "geh",
        "gehen",
        "geht",
        "komm",
        "kommen",
        "gibt",
        "geben",
        "sag",
        "sagen",
        "zeig",
        "zeigen",
        "öffne",
        "öffnen",
        "schließe",
        "schließen",
        "schreib",
        "schreiben",
        "lies",
        "lesen",
        "such",
        "suchen",
        "finde",
        "finden",
        "stell",
        "stellen",
        "ab",
        "hoch",
        "runter",
        "links",
        "rechts",
        "nicht",
        "kein",
        "keine",
        "nichts",
        "alles",
        "etwas",
        "sehr",
        "mehr",
        "noch",
        "schon",
        "jetzt",
        "heute",
        "morgen",
        "gestern",
        "uhr",
        "spät",
        "zeit",
        "wetter",
        "termin",
        "termine",
        "kalender",
        "musik",
        "lautstärke",
        "lauter",
        "leiser",
        "licht",
        "lampe",
        "gut",
        "guten",
        "tag",
        "abend",
        "nacht",
        "super",
        "perfekt",
        "klar",
        "genau",
    }
)


def clearly_non_arabic(text: str) -> bool:
    """True when local STT already produced clear, unambiguous English or German text,
    so waiting on Munsit Cloud Arabic recognition can be skipped safely."""
    s = (text or "").strip()
    if not s or not _LATIN_EN_DE.fullmatch(s):
        return False
    tokens = [w.lower() for w in _WORD_RE.findall(s)]
    if not tokens:
        return False
    if len(tokens) == 1:
        return tokens[0] in _SINGLE_EN_DE
    hits = sum(1 for t in tokens if t in _EN_DE_WORDS)
    if len(tokens) == 2:
        return hits == 2
    return hits >= 2 and (hits / len(tokens)) >= 0.5


class Transcriber:
    """Base class: loads its model on first use, one transcription at a time."""

    name = "speech recognition"

    def __init__(self):
        self._model = None
        self._lock = threading.Lock()
        self.last_language = "en"  # the language of the last thing heard
        self.arabic = None  # Munsit (audio/munsit.py), when it hears Arabic for this model

    @property
    def loaded(self) -> bool:
        return self._model is not None

    def kind(self) -> dict:
        """Which model it is and what it listens for, loaded or not: two apps with the same kind
        can share one (Codoh uses Abdoh's, codoh/abdohs_ears.py)."""
        model = getattr(self, "model_size", "") or self.model_dir.name
        return {
            "model": f"{self.name} {model}",
            "languages": sorted(self.languages),
            "arabic": self.arabic is not None,
            "gpu": False,
        }

    def does_for(self, wanted: dict) -> bool:
        """Is this one loaded, and does it hear what a model of the kind `wanted` would? On the
        graphics card it's at least as good; on the processor it's no match for one there."""
        mine = self.kind()
        same = all(wanted.get(k) == mine[k] for k in ("model", "languages", "arabic"))
        return self.loaded and same and (mine["gpu"] or not wanted.get("gpu"))

    def _load(self):
        raise NotImplementedError

    def _recognize(self, model, samples: np.ndarray) -> str:
        raise NotImplementedError

    def warm_up(self) -> None:
        """Load the model now (not on the first request)."""
        self.transcribe(b"\0\0" * 1600)

    def keep_warm(self) -> None:
        """Run the loaded model on a moment of silence, so it's in memory when you talk."""
        if self._model is None or not self._lock.acquire(blocking=False):
            return
        try:
            language = self.last_language
            self._warm(self._model, np.zeros(1600, dtype=np.float32))
            self.last_language = language  # a warm-up isn't something you said
        except Exception:
            log.debug("Couldn't warm the speech model", exc_info=True)
        finally:
            self._lock.release()

    def _warm(self, model, samples: np.ndarray) -> None:
        self._recognize(model, samples)

    def transcribe(self, audio: bytes, here: bool = False) -> str:
        """Transcribe 16 kHz mono int16 audio to text. `here`: only with the model on this
        computer, never Munsit's cloud (talk in the room that isn't for Abdoh)."""
        if not audio:
            return ""
        samples = level(to_float(audio))
        with self._lock:
            if self._model is None:
                self._model = self._load()
            text = self._recognize(self._model, samples).strip()
        arabic = None if here else self.arabic
        if arabic is not None and not clearly_non_arabic(text):
            asked = arabic.start(audio)
            if asked is not None:
                heard = arabic.result(asked)
                if heard:
                    log.debug("Transcript (Munsit): %r, here: %r", heard, text)
                    self.last_language = "ar"
                    return heard
        log.debug("Transcript: %r", text)
        return text


class ParakeetTranscriber(Transcriber):
    """Parakeet: the compact model on the processor, or (`gpu_dir`, v3 only) the full-size one
    on the graphics card. If the card fails, it goes back to the processor until restart."""

    name = "Parakeet"

    def __init__(
        self,
        model_dir: Path,
        make_model: Callable | None = None,
        languages: list[str] | None = None,
        gpu_dir: Path | None = None,
    ):
        super().__init__()
        self.model_dir = Path(model_dir)
        self.v3 = not self.model_dir.name.endswith("v2")
        self.model_id = PARAKEET if self.v3 else PARAKEET_V2
        self.languages = list(languages or ["en"])
        self._make_model = make_model  # onnx_asr.load_model (a fake in tests)
        self.gpu_dir = Path(gpu_dir) if gpu_dir is not None and self.v3 else None
        self.on_gpu = False  # the model now in use runs on the graphics card
        self.gpu_failed = False  # it did, then failed: the processor until restart

    def kind(self) -> dict:
        gpu = self.on_gpu if self.loaded else self.gpu_dir is not None
        return {**super().kind(), "gpu": gpu}

    def _make(self) -> Callable:
        if self._make_model is not None:
            return self._make_model
        import onnx_asr

        return onnx_asr.load_model

    def _load(self):
        if self.gpu_dir is not None:
            try:
                model = self._load_gpu(self.gpu_dir)
                self.on_gpu = True
                return model
            except Exception:
                log.exception("Couldn't use the graphics card for speech; using the processor")
                self.gpu_dir, self.gpu_failed = None, True
        self.on_gpu = False
        return self._load_cpu()

    def _load_cpu(self):
        log.info("Loading the Parakeet speech model from %s", self.model_dir)
        return self._make()(self.model_id, self.model_dir, quantization="int8")

    def _load_gpu(self, folder: Path):
        log.info("Loading the full Parakeet model on the graphics card from %s", folder)
        model = self._make()(
            self.model_id,
            folder,
            quantization=None,
            providers=GPU_PROVIDERS,
            sess_options=_gpu_session_options(),
        )
        model.recognize(np.zeros(1600, dtype=np.float32), sample_rate=16000)  # fails here, if
        return model

    def use_gpu(self, folder: Path | None) -> bool:
        """Move to the full model on the graphics card (`folder`), or back to the processor
        (None). Returns whether speech recognition runs on the graphics card now."""
        if not self.v3 or (folder is not None and self.gpu_failed):
            return False
        if (folder is not None) == self.on_gpu and self._model is not None:
            return self.on_gpu
        try:
            model = self._load_gpu(Path(folder)) if folder is not None else self._load_cpu()
        except Exception:
            log.exception("Couldn't move speech recognition to the graphics card")
            self.gpu_failed = True
            return self.on_gpu
        with self._lock:
            self._model = model
            self.gpu_dir = Path(folder) if folder is not None else None
            self.on_gpu = folder is not None
        gc.collect()  # the old model's memory goes back
        where = "graphics card" if self.on_gpu else "processor"
        log.info("Speech recognition runs on the %s", where)
        return self.on_gpu

    def _recognize(self, model, samples: np.ndarray) -> str:
        samples = samples.astype(np.float32)
        try:
            text = str(model.recognize(samples, sample_rate=16000))
        except Exception:
            if not self.on_gpu:
                raise
            # A driver update or a reset card: carry on with the processor.
            log.exception("Speech recognition failed on the graphics card; using the processor")
            self.gpu_dir, self.on_gpu, self.gpu_failed = None, False, True
            self._model = model = self._load_cpu()
            text = str(model.recognize(samples, sample_rate=16000))
        self.last_language = self._language_of(text)
        return text

    def _language_of(self, text: str) -> str:
        """The language it was in. v3 picks the language itself and doesn't say which; German
        shows in the words, and with one language chosen that is it."""
        if not self.v3:
            return "en"
        if looks_german(text):
            return "de"
        return self.languages[0] if len(self.languages) == 1 else "en"


class CanaryTranscriber(Transcriber):
    """NVIDIA Canary (through onnx-asr), chosen in Settings -> Advanced."""

    name = "Canary"

    def __init__(
        self,
        model_dir: Path,
        model_type: str,
        languages: list[str] | None = None,
        catalog_id: str = "",
        make_model: Callable | None = None,
    ):
        super().__init__()
        self.model_dir = Path(model_dir)
        self.model_type = model_type  # "nemo-canary-1b-v2", or "nemo-conformer-aed" for others
        self.languages = list(languages or ["en"])
        self.catalog_id = catalog_id
        self.last_language = self.languages[0]
        self._make_model = make_model  # onnx_asr.load_model (a fake in tests)

    def _load(self):
        make = self._make_model
        if make is None:
            import onnx_asr

            make = onnx_asr.load_model
        log.info("Loading the Canary speech model from %s", self.model_dir)
        return make(
            self.model_type, self.model_dir, quantization="int8", providers=["CPUExecutionProvider"]
        )  # its compact version fails on DirectML

    def _recognize(self, model, samples: np.ndarray) -> str:
        language = self.languages[0]
        self.last_language = language
        return str(
            model.recognize(samples.astype(np.float32), sample_rate=16000, language=language)
        )


class WhisperTranscriber(Transcriber):
    name = "Whisper"

    def __init__(
        self,
        model_size: str = "base",
        languages: list[str] | None = None,
        model_dir: Path | None = None,
        make_model: Callable | None = None,
    ):
        super().__init__()
        self.languages = list(languages or ["en"])
        self.model_size = model_name(model_size, self.languages)
        self.model_dir = Path(model_dir) if model_dir else None  # a bundled copy, if any
        self._make_model = make_model  # faster_whisper.WhisperModel (a fake in tests)
        self.last_language = self.languages[0]

    def _load(self):
        make = self._make_model
        if make is None:
            # Plain HTTPS downloads: the Xet transfer path left an empty model.bin in the
            # built app (huggingface_hub 2.x).
            os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
            from faster_whisper import WhisperModel

            make = WhisperModel
        if self.model_dir is not None and is_complete(self.model_dir):
            log.info("Loading Whisper model %r from %s", self.model_size, self.model_dir)
            source = str(self.model_dir)
        else:
            log.info("Loading Whisper model %r (downloads on first use)...", self.model_size)
            source = self.model_size
        return make(source, device="cpu", compute_type="int8", cpu_threads=whisper_threads())

    def _run(self, model, samples, language: str | None):
        segments, info = model.transcribe(
            samples,
            language=language,
            beam_size=1,
            condition_on_previous_text=False,
            without_timestamps=True,
        )
        return " ".join(s.text.strip() for s in segments), info

    def _warm(self, model, samples: np.ndarray) -> None:
        self._run(model, samples, self.languages[0])  # no language detection for silence

    def _recognize(self, model, samples: np.ndarray) -> str:
        if len(self.languages) == 1:
            self.last_language = self.languages[0]
            return self._run(model, samples, self.languages[0])[0]
        text, info = self._run(model, samples, None)  # Whisper detects the language
        heard = getattr(info, "language", None)
        if heard not in self.languages:
            # It guessed a language you don't speak (short or noisy audio does that): use the
            # most likely one of yours instead.
            scores = dict(getattr(info, "all_language_probs", None) or [])
            heard = max(self.languages, key=lambda code: scores.get(code, 0.0))
            log.info("Heard %r as %s; transcribing again as %s", text, info.language, heard)
            text = self._run(model, samples, heard)[0]
        self.last_language = heard
        return text


def _gpu_session_options():
    import onnxruntime as ort

    opts = ort.SessionOptions()
    opts.enable_mem_pattern = False  # DirectML needs these two
    opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    opts.log_severity_level = 3  # not the note that some steps run on the processor
    return opts


def parakeet_available(cfg) -> Path | None:
    """The Parakeet model's folder if it's complete (and onnx-asr is installed): v3, or else
    the English-only v2 of older installs."""
    import importlib.util

    if not importlib.util.find_spec("onnx_asr"):
        return None
    for name in (PARAKEET_DIR, PARAKEET_V2_DIR):
        folder = resolve_model_path(cfg, name)
        if is_complete(folder, PARAKEET_FILES):
            return folder
    return None


def parakeet_handles(cfg, parakeet: Path) -> bool:
    """Can this Parakeet model (v3, or the English-only v2) understand all your languages?"""
    v3 = not Path(parakeet).name.endswith("v2")
    languages = set(cfg.languages)
    if not languages <= (PARAKEET_LANGUAGES if v3 else {"en"}):
        return False
    return len(languages) == 1 or languages <= PARAKEET_MIXES


def choose_engine(cfg, parakeet: Path | None) -> str:
    """'parakeet' or 'whisper' for these settings."""
    if cfg.speech_engine == "whisper":
        return "whisper"
    if parakeet is None:
        if cfg.speech_engine == "parakeet":
            log.warning("The Parakeet speech model isn't in %s; using Whisper.", PARAKEET_DIR)
        return "whisper"
    return "parakeet" if parakeet_handles(cfg, parakeet) else "whisper"


def gpu_model_dir(cfg, find_gpu=None) -> Path | None:
    """The full model's folder, when speech recognition should run on the graphics card now:
    switched on, downloaded, and a suitable card is there."""
    from abdoh_core.audio import gpu_model

    folder = resolve_model_path(cfg, gpu_model.FOLDER)
    if not getattr(cfg, "use_gpu", False) or not gpu_model.ready(folder):
        return None
    if find_gpu is None:
        from abdoh_core.audio.gpu import find_gpu
    return folder if find_gpu() is not None else None


def make_transcriber(cfg) -> Transcriber:
    """The speech recognizer for these settings: the model chosen in Settings -> Advanced once
    it's downloaded (abdoh_core/audio/models.py), otherwise the recommended one."""
    from abdoh_core.audio import models

    local = local_config(cfg)
    model = models.chosen(local)
    if model is not None and models.is_ready(local, model):
        return with_arabic(cfg, models.transcriber_for(local, model))
    parakeet = parakeet_available(local)
    if choose_engine(local, parakeet) == "parakeet":
        gpu = gpu_model_dir(local) if not Path(parakeet).name.endswith("v2") else None
        return with_arabic(
            cfg, ParakeetTranscriber(parakeet, languages=local.languages, gpu_dir=gpu)
        )
    fallback = local.speech_engine != "whisper" and local.languages == ["en"]
    return with_arabic(cfg, _whisper(local, fallback=fallback))


def local_config(cfg):
    """The settings as the speech model on this computer sees them: without Arabic when Munsit
    hears it (so English stays with Parakeet, not Whisper)."""
    if not getattr(cfg, "uses_munsit", False):
        return cfg
    from dataclasses import replace

    return replace(cfg, languages=cfg.local_languages)


def with_arabic(cfg, transcriber: Transcriber) -> Transcriber:
    """The transcriber, with Munsit hearing Arabic alongside it when that's chosen."""
    if getattr(cfg, "uses_munsit", False):
        from abdoh_core.audio.munsit import Munsit

        transcriber.arabic = Munsit(cfg.munsit_api_key)
        log.info("Arabic goes to Munsit (CNTXT AI's cloud); the rest stays on this computer")
    return transcriber


def _whisper(cfg, fallback: bool = False) -> WhisperTranscriber:
    cfg = local_config(cfg)
    size = ENGLISH_FALLBACK if fallback else cfg.whisper_model
    name = model_name(size, cfg.languages)
    return WhisperTranscriber(
        size, cfg.languages, model_dir=resolve_model_path(cfg, model_folder(name))
    )


def load_transcriber(cfg, make=make_transcriber, fallback=_whisper) -> Transcriber:
    """The recognizer for these settings with its model loaded. If Parakeet can't be loaded
    (a damaged file, too little memory), Whisper takes over. Raises if nothing loads."""
    transcriber = make(cfg)
    try:
        transcriber.warm_up()
    except Exception:
        if not isinstance(transcriber, ParakeetTranscriber):
            raise
        log.exception("Couldn't load the Parakeet speech model; using Whisper instead")
        arabic = transcriber.arabic
        transcriber = fallback(cfg, fallback=True)
        transcriber.arabic = arabic
        transcriber.warm_up()
    return transcriber

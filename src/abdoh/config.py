"""Load config.yaml + .env into a typed Config, and set up logging."""

import logging
import logging.handlers
import os
import re
import shutil
import sys
from dataclasses import dataclass, field, fields
from pathlib import Path

from abdoh_core.env import (
    ANTHROPIC_KEY,  # noqa: F401
    GEMINI_KEY,
    MUNSIT_KEY,
    OPENROUTER_KEY,
    api_key_source,  # noqa: F401
    read_api_key,
    save_api_key,  # noqa: F401
)
from abdoh_core.files import read_settings, read_text, write_atomic  # noqa: F401
from abdoh_core.paths import is_models_path, resolve_model, writable_models_dir
from abdoh_core.quiet import USUAL as QUIET_HOURS

log = logging.getLogger(__name__)

# Files that ship with Abdoh (example files, bundled models): the project folder, or the
# inside of the built Abdoh.exe.
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))


def _default_app_dir() -> Path:
    """The folder holding config.yaml, commands.yaml, .env and models/."""
    if os.environ.get("ABDOH_HOME"):
        return Path(os.environ["ABDOH_HOME"])
    if getattr(sys, "frozen", False):  # the built Abdoh.exe keeps your files in your profile
        return Path(os.environ.get("APPDATA", Path.home())) / "Abdoh"
    return Path(__file__).resolve().parents[2]  # the project folder


DEFAULT_APP_DIR = _default_app_dir()


CLAUDE_BACKENDS = ("auto", "code", "api", "openrouter", "chatgpt", "gemini", "gemini_key", "off")
# The AI accounts, in Automatic's default order: the plans first (already paid for), then the
# pay-per-use keys (abdoh/claude/health.py names them)
AI_ORDER = ("code", "chatgpt", "gemini", "api", "openrouter", "gemini_key")
SPEECH_ENGINES = ("auto", "parakeet", "whisper")
# Who turns Arabic into text: Whisper on this computer, or Munsit (CNTXT AI) in the cloud.
ARABIC_SPEECH = ("whisper", "munsit")
# The ink colours Abdoh draws with (abdoh/overlay/ink.py COLORS has their RGB).
INK_COLORS = ("cyan", "violet", "green", "amber", "pink", "white", "blue", "teal", "orange",
              "red", "yellow")  # fmt: skip
THEMES = ("system", "light", "dark")
WAKE_MEDIA_ACTIONS = ("nothing", "duck", "pause")
WAKE_CALL_ACTIONS = ("nothing", "duck")
# Watching or controlling the screen during a call: hear as ever, tell the AI, or wake word only
WATCH_CALL_ACTIONS = ("listen", "warn", "stop")
SIDE_TALK = ("smart", "strict", "all")  # abdoh/meant.py
# 2: `languages` replaced `language`. 3: Claude got more actions. (Both Abdoh 0.4.)
# 6: Abdoh became Xanthos (new wake words and wake word model). 7: Claude can switch lamps.
# 8: Xanthos became Krekos (new wake words and wake word model again).
# 9: Krekos became Abdoh again (Abdoh's wake words and wake word model). 10: Claude can move
# windows. 11: Claude can lock the computer and turn the screens off.
CONFIG_VERSION = 11
# Things Claude can do on the computer (abdoh.claude.reply.ACTION_HELP has the same names).
CLAUDE_ACTIONS = (
    "open_url",
    "open_app",
    "play_youtube",
    "media",
    "timer",
    "volume",
    "brightness",
    "app_volume",
    "remind",
    "note",
    "mode",
    "displays",
    "audio_output",
    "dark_mode",
    "lamp",
    "window",
    "power",
)
# Settings older versions wrote that no longer do anything (vosk_model: the old wake word;
# mic_raw: 0.7.1-0.7.3's raw microphone).
REMOVED_KEYS = {"vosk_model", "mic_raw", "codoh_steps_at_once", "codoh_notify"}
WAKE_WORDS = ("abdoh", "hey abdoh", "ya abdoh")
# How speech recognition writes "Abdoh" (left out of your requests).
WAKE_WORD_ALIASES = ("abdo", "abdu", "abdou", "abdoo", "ab doe", "abdul")
WAKE_WORD_MODEL = "models/hey_abdoh.onnx"
LOG_FILE = "~/.abdoh/abdoh.log"
# The names it had for a while and how speech recognition wrote them: Krekos ("krecos",
# "cricos", "creekos", "yakrecos") and Xanthos ("zanthos", "xantos", "santos", "xanthus").
_OLD_NAME = re.compile(
    r"\b(?:ya ?)?[ckgp]r[aeiouy]{1,2}(?:ck|c|k)[aou]{1,2}(?:e?s|ze?)?\b|\b[xzs]anth?[ou]s\b"
)
_OLD_MODELS = ("hey_xanthos.onnx", "hey_krekos.onnx")
_OLD_LOGS = ("~/.xanthos/xanthos.log", "~/.krekos/krekos.log")
# By the config version that added them: switched on for people upgrading from before it.
NEW_ACTIONS = {
    3: ("volume", "brightness", "remind", "note"),
    4: ("app_volume",),
    5: ("mode", "displays", "audio_output", "dark_mode"),
    7: ("lamp",),
    10: ("window",),
    11: ("power",),
}


def ai_order(order) -> list[str]:
    """`claude.order` as Abdoh uses it: the known accounts in the order given, each once, with
    any it doesn't name (a new kind of account) after them in the default order."""
    given = [a for a in (order if isinstance(order, list | tuple) else []) if a in AI_ORDER]
    given = list(dict.fromkeys(given))
    return given + [a for a in AI_ORDER if a not in given]


@dataclass
class ClaudeConfig:
    # auto: every account you connected, in `order` (the next answers when one can't); or one:
    # code (your Claude account), chatgpt, gemini (your Gemini plan), api (Claude API key),
    # openrouter, gemini_key (a Gemini API key); or off
    backend: str = "auto"
    order: list[str] = field(default_factory=lambda: list(AI_ORDER))
    code_path: str = ""  # claude.exe; empty = find it
    code_model: str = ""  # empty = your Claude Code default
    model: str = "claude-opus-5-5"  # API key only
    max_tokens: int = 4000  # API key and OpenRouter only
    openrouter_model: str = "openrouter/auto"  # OpenRouter only: any model there
    chatgpt_model: str = ""  # your ChatGPT plan only: one of its models; empty = its first
    gemini_model: str = ""  # your Gemini plan only (Antigravity): empty = its default
    gemini_key_model: str = "gemini-flash-latest"  # a Gemini API key only
    # Automatic: when an account can't answer (its limit, credit, key...), the next one in
    # `order` does until it's back (abdoh/claude/chain.py). Off: only the first one answers.
    fallback: bool = True
    # Pictures made by AI on the board (with an OpenRouter key): the model that makes them
    openrouter_image_model: str = "black-forest-labs/flux-3-image-klein"
    effort: str = "low"  # how hard Claude thinks (your Claude account)
    # The other accounts' own (abdoh/claude/effort.py). Empty: the API key as `effort`, the
    # others whatever their model does by itself.
    api_effort: str = ""
    chatgpt_effort: str = ""
    gemini_effort: str = ""
    gemini_key_effort: str = ""
    openrouter_effort: str = ""
    allow_web: bool = True  # Claude Code may search the web
    allow_files: bool = True  # Claude Code may work with your files and run commands
    allow_screen: bool = True  # Claude may look at the screen you're using when you ask about it
    allow_self_edit: bool = True  # Claude may change your commands, modes and roles when you ask
    allow_pages: bool = True  # Claude may read and change your pages (abdoh/pages)
    allow_logs: bool = True  # Claude may read Abdoh's log to explain what happened (ACTION logs)
    allow_browser: bool = False  # Abdoh's own private browser (Epic 16; enabled on first open)
    actions: list[str] = field(default_factory=lambda: list(CLAUDE_ACTIONS))  # it may do these
    folders: list[str] = field(default_factory=list)  # where it may work with files; [] = home
    # Use the mouse and keyboard on the screen it saw (ABDOH_EPIC_21.md); needs allow_screen.
    allow_control: bool = True
    instructions: str = ""  # your own instructions, sent with every request
    # claude.ai connectors Claude Code may use (connect them at claude.ai → Settings → Connectors)
    connectors: list[str] = field(default_factory=lambda: ["Gmail", "Google Calendar"])
    timeout_seconds: float = 120
    # A reply still working after this long with nothing new to say goes on in the background,
    # and Abdoh listens again (0: never); background work gets this many minutes (story 187).
    background_after_seconds: float = 45
    background_minutes: float = 30
    followup_seconds: float = 60  # a follow-up within this time gets the last exchange as context
    listen_after_question: bool = True  # answer Claude's questions without the wake word
    translate_target: str = "English"
    voice_reply_max_sentences: int = 4


@dataclass
class Config:
    config_version: int = CONFIG_VERSION  # for upgrading settings files from older versions
    wake_words: list[str] = field(default_factory=lambda: list(WAKE_WORDS))
    # Other spellings speech recognition may write for "Abdoh", left out of your requests.
    wake_word_aliases: list[str] = field(default_factory=lambda: list(WAKE_WORD_ALIASES))
    wake_word_model: str = WAKE_WORD_MODEL  # openWakeWord; missing -> hotkey only
    wake_word_threshold: float = 0.4
    wake_word_voice_threshold: float = 0.5  # with your voice check: how sure it must be it's you
    hotkey: str = "ctrl+alt+space"  # push-to-talk / stop speaking; "" turns it off
    languages: list[str] = field(default_factory=lambda: ["en"])  # what you speak to Abdoh
    speech_engine: str = "auto"  # auto | parakeet (English, most accurate) | whisper
    # Arabic: whisper (on this computer) or munsit (CNTXT AI's cloud, needs MUNSIT_API_KEY;
    # the other languages stay with the model on this computer).
    arabic_speech: str = "whisper"
    use_gpu: bool = True  # speech recognition on a suitable graphics card (abdoh/gpu.py)
    whisper_model: str = "small"  # Whisper size, used for languages other than English
    speech_model: str = ""  # chosen in Settings → Advanced (abdoh/models.py); "": recommended
    match_threshold: int = 85
    silence_seconds: float = 0.6
    confirm_actions: str = "sound"  # sound: a short sound after "open Spotify"; words: say it
    follow_up_seconds: float = 6.0  # after a reply, keep listening this long (0 = off)
    mail_send_without_asking: bool = False  # Gmail (story 178): send without reading it back first
    # A reminder set here also comes to your paired phones as a notification (story 185).
    reminders_to_phone: bool = True
    # Proactive routine alerts (Epic 16): quiet hours defer non-urgent alerts until morning.
    quiet_hours_on: bool = True  # off keeps the times
    quiet_hours: str = QUIET_HOURS
    routines_to_phone: bool = True
    # Abdoh speaks up this many minutes before a calendar event (0: never; story 186).
    calendar_heads_up_minutes: int = 10
    # A brief of the day (story 190): the first time you talk to Abdoh after this time ("08:00";
    # "": off), it first tells you about today's events, reminders and new mail.
    morning_brief: str = ""
    morning_brief_spoken: bool = False  # ... or it speaks up at the time, without being woken
    # In a lesson (a role explaining on the board, the window open), listen without the wake word
    # until this long passes with no word from either side (0 = off: always the wake word).
    lesson_listen_seconds: float = 120.0
    # Watching your screen (ACTION watch): a picture when it changed, at most this often, and
    # the watch ends after this many minutes without a word from you (0 = only when told).
    watch_seconds: float = 5.0
    watch_minutes: float = 20.0
    # Live (story 269): checked several times a second, a picture as soon as a change settles
    # (watch_seconds is then not used).
    watch_live: bool = True
    # Drawing on the screen it sees (ABDOH_EPIC_20.md): pointing, circling, arrows, labels, on
    # the screen you're using; the ink's colour and how long a mark stays (seconds).
    draw_on_screen: bool = True
    ink_color: str = "cyan"
    ink_seconds: float = 15.0
    wake_word_interrupts: bool = True  # saying the wake word stops a reply
    # Off: the wake word does nothing while another app uses the microphone (the hotkey works)
    wake_during_calls: bool = True
    # Off: in a call Abdoh says nothing by itself (news, reminders); it's shown, and said after
    speak_during_calls: bool = True
    watching_in_calls: str = "listen"  # WATCH_CALL_ACTIONS
    # While it listens without its name (a lesson, watching or controlling the screen, right after
    # an answer): what to do when it isn't clear that it was said to Abdoh. smart: what fits what
    # you're doing; strict: only what's clearly for it; all: everything is (you're alone).
    side_talk: str = "smart"
    show_not_for_me: bool = True  # what it left alone stays in the window, faintly, to correct it
    keep_unclear_clips: bool = False  # keep "heard you but no words" recordings for a day
    voice_interrupts: bool = True  # just start talking to stop a reply (no wake word)
    voice_interrupt_sensitivity: str = "medium"  # low | medium | high
    duck_others: bool = True  # other apps go quieter while Abdoh listens and answers
    duck_percent: int = 30  # ... to this share of their volume
    # What happens to music/videos on wake: nothing | duck | pause (pauses playing media & resumes)
    wake_media_action: str = "pause"
    # What happens to live calls on wake: nothing | duck (live calls are never paused)
    wake_call_action: str = "duck"
    allow_power: bool = True  # Abdoh may put the computer to sleep, shut it down, restart it
    memory: bool = True  # Abdoh remembers things about you (memory.yaml); off: nothing is sent
    # Your conversations are kept this many days (conversations/), for "what did we discuss
    # yesterday?". Off, or memory off: nothing new is kept.
    keep_conversations: bool = True
    conversation_days: int = 7
    # Once a day is over, the AI sums it up; the summaries stay much longer than the words.
    day_summaries: bool = True
    summary_days: int = 365
    # What's ahead (calendar, reminders, dates you mentioned) goes to the AI with each new
    # conversation, so it brings up what matters by itself (ahead.py).
    think_ahead: bool = True
    # What you say reminds of an earlier talk: it goes along, so the AI needn't ask for it first
    # (recall.py; searched on this computer).
    reminded_by_itself: bool = True
    # From a finished day, with its summary: lasting facts about you go into the memory.
    learn_from_days: bool = True
    # A CAPTCHA or a sign-in stops a browser task: Abdoh opens its window there, then goes on.
    browser_hand_over: bool = True
    # "Post it, no need to ask me": a browser task does what you asked for without your OK
    # (browser/leave.py). A routine has its own boxes for that.
    browser_without_asking: bool = True
    max_record_seconds: float = 10
    tts_engine: str = "piper"  # piper: natural voices; windows: the Windows voice
    piper_voice_en: str = "en_US-lessac-medium"  # Piper's voice for English ...
    piper_voice_de: str = "de_DE-thorsten-medium"  # ... and for German
    # ... and for Arabic: Piper's, or one of Munsit's ("munsit:<voice id>", needs its key)
    piper_voice_ar: str = "ar_JO-kareem-medium"
    tts_rate: int = 175
    tts_voice: str = ""  # a voice's name; "" = the system's default voice
    mic_device: str = ""  # a microphone's name; "" = the system's default microphone
    allow_run: bool = False
    dates_with_ai: bool = True  # a day in words the date field can't read: the AI says which
    check_updates: bool = True  # look for a new version once a day
    theme: str = "system"  # system | light | dark: Abdoh's window and phone theme
    setup_done: bool = False  # the first-start setup was finished (or skipped)
    # Abdoh from your phone (abdoh/phone): a page for paired phones, on 127.0.0.1 only; Tailscale
    # shares it with your phone (Settings → Phone).
    phone: bool = False
    phone_port: int = 47811
    phone_control: bool = False  # the phone may use the mouse and keyboard (its live view)
    claude: ClaudeConfig = field(default_factory=ClaudeConfig)
    log_file: str = LOG_FILE
    # Not read from config.yaml:
    app_dir: Path = DEFAULT_APP_DIR
    anthropic_api_key: str | None = None
    openrouter_api_key: str | None = None  # OpenRouter: Claude, GPT, Gemini... with one key
    gemini_api_key: str | None = None  # Google AI Studio: Gemini, pay per use
    munsit_api_key: str | None = None  # Munsit, for Arabic speech (arabic_speech: munsit)

    @property
    def has_api_key(self) -> bool:
        return bool(self.anthropic_api_key)

    @property
    def has_openrouter_key(self) -> bool:
        return bool(self.openrouter_api_key)

    @property
    def has_gemini_key(self) -> bool:
        return bool(self.gemini_api_key)

    @property
    def uses_munsit(self) -> bool:
        """Arabic goes to Munsit: you speak it, chose Munsit, and its key is there."""
        return (
            "ar" in self.languages and self.arabic_speech == "munsit" and bool(self.munsit_api_key)
        )

    @property
    def local_languages(self) -> list[str]:
        """The languages the speech model on this computer must understand: Arabic is left to
        Munsit when it handles it."""
        if not self.uses_munsit:
            return list(self.languages)
        return [lang for lang in self.languages if lang != "ar"] or ["en"]

    @property
    def commands_path(self) -> Path:
        return self.app_dir / "commands.yaml"

    @property
    def env_path(self) -> Path:
        return self.app_dir / ".env"

    @property
    def writable_models_dir(self) -> Path:
        return writable_models_dir(self.app_dir)

    def resolve_model(self, path: str) -> Path:
        """Resolve a model path across ABDOH_MODELS_DIR, app dir, shared suite cache, legacy dir,
        and BUNDLE_DIR."""
        return resolve_model(path, self.app_dir, BUNDLE_DIR)

    def resolve(self, path: str) -> Path:
        """Resolve a path from config relative to the app dir (and expand ~). For ``models/*``
        paths, also checks the shared suite models cache and legacy Abdoh cache before falling
        back to BUNDLE_DIR."""
        p = Path(path).expanduser()
        if p.is_absolute():
            return p
        if is_models_path(p):
            return self.resolve_model(path)
        own, bundled = self.app_dir / p, BUNDLE_DIR / p
        return bundled if not own.exists() and bundled.exists() else own


def _ensure_copy(target: Path, example_name: str) -> None:
    example = target.parent / example_name
    if not example.exists():
        example = BUNDLE_DIR / example_name
    if not target.exists() and example.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(example, target)
        log.info("Created %s from %s", target, example)


def upgrade(raw: dict) -> dict:
    """Settings from an older Abdoh, brought up to date (the file itself is rewritten the next
    time settings are saved). Only values still at their old default are changed."""
    version = raw.get("config_version", 1)
    if not isinstance(version, int):  # edited by hand
        log.warning("config_version isn't a number: %r", version)
        version = 1
    if version >= CONFIG_VERSION:
        return raw
    raw = dict(raw)
    claude = raw.get("claude")
    if isinstance(claude, dict) and isinstance(claude.get("actions"), list):
        # New things Claude can do are allowed until you turn them off, like the others.
        added = [a for v, names in NEW_ACTIONS.items() if version < v for a in names]
        actions = [*claude["actions"], *(a for a in added if a not in claude["actions"])]
        raw["claude"] = {**claude, "actions": actions}
    raw["config_version"] = CONFIG_VERSION
    if version < 2:
        _upgrade_from_1(raw)
    if version < 9:
        _rename(raw)
    return raw


def _upgrade_from_1(raw: dict) -> None:
    if "languages" not in raw:  # `language: null` meant "detect it": English and Arabic now
        language = raw.pop("language", "en")
        raw["languages"] = [language] if language else ["en", "ar"]
    raw.pop("language", None)
    if raw.get("wake_word_threshold") == 0.5:
        raw["wake_word_threshold"] = 0.4
    if raw.get("whisper_model") == "base":
        raw["whisper_model"] = "small"
    words = raw.get("wake_words")  # "ya abdoh" came with Arabic (0.4)
    if isinstance(words, list) and "hey abdoh" in words and "ya abdoh" not in words:
        raw["wake_words"] = [*words, "ya abdoh"]


def _rename(raw: dict) -> None:
    """Abdoh became Xanthos, then Krekos, and Abdoh again: those names' wake words, spellings,
    model and log go (Abdoh's own stay as they are). Your own other wake words stay, and a list
    without the old names is left alone."""
    for key, new in (("wake_words", WAKE_WORDS), ("wake_word_aliases", WAKE_WORD_ALIASES)):
        words = raw.get(key)
        if isinstance(words, list):
            own = [w for w in words if not (isinstance(w, str) and _OLD_NAME.search(w.lower()))]
            if len(own) < len(words):
                raw[key] = [*new, *(w for w in own if w not in new)]
    if str(raw.get("wake_word_model", "")).endswith(_OLD_MODELS):
        raw["wake_word_model"] = WAKE_WORD_MODEL
    if raw.get("log_file") in _OLD_LOGS:
        raw["log_file"] = LOG_FILE


def load_config(app_dir: Path | None = None, broken: list | None = None) -> Config:
    """Load config.yaml from app_dir; create it and commands.yaml from the examples if missing.
    `broken`: as Abdoh starts (abdoh_core.files.read_settings)."""
    app_dir = Path(app_dir or DEFAULT_APP_DIR)
    _ensure_copy(app_dir / "config.yaml", "config.example.yaml")
    _ensure_copy(app_dir / "commands.yaml", "commands.example.yaml")

    raw = upgrade(read_settings(app_dir / "config.yaml", broken))
    known = {f.name for f in fields(Config)} - {
        "app_dir", "anthropic_api_key", "openrouter_api_key", "gemini_api_key", "munsit_api_key",
        "claude",
    }  # fmt: skip
    kwargs = {k: v for k, v in raw.items() if k in known}
    for k in raw.keys() - known - {"claude"} - REMOVED_KEYS:
        log.warning("Unknown config key ignored: %s", k)

    claude_raw = raw.get("claude") or {}
    if not isinstance(claude_raw, dict):  # "claude: off"
        log.warning("claude in config.yaml has no settings in it: using the usual ones")
        claude_raw = {}
    claude_known = {f.name for f in fields(ClaudeConfig)}
    claude = ClaudeConfig(**{k: v for k, v in claude_raw.items() if k in claude_known})
    if claude.backend not in CLAUDE_BACKENDS:
        log.warning("Unknown claude.backend %r; using 'auto'", claude.backend)
        claude.backend = "auto"
    claude.order = ai_order(claude.order)

    if not str(kwargs.get("quiet_hours", QUIET_HOURS) or "").strip():
        # Until 0.24 an empty time was the way to switch them off (epic 27, story 356).
        kwargs |= {"quiet_hours": QUIET_HOURS, "quiet_hours_on": False}

    cfg = Config(
        **kwargs,
        claude=claude,
        app_dir=app_dir,
        anthropic_api_key=read_api_key(app_dir),
        openrouter_api_key=read_api_key(app_dir, OPENROUTER_KEY),
        gemini_api_key=read_api_key(app_dir, GEMINI_KEY),
        munsit_api_key=read_api_key(app_dir, MUNSIT_KEY),
    )
    if cfg.speech_engine not in SPEECH_ENGINES:
        log.warning("Unknown speech_engine %r; using 'auto'", cfg.speech_engine)
        cfg.speech_engine = "auto"
    if cfg.arabic_speech not in ARABIC_SPEECH:
        log.warning("Unknown arabic_speech %r; using 'whisper'", cfg.arabic_speech)
        cfg.arabic_speech = "whisper"
    if cfg.theme not in THEMES:
        log.warning("Unknown theme %r; using 'system'", cfg.theme)
        cfg.theme = "system"
    if "wake_media_action" not in raw and raw.get("duck_others") is False:
        cfg.wake_media_action = "nothing"
        cfg.wake_call_action = "nothing"
    if cfg.wake_media_action not in WAKE_MEDIA_ACTIONS:
        log.warning("Unknown wake_media_action %r; using 'pause'", cfg.wake_media_action)
        cfg.wake_media_action = "pause"
    if cfg.watching_in_calls not in WATCH_CALL_ACTIONS:
        log.warning("Unknown watching_in_calls %r; using 'listen'", cfg.watching_in_calls)
        cfg.watching_in_calls = "listen"
    if cfg.side_talk not in SIDE_TALK:
        log.warning("Unknown side_talk %r; using 'smart'", cfg.side_talk)
        cfg.side_talk = "smart"
    if cfg.wake_call_action not in WAKE_CALL_ACTIONS:
        log.warning("Unknown wake_call_action %r; using 'duck'", cfg.wake_call_action)
        cfg.wake_call_action = "duck"
    if not cfg.languages:
        cfg.languages = ["en"]
    return cfg


def setup_logging(config: Config, console: bool = True, level: int = logging.INFO) -> None:
    """Rotating file log at config.log_file, plus console output when running in the foreground."""
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    root = logging.getLogger()
    root.setLevel(level)
    for h in list(root.handlers):
        root.removeHandler(h)
    for noisy in ("comtypes", "httpx", "httpx2", "httpcore", "anthropic", "faster_whisper", "PIL"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    log_path = config.resolve(config.log_file)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    # The log has what you said in it: keep today's and yesterday's only. (Abdoh 0.4 kept
    # numbered backups of any age: remove them.)
    for number in (1, 2, 3):
        log_path.with_name(f"{log_path.name}.{number}").unlink(missing_ok=True)
    file_handler = logging.handlers.TimedRotatingFileHandler(
        log_path, when="midnight", backupCount=1, encoding="utf-8"
    )
    file_handler.setFormatter(fmt)
    root.addHandler(file_handler)

    if console:
        stream = logging.StreamHandler()
        stream.setFormatter(fmt)
        root.addHandler(stream)

"""Load and save Codoh's config.yaml + .env into a typed CodohConfig, and set up logging."""

from __future__ import annotations

import logging
import logging.handlers
import os
import sys
from dataclasses import dataclass, field, fields
from pathlib import Path

import yaml

from abdoh_core import quiet
from abdoh_core.env import (
    ANTHROPIC_KEY,  # noqa: F401
    GEMINI_KEY,
    MUNSIT_KEY,
    OPENROUTER_KEY,
    api_key_source,  # noqa: F401
    read_api_key,
    save_api_key,  # noqa: F401
)
from abdoh_core.files import read_settings, read_text, write_atomic
from abdoh_core.paths import (
    installed_abdoh_models_dir,
    is_models_path,
    resolve_model,
    writable_models_dir,
)
from codoh import custom_themes, themes

log = logging.getLogger(__name__)

BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))

AI_ORDER = ("code", "chatgpt", "gemini", "api", "openrouter", "gemini_key")
TTS_ENGINES = ("piper", "windows", "off")
MEDIA_ACTIONS = ("pause", "duck", "nothing")
SPEECH_ENGINES = ("auto", "parakeet", "whisper")
ARABIC_SPEECH = ("whisper", "munsit")
MODES = ("ask", "auto_edit", "plan", "full")
EFFORTS = ("", "minimal", "low", "medium", "high", "xhigh", "max")
# What the pages do with it at once, the window's and the phone's: its name, what it can be
PAGE = {
    "working_logo": ("breathe", "turn", "bounce", "still"),
    "after_send": ("end", "stay"),
    "dates_with_ai": (True, False),
    "quotes_lead_back": (True, False),
    "fold_prompts": (True, False),
}
CONFIG_VERSION = 1
LOG_FILE = "~/.codoh/codoh.log"

_RUNTIME_FIELDS = frozenset(
    {
        "app_dir",
        "anthropic_api_key",
        "openrouter_api_key",
        "gemini_api_key",
        "munsit_api_key",
    }
)


def default_app_dir() -> Path:
    """Folder holding Codoh's config.yaml, .env, chats/, and runtime state.

    Priority:
    1. ``CODOH_HOME`` environment override.
    2. ``%APPDATA%\\Codoh`` when running as a frozen executable.
    3. ``~/.codoh`` in dev mode (never the repo root, so it never collides with Abdoh's files).
    """
    override = (os.environ.get("CODOH_HOME") or "").strip()
    if override:
        return Path(override).expanduser()
    if getattr(sys, "frozen", False):
        return Path(os.environ.get("APPDATA", Path.home())) / "Codoh"
    return Path.home() / ".codoh"


DEFAULT_APP_DIR = default_app_dir()


def for_page(cfg) -> dict:
    """The settings the pages go by at once (PAGE), as they are now."""
    return {name: getattr(cfg, name, can[0]) for name, can in PAGE.items()}


def legacy_abdoh_dir() -> Path:
    """Where a legacy Abdoh installation keeps its config.yaml, .env, and codoh/ folder."""
    override = (os.environ.get("ABDOH_HOME") or "").strip()
    if override:
        return Path(override).expanduser()
    if getattr(sys, "frozen", False):
        return Path(os.environ.get("APPDATA", Path.home())) / "Abdoh"
    repo_root = Path(__file__).resolve().parents[2]
    if (repo_root / "codoh" / "index.json").exists() or (repo_root / "config.yaml").exists():
        return repo_root
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", Path.home())) / "Abdoh"
    return Path.home() / ".abdoh"


def ai_order(order) -> list[str]:
    """Normalize account fallback order: known accounts in the given order, each once, followed by
    any missing known accounts in the default order."""
    given = [a for a in (order if isinstance(order, list | tuple) else []) if a in AI_ORDER]
    given = list(dict.fromkeys(given))
    return given + [a for a in AI_ORDER if a not in given]


@dataclass
class CodohConfig:
    config_version: int = CONFIG_VERSION
    theme: str = "system"  # one of codoh.themes.NAMES
    setup_done: bool = False
    working_logo: str = "breathe"  # how the logo of a chat that works moves (PAGE)
    after_send: str = "end"  # sending a message scrolls to the end, or stays where you read

    # AI & Orchestrator
    ai_order: list[str] = field(default_factory=lambda: list(AI_ORDER))
    fallback: bool = True
    orchestrator_account: str = ""  # "" = follow active chat or ai_order
    orchestrator_model: str = ""
    auto_computers: bool = False  # "auto" can also begin a new chat on a linked computer
    chat_summaries: bool = False  # a new chat is told what happened in the project's others
    agent_reactions: bool = True  # an agent can answer with an emoji on your message
    summary_account: str = ""  # who writes them: "" = like the orchestrator
    summary_model: str = ""
    code_path: str = ""  # claude.exe; empty = auto-detect
    steps_at_once: bool = False  # run multi-step plans without waiting for plan approval
    default_mode: str = "ask"  # ask | edit | plan | auto
    default_effort: str = ""  # "" | low | medium | high | max
    go_on_after_limit: bool = True  # a chat stopped by a used-up limit goes on when it resets
    command_limit_minutes: int = 10  # an agent's command running longer is stopped (0: never)
    update_agents: bool = True  # Claude Code, Codex and Antigravity kept up to date (new models)

    plan_prices: dict = field(default_factory=dict)  # what you pay a month: {"claude": 100.0}

    # Voice & Dictation
    voice_notify: bool = True
    quiet_on: bool = False  # nothing is said, and the phone doesn't ring, in quiet_hours
    quiet_hours: str = quiet.USUAL
    listen_after_notice: str = "always"  # always | questions | off: hears your answer to a notice
    speak_during_calls: bool = True  # off: no notice while another app uses the microphone
    listen_during_calls: bool = True  # off: no answer is heard while another app uses it
    media_while_talking: str = "pause"  # pause | duck | nothing: music during a notice, when
    # Abdoh isn't there to do it its own way
    run_where: str = "local"  # local | cloud | auto: where new chats run their agent
    call_barge_in: bool = True  # talking over Codoh on a call stops it
    call_agent: bool = True  # on a call the chat's own agent answers (a copy of its session)
    tidy_dictation: bool = True  # the orchestrator tidies voice typing into a clean message
    quotes_lead_back: bool = True  # a quoted part of a sent message, clicked: to where it's from
    fold_prompts: bool = True  # a long prompt shows its beginning, and Read more
    dates_with_ai: bool = True  # a day in words the date field can't read: the AI says which
    tts_engine: str = "piper"  # piper | windows | off
    piper_voice_en: str = "en_US-lessac-medium"
    piper_voice_de: str = "de_DE-thorsten-medium"
    piper_voice_ar: str = "ar_JO-kareem-medium"
    tts_rate: int = 175
    tts_voice: str = ""
    languages: list[str] = field(default_factory=lambda: ["en"])
    speech_engine: str = "auto"  # auto | parakeet | whisper
    arabic_speech: str = "whisper"  # whisper | munsit
    whisper_model: str = "small"
    speech_model: str = ""
    use_gpu: bool = True
    mic_device: str = ""

    # Phone PWA
    phone: bool = False
    phone_port: int = 47821
    phone_https_port: int = 8443
    phone_terminal: bool = False

    # Abdoh Bridge & Updates
    abdoh_bridge: bool = True
    check_updates: bool = True
    log_file: str = LOG_FILE

    # Runtime (not stored in config.yaml)
    app_dir: Path = DEFAULT_APP_DIR
    anthropic_api_key: str | None = None
    openrouter_api_key: str | None = None
    gemini_api_key: str | None = None
    munsit_api_key: str | None = None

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
    def has_munsit_key(self) -> bool:
        return bool(self.munsit_api_key)

    @property
    def uses_munsit(self) -> bool:
        return (
            "ar" in self.languages and self.arabic_speech == "munsit" and bool(self.munsit_api_key)
        )

    @property
    def local_languages(self) -> list[str]:
        if not self.uses_munsit:
            return list(self.languages)
        return [lang for lang in self.languages if lang != "ar"] or ["en"]

    @property
    def config_path(self) -> Path:
        return self.app_dir / "config.yaml"

    @property
    def env_path(self) -> Path:
        return self.app_dir / ".env"

    @property
    def writable_models_dir(self) -> Path:
        return writable_models_dir(self.app_dir)

    def resolve_model(self, path: str) -> Path:
        """Resolve a model path across ABDOH_MODELS_DIR, app dir, shared suite cache, legacy
        Abdoh models dir, an installed Abdoh, and BUNDLE_DIR."""
        abdoh = installed_abdoh_models_dir()
        return resolve_model(path, self.app_dir, BUNDLE_DIR, (abdoh,) if abdoh else ())

    def resolve(self, path: str) -> Path:
        """Resolve a config path relative to app_dir (and expand ~). For ``models/*`` paths,
        delegates to ``resolve_model`` so Abdoh and Codoh share one on-disk model cache."""
        p = Path(path).expanduser()
        if p.is_absolute():
            return p
        if is_models_path(p):
            return self.resolve_model(path)
        own, bundled = self.app_dir / p, BUNDLE_DIR / p
        return bundled if not own.exists() and bundled.exists() else own

    def to_yaml_dict(self) -> dict:
        """Serialize persistent settings (excluding runtime keys and app_dir) for config.yaml."""
        data: dict = {}
        for f in fields(self):
            if f.name in _RUNTIME_FIELDS:
                continue
            val = getattr(self, f.name)
            data[f.name] = list(val) if isinstance(val, list) else val
        return data


def _validate(cfg: CodohConfig) -> CodohConfig:
    if cfg.theme not in themes.NAMES and not custom_themes.is_custom(cfg.theme):
        log.warning("Unknown theme %r; using 'system'", cfg.theme)
        cfg.theme = "system"
    try:
        cfg.command_limit_minutes = max(0, min(240, int(cfg.command_limit_minutes)))
    except (TypeError, ValueError):
        cfg.command_limit_minutes = 10
    try:
        cfg.quiet_hours = quiet.quiet_range(cfg.quiet_hours)
    except ValueError:
        cfg.quiet_hours = quiet.USUAL
    if cfg.run_where not in ("local", "cloud", "auto"):
        log.warning("Unknown run_where %r; using 'local'", cfg.run_where)
        cfg.run_where = "local"
    if cfg.tts_engine not in TTS_ENGINES:
        log.warning("Unknown tts_engine %r; using 'piper'", cfg.tts_engine)
        cfg.tts_engine = "piper"
    if cfg.media_while_talking not in MEDIA_ACTIONS:
        log.warning("Unknown media_while_talking %r; using 'pause'", cfg.media_while_talking)
        cfg.media_while_talking = "pause"
    if cfg.speech_engine not in SPEECH_ENGINES:
        log.warning("Unknown speech_engine %r; using 'auto'", cfg.speech_engine)
        cfg.speech_engine = "auto"
    if cfg.arabic_speech not in ARABIC_SPEECH:
        log.warning("Unknown arabic_speech %r; using 'whisper'", cfg.arabic_speech)
        cfg.arabic_speech = "whisper"
    if cfg.default_mode not in MODES:
        log.warning("Unknown default_mode %r; using 'ask'", cfg.default_mode)
        cfg.default_mode = "ask"
    if cfg.default_effort not in EFFORTS:
        log.warning("Unknown default_effort %r; using ''", cfg.default_effort)
        cfg.default_effort = ""
    for name, can in PAGE.items():
        if getattr(cfg, name) not in can:
            log.warning("Unknown %s %r; using %r", name, getattr(cfg, name), can[0])
            setattr(cfg, name, can[0])
    cfg.ai_order = ai_order(cfg.ai_order)
    prices = cfg.plan_prices if isinstance(cfg.plan_prices, dict) else {}
    cfg.plan_prices = {
        str(k): float(v)
        for k, v in prices.items()
        if isinstance(v, int | float) and not isinstance(v, bool) and 0 < v < 100_000
    }
    if not isinstance(cfg.languages, list) or not cfg.languages:
        cfg.languages = ["en"]
    else:
        cleaned = [str(lang).strip().lower() for lang in cfg.languages if str(lang).strip()]
        cfg.languages = list(dict.fromkeys(cleaned)) or ["en"]
    try:
        cfg.tts_rate = max(80, min(350, int(cfg.tts_rate)))
    except (TypeError, ValueError):
        cfg.tts_rate = 175
    try:
        port = int(cfg.phone_port)
        cfg.phone_port = port if 1024 <= port <= 65535 else 47821
    except (TypeError, ValueError):
        cfg.phone_port = 47821
    try:
        https_port = int(cfg.phone_https_port)
        cfg.phone_https_port = https_port if 1 <= https_port <= 65535 else 8443
    except (TypeError, ValueError):
        cfg.phone_https_port = 8443
    return cfg


def _read_key_with_fallback(app_dir: Path, name: str, legacy_dir: Path | None) -> str | None:
    key = read_api_key(app_dir, name)
    if key is not None:
        return key
    # Respect an explicit empty entry in Codoh's own .env (user explicitly cleared the key).
    env_file = app_dir / ".env"
    if env_file.exists():
        try:
            for line in read_text(env_file).splitlines():
                if line.split("=", 1)[0].strip() == name:
                    return None
        except OSError:
            pass
    if legacy_dir is not None and legacy_dir != app_dir and (legacy_dir / ".env").exists():
        return read_api_key(legacy_dir, name)
    return None


def load_config(
    app_dir: Path | None = None,
    *,
    legacy_env_dir: Path | None = None,
    broken: list | None = None,
) -> CodohConfig:
    """Load ``config.yaml`` and ``.env`` from ``app_dir`` into a validated :class:`CodohConfig`.

    When ``app_dir`` is omitted, uses :func:`default_app_dir` and (if Codoh has no ``.env`` yet)
    falls back to the legacy Abdoh ``.env`` for API keys on first run. Passing an explicit
    ``app_dir`` stays isolated unless ``legacy_env_dir`` is also supplied. ``broken``: as Codoh
    starts (abdoh_core.files.read_settings).
    """
    using_default = app_dir is None
    resolved_dir = Path(default_app_dir() if using_default else app_dir)
    fallback_dir = (
        legacy_env_dir
        if legacy_env_dir is not None
        else (legacy_abdoh_dir() if using_default else None)
    )

    raw = read_settings(resolved_dir / "config.yaml", broken)
    known = {f.name for f in fields(CodohConfig)} - _RUNTIME_FIELDS
    kwargs = {k: v for k, v in raw.items() if k in known}
    for k in raw.keys() - known:
        log.warning("Unknown Codoh config key ignored: %s", k)

    cfg = CodohConfig(
        **kwargs,
        app_dir=resolved_dir,
        anthropic_api_key=_read_key_with_fallback(resolved_dir, ANTHROPIC_KEY, fallback_dir),
        openrouter_api_key=_read_key_with_fallback(resolved_dir, OPENROUTER_KEY, fallback_dir),
        gemini_api_key=_read_key_with_fallback(resolved_dir, GEMINI_KEY, fallback_dir),
        munsit_api_key=_read_key_with_fallback(resolved_dir, MUNSIT_KEY, fallback_dir),
    )
    return _validate(cfg)


def save_config(cfg: CodohConfig, patch: dict | None = None) -> CodohConfig:
    """Apply ``patch`` (if provided), validate, and write ``cfg.config_path`` atomically."""
    if patch:
        known = {f.name for f in fields(CodohConfig)} - _RUNTIME_FIELDS
        for key, value in patch.items():
            if key in known:
                setattr(cfg, key, value)
            else:
                log.warning("Unknown Codoh config key ignored in save_config: %s", key)
    _validate(cfg)
    text = yaml.safe_dump(cfg.to_yaml_dict(), sort_keys=False, allow_unicode=True)
    write_atomic(cfg.config_path, text)
    return cfg


def setup_logging(config: CodohConfig, console: bool = True, level: int = logging.INFO) -> None:
    """Rotating file log at ``config.log_file``, plus console output when foreground."""
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    root = logging.getLogger()
    root.setLevel(level)
    for h in list(root.handlers):
        root.removeHandler(h)
    for noisy in ("comtypes", "httpx", "httpx2", "httpcore", "anthropic", "faster_whisper", "PIL"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    log_path = config.resolve(config.log_file)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    file_handler = logging.handlers.TimedRotatingFileHandler(
        log_path, when="midnight", backupCount=1, encoding="utf-8"
    )
    file_handler.setFormatter(fmt)
    root.addHandler(file_handler)

    if console:
        stream = logging.StreamHandler()
        stream.setFormatter(fmt)
        root.addHandler(stream)

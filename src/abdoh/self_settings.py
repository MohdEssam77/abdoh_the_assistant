"""The settings Abdoh changes itself when you ask, and the phone's Settings (story 157).

"Talk a bit faster", "I speak Arabic too", "use Munsit for Arabic", "change your hotkey":
Claude writes `ACTION setting: <key> | <value>` (or `+20` / `-1` for "a bit more" or "less",
`+ar` / `-ar` to add or remove one of a list), from the laptop or the phone. Every setting in
config.yaml can be changed this way; the everyday ones (KNOBS) are also on the phone's Settings.
All go through `save_settings` (its checks, config.yaml) and Abdoh uses the change at once, or
after a restart, which it offers.

What Abdoh and Claude may do (TRUSTED: the permissions, the folders, running commands, your
instructions for Claude...) only changes towards more after you say yes to Abdoh's own question,
so something Claude read (a web page) can't make Abdoh trust itself more. Keys stay in .env and
aren't settings.
"""

import json
from dataclasses import dataclass, fields

from abdoh.claude.changing import changing
from abdoh.config import ClaudeConfig, Config
from abdoh_core.quiet import quiet_range


class SettingError(ValueError):
    """Not one of these settings, or not a value it can have; the message is for people."""


@dataclass(frozen=True)
class Knob:
    key: str  # in config.yaml; "claude.voice_reply_max_sentences" for the claude group's
    label: str  # as the window's row calls it
    section: str  # the window's card ("Voice", "Conversation"...)
    help: str
    kind: str  # "bool", "number", "choice" or "hours" ("23:00-07:30")
    choices: tuple[tuple[str, str], ...] = ()  # (value, what it's called)
    low: float = 0
    high: float = 0
    step: float = 1
    unit: str = ""
    page: str = "settings"  # the window's page the card is on
    restart: bool = False  # used once Abdoh restarts


def _voice_name(name: str) -> str:
    """ "en_GB-jenny_dioco-medium" -> "Jenny Dioco (British)", like the window says it."""
    if name.startswith("kokoro:"):
        who = name.split(":", 1)[1]
        accent = {"a": "American", "b": "British"}.get(who[:1], "")
        return f"{who[3:].replace('_', ' ').title()} ({accent}, Kokoro)"
    code, _, rest = name.partition("-")
    who = rest.rsplit("-", 1)[0]
    accent = {"en_US": "American", "en_GB": "British", "de_DE": "German"}.get(code, code)
    return f"{who.replace('_', ' ').title()} ({accent})"


def _voices():
    from abdoh.speech.piper_voice import ENGLISH_VOICES, GERMAN_VOICES

    english = tuple((v, _voice_name(v)) for v in ENGLISH_VOICES)
    german = tuple((v, _voice_name(v)) for v in GERMAN_VOICES)
    return english, german


_ENGLISH, _GERMAN = _voices()

MANY = 60  # more models than this don't go on the phone
QUIET_HELP = "Routine news waits until they're over. Urgent news still comes through."
KNOBS: tuple[Knob, ...] = (
    Knob("tts_rate", "Speed", "Voice", "How fast Abdoh talks.", "number", low=120, high=260,
         step=5, unit="words a minute"),
    Knob("piper_voice_en", "English voice", "Voice", "Abdoh's voice in English.", "choice",
         _ENGLISH),
    Knob("piper_voice_de", "German voice", "Voice", "Abdoh's voice in German.", "choice", _GERMAN),
    Knob("tts_engine", "Kind of voice", "Voice", "A natural voice, or the Windows one.", "choice",
         (("piper", "Natural voice"), ("windows", "Windows voice")), restart=True),
    Knob("confirm_actions", "When it does something for you", "Conversation",
         "After “open Spotify”: a short sound, or it says what it did.", "choice",
         (("sound", "A short sound"), ("words", "Say what it did"))),
    Knob("claude.voice_reply_max_sentences", "Longest spoken answer", "Conversation",
         "How many sentences an answer may have, at most.", "number", low=1, high=20,
         unit="sentences"),
    Knob("follow_up_seconds", "Keep listening after a reply", "Conversation",
         "How long Abdoh listens after answering, so you can go on without the wake word "
         "(0: not at all).", "number", low=0, high=30, unit="seconds"),
    Knob("claude.listen_after_question", "Answer questions right away", "Conversation",
         "When Abdoh asks you something, just answer.", "bool"),
    Knob("voice_interrupts", "Stop when I start talking", "Conversation",
         "Abdoh goes quiet as soon as it hears you.", "bool"),
    Knob("voice_interrupt_sensitivity", "How easily your voice stops Abdoh", "Conversation",
         "Higher reacts sooner; lower is for loud rooms.", "choice",
         (("low", "Low"), ("medium", "Medium"), ("high", "High"))),
    Knob("wake_during_calls", "Wake during calls", "Conversation",
         "Off: while you're in a call or meeting, “Hey Abdoh” does nothing. The hotkey still "
         "works.", "bool"),
    Knob("speak_during_calls", "Speak up during calls", "Conversation",
         "Off: in a call or meeting, news, reminders and finished work wait in the chat until "
         "it's over.", "bool"),
    Knob("watching_in_calls", "Watching the screen during calls", "Conversation",
         "In a call, while it watches or controls your screen: with or without the wake word.",
         "choice",
         (("listen", "Listen as usual"), ("warn", "Tell the AI"),
          ("stop", "Wait for the wake word"))),
    Knob("side_talk", "When you talk to someone else", "Conversation",
         "While it listens without the wake word: how sure it must be that you're talking to it.",
         "choice",
         (("smart", "Decide from what we're doing"), ("strict", "Only when it's clearly for it"),
          ("all", "Everything is for it"))),
    Knob("show_not_for_me", "Show what wasn't for Abdoh", "Conversation",
         "What it heard and left alone stays in the chat faintly, with “It was for you”.",
         "bool"),
    Knob("wake_word_interrupts", "Interrupt with the wake word", "Conversation",
         "Say “Hey Abdoh” while it talks to stop it.", "bool"),
    Knob("wake_media_action", "Music and videos on wake", "Conversation",
         "What they do when Abdoh wakes: go on, get quieter, or pause until it's done.", "choice",
         (("pause", "Pause playback"), ("duck", "Lower volume"), ("nothing", "Keep as is"))),
    Knob("wake_call_action", "Live calls on wake", "Conversation",
         "When Abdoh wakes during a live call (calls are never paused): leave it as is or lower "
         "its volume.", "choice",
         (("duck", "Lower volume"), ("nothing", "Keep as is"))),
    Knob("duck_others", "Lower other sounds while I talk to Abdoh", "Conversation",
         "Music and videos go quieter while Abdoh listens and answers.", "bool"),
    Knob("duck_percent", "How low other sounds go", "Conversation",
         "Their share of their volume while Abdoh listens.", "number", low=0, high=90, step=5,
         unit="%"),
    Knob("lesson_listen_seconds", "Keep listening in a lesson", "Conversation",
         "In a lesson, how long Abdoh listens without the wake word (0: always the wake word).",
         "number", low=0, high=3600, step=30, unit="seconds"),
    Knob("watch_seconds", "Watching your screen", "Conversation",
         "While it watches your screen, how often it looks at most.", "number", low=2, high=60,
         unit="seconds"),
    Knob("watch_live", "Watch live", "Conversation",
         "While it watches your screen, look as soon as what you did settles (off: at most every "
         "few seconds).", "bool"),
    Knob("draw_on_screen", "Draw on your screen", "Conversation",
         "When it looks at your screen, point, circle and draw arrows on it to show you things.",
         "bool"),
    Knob("ink_color", "Ink colour", "Conversation", "The colour of what it draws on your screen.",
         "choice", (("cyan", "Cyan"), ("violet", "Violet"), ("green", "Green"),
                    ("amber", "Amber"), ("pink", "Pink"), ("white", "White"))),
    Knob("ink_seconds", "How long marks stay", "Conversation",
         "How long what it draws on your screen stays before it fades.", "number", low=3,
         high=120, step=1, unit="seconds"),
    Knob("claude.allow_browser", "Abdoh's private browser", "Permissions",
         "Let Abdoh read sites you signed into inside Abdoh's private browser.", "bool",
         page="permissions"),
    Knob("routines_to_phone", "Routine alerts on phone", "Phone",
         "Send routine alerts to your paired phone when you are away from the laptop.", "bool"),
    Knob("wake_word_threshold", "Sensitivity", "Wake word and hotkey",
         "How sure Abdoh must be it heard its name: lower reacts more easily, higher wakes up "
         "by mistake less.", "number", low=0.3, high=0.8, step=0.05),
    Knob("max_record_seconds", "Longest request", "Wake word and hotkey",
         "How long one request may be.", "number", low=3, high=60, unit="seconds"),
    Knob("memory", "Remember things about me", "Memory", "Abdoh remembers what you tell it.",
         "bool", page="memory"),
    Knob("keep_conversations", "Keep conversations", "Memory",
         "Abdoh keeps your conversations, to look back at them.", "bool", page="memory"),
    Knob("conversation_days", "How long conversations are kept", "Memory",
         "Word for word; each day's summary is kept longer.", "number", low=1,
         high=30, unit="days", page="memory"),
    Knob("day_summaries", "A summary of each day", "Memory",
         "When a day is over, the AI sums it up, so Abdoh remembers it much longer.", "bool",
         page="memory"),
    Knob("summary_days", "How long the summaries are kept", "Memory", "", "number", low=30,
         high=3650, step=5, unit="days", page="memory"),
    Knob("think_ahead", "Bring up what's ahead", "Memory",
         "Abdoh knows your coming events, reminders and dates, and mentions them when it "
         "matters.", "bool", page="memory"),
    Knob("reminded_by_itself", "Think of earlier talks", "Memory",
         "When what you say was talked about before, Abdoh knows it at once.", "bool",
         page="memory"),
    Knob("learn_from_days", "Learn about me by itself", "Memory",
         "When a day is over, Abdoh keeps what it learned about you.", "bool", page="memory"),
    Knob("browser_without_asking", "Don't ask when I say so", "General",
         "“Post it, no need to ask me”: Abdoh's browser does that without your OK. Off: it "
         "always asks.", "bool"),
    Knob("browser_hand_over", "Open a site that needs me", "General",
         "When a CAPTCHA or a sign-in stops a task in Abdoh's browser, it opens there for you, "
         "and Abdoh goes on by itself afterwards.", "bool"),
    Knob("check_updates", "Updates", "General", "Look for a new version once a day.", "bool"),
    Knob("dates_with_ai", "AI reads unclear dates", "General",
         "When a date field can't read what you typed, Enter asks the AI what you mean.", "bool"),
    Knob("theme", "Appearance", "General", "Abdoh's app theme: light, dark, or the same as "
         "Windows.", "choice",
         (("system", "Same as Windows"), ("light", "Light"), ("dark", "Dark"))),
    Knob("claude.fallback", "Switch AI automatically on limits", "General",
         "When one AI account hits its limit, continue with the next connected AI.", "bool"),
    Knob("use_gpu", "Use graphics card for speech", "General",
         "Run local speech recognition on your NVIDIA GPU when available.", "bool", restart=True),
    Knob("quiet_hours_on", "Quiet hours", "General", QUIET_HELP, "bool"),
    Knob("quiet_hours", "Quiet hours", "General", QUIET_HELP, "hours"),
    Knob("reminders_to_phone", "Reminders on my phone too", "General",
         "Send laptop reminders and timers to your paired phone too.", "bool"),
    Knob("calendar_heads_up_minutes", "Tell me before events", "General",
         "Minutes before a calendar event to speak up (0: off).", "number", low=0, high=120,
         step=5, unit="minutes"),
    Knob("morning_brief_spoken", "Speak the morning brief automatically", "General",
         "Read out your daily brief at your morning brief time.", "bool"),
)  # fmt: skip
_BY_KEY = {k.key: k for k in KNOBS}
# Not for changing: bookkeeping.
_FIXED = {"config_version", "setup_done"}
# What Abdoh and Claude may do: more of it only after a yes to Abdoh (see needs_yes).
TRUSTED = {
    "allow_run", "allow_power", "phone", "phone_control", "phone_port", "log_file",
    "mail_send_without_asking", "browser_without_asking", "wake_word_model", "claude.backend",
    "claude.code_path", "claude.allow_web", "claude.allow_files", "claude.allow_browser",
    "claude.allow_screen", "claude.allow_control", "claude.allow_self_edit",
    "claude.allow_logs", "claude.allow_pages", "claude.actions", "claude.folders",
    "claude.instructions", "claude.connectors",
}  # fmt: skip
# Where the window shows the others: (its page, its card).
_PLACES = {
    "languages": ("settings", "Speech recognition"),
    "arabic_speech": ("settings", "Speech recognition"),
    "speech_engine": ("settings", "Speech recognition"),
    "speech_model": ("settings", "Advanced"),
    "whisper_model": ("settings", "Speech recognition"),
    "use_gpu": ("settings", "Speech recognition"),
    "keep_unclear_clips": ("settings", "Speech recognition"),
    "piper_voice_ar": ("settings", "Voice"),
    "tts_voice": ("settings", "Voice"),
    "mic_device": ("settings", "Microphone"),
    "wake_words": ("settings", "Wake word and hotkey"),
    "wake_word_aliases": ("settings", "Wake word and hotkey"),
    "wake_word_model": ("settings", "Wake word and hotkey"),
    "wake_word_voice_threshold": ("settings", "Wake word and hotkey"),
    "hotkey": ("settings", "Wake word and hotkey"),
    "silence_seconds": ("settings", "Conversation"),
    "match_threshold": ("settings", "Conversation"),
    "watch_minutes": ("settings", "Conversation"),
    "phone": ("settings", "Phone"),
    "phone_port": ("settings", "Phone"),
    "phone_control": ("permissions", ""),
    "reminders_to_phone": ("settings", "Phone"),
    "calendar_heads_up_minutes": ("settings", "Email and calendar"),
    "morning_brief": ("settings", "Email and calendar"),
    "morning_brief_spoken": ("settings", "Email and calendar"),
    "mail_send_without_asking": ("settings", "Email and calendar"),
    "log_file": ("settings", "Advanced"),
    "claude.backend": ("settings", "AI"),
    "claude.order": ("settings", "AI"),
    "claude.code_model": ("settings", "AI"),
    "claude.model": ("settings", "AI"),
    "claude.chatgpt_model": ("settings", "AI"),
    "claude.gemini_model": ("settings", "AI"),
    "claude.gemini_key_model": ("settings", "AI"),
    "claude.openrouter_model": ("settings", "AI"),
    "claude.openrouter_image_model": ("settings", "AI"),
    "claude.effort": ("settings", "AI"),
    "claude.api_effort": ("settings", "AI"),
    "claude.chatgpt_effort": ("settings", "AI"),
    "claude.gemini_effort": ("settings", "AI"),
    "claude.gemini_key_effort": ("settings", "AI"),
    "claude.openrouter_effort": ("settings", "AI"),
    "claude.fallback": ("settings", "AI"),
    "claude.background_after_seconds": ("settings", "Advanced"),
    "claude.background_minutes": ("settings", "Advanced"),
    "claude.followup_seconds": ("settings", "Conversation"),
    "claude.max_tokens": ("settings", "Advanced"),
    "claude.timeout_seconds": ("settings", "Advanced"),
    "claude.code_path": ("settings", "AI"),
}
SECTIONS = ("Voice", "Conversation", "Wake word and hotkey", "Memory", "General")
_ON = {"on", "true", "yes", "1", "enable", "enabled"}
_OFF = {"off", "false", "no", "0", "disable", "disabled"}


def find(key: str) -> Knob:
    """The setting called `key` ("tts_rate", "claude.instructions"). Raises SettingError."""
    key = str(key or "").strip()
    knob = _BY_KEY.get(key) or _OTHERS.get(key)
    if knob is None:
        raise SettingError(f"I have no setting called {key or 'that'} (keys stay in Settings).")
    return knob


def _other(key: str, default) -> Knob:
    """A setting that isn't one of the everyday KNOBS, described from its default and the
    checks save_settings makes."""
    from abdoh import settings

    label = settings._label(key)
    page, section = _PLACES.get(key, ("permissions" if key in TRUSTED else "settings", ""))
    restart = key in settings.RESTART_KEYS
    if isinstance(default, bool):
        kind, choices, low, high = "bool", (), 0, 0
    elif isinstance(default, int | float):
        low, high = settings._RANGES.get(key, (0, 1_000_000))
        kind, choices = "number", ()
    elif isinstance(default, list):
        options = settings._LIST_CHOICES.get(key, ())
        kind, choices, low, high = "list", tuple((v, v) for v in options), 0, 0
    else:
        options = settings._CHOICES.get(key, ())
        kind, low, high = ("choice" if options else "text"), 0, 0
        choices = tuple((v, v or "recommended") for v in options)
    step = 0 if kind == "number" and isinstance(default, float) else 1
    return Knob(key, label, section, "", kind, choices, low, high, step, page=page,
                restart=restart)  # fmt: skip


def _all_others() -> dict[str, Knob]:
    defaults, claude = Config(), ClaudeConfig()
    from abdoh.settings import _NOT_SETTINGS

    out = {}
    for f in fields(Config):
        if f.name not in _NOT_SETTINGS and f.name not in _FIXED and f.name not in _BY_KEY:
            out[f.name] = _other(f.name, getattr(defaults, f.name))
    for f in fields(ClaudeConfig):
        key = f"claude.{f.name}"
        if key not in _BY_KEY:
            out[key] = _other(key, getattr(claude, f.name))
    return out


_OTHERS = _all_others()


def needs_yes(knob: Knob, value, cfg: Config) -> bool:
    """Would this let Abdoh or Claude do more? Then Abdoh asks you first (turning something
    off, or taking something away, doesn't need it)."""
    if knob.key not in TRUSTED:
        return False
    if knob.kind == "bool" and value is False:
        return False
    old = current(knob, cfg)
    if knob.key == "claude.folders":
        # Empty claude.folders means home-folder access; setting ["C:/"] can widen beyond home,
        # and clearing a non-empty restriction opens full home-folder access. Only narrowing to a
        # non-empty subset of already-allowed folders skips confirmation.
        if not old:
            return bool(value)
        if not value:
            return True
        return not (set(value) <= set(old))
    if knob.kind == "list" and isinstance(old, list) and set(value) <= set(old):
        return False
    return value != old


def current(knob: Knob, cfg: Config):
    group, _, name = knob.key.rpartition(".")
    return getattr(cfg.claude if group == "claude" else cfg, name)


def value_of(knob: Knob, raw, cfg: Config):
    """What `raw` means for this setting (on/off, a number or "+20", a choice by its value or
    its name), checked. Raises SettingError."""
    if knob.kind == "bool":
        if isinstance(raw, bool):
            return raw
        text = str(raw).strip().lower()
        if text in _ON:
            return True
        if text in _OFF:
            return False
        raise SettingError(f"{knob.label} is on or off.")
    if knob.kind == "number":
        text = str(raw).strip().lower().removesuffix(knob.unit.lower()).strip()
        try:
            number = float(text)
        except ValueError:
            raise SettingError(f"{knob.label} must be a number.") from None
        if text.startswith(("+", "-")) and not isinstance(raw, int | float):
            number += float(current(knob, cfg))  # "+20": 20 more than now
        number = round(number / knob.step) * knob.step if knob.step else number
        if not knob.low <= number <= knob.high:
            unit = f" {knob.unit}" if knob.unit else ""
            low, high = _num(knob.low), _num(knob.high)
            raise SettingError(f"{knob.label} goes from {low} to {high}{unit}.")
        default = current(knob, Config())
        whole = isinstance(default, int) and not isinstance(default, bool)
        return int(round(number)) if whole else round(number, 2)
    if knob.kind == "hours":
        if str(raw).strip().lower() in _OFF | {"none", ""}:
            return ""
        try:
            return quiet_range(str(raw).strip().strip("\"'"))
        except ValueError as e:
            raise SettingError(f"{knob.label} {e}") from None
    if knob.kind == "text":
        text = str(raw).strip()
        if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
            text = text[1:-1]  # "ctrl+alt+a" in quotes
        return "" if text.lower() in ("none", "nothing", "empty", "off") else text
    if knob.kind == "list":
        return _list_value(knob, raw, cfg)
    wanted = str(raw).strip().lower()
    for value, name in knob.choices:
        if wanted in (value.lower(), name.lower()):
            return value
    names = ", ".join(name for _, name in knob.choices)
    raise SettingError(f"{knob.label} can be: {names}.")


def _list_value(knob: Knob, raw, cfg: Config) -> list[str]:
    """["en", "ar"], or "en, ar", or "+ar" / "-de" to add to or take from what's there."""
    if isinstance(raw, list):
        items = [str(v) for v in raw]
    else:
        text = str(raw).strip()
        if text.startswith("["):
            try:
                items = [str(v) for v in json.loads(text)]
            except (ValueError, TypeError):
                raise SettingError(f'{knob.label}: write a list like ["a", "b"].') from None
        elif text[:1] in "+-":
            items = list(current(knob, cfg))
            for part in text.replace(",", " ").split():
                sign, item = part[:1], part[1:].strip()
                if sign == "+" and item and item not in items:
                    items.append(item)
                elif sign == "-" and item in items:
                    items.remove(item)
        else:
            items = [v.strip() for v in text.split(",")]
    items = [v.strip() for v in items if v.strip()]
    if knob.key == "languages":
        items = [v.lower() for v in items]
    allowed = {value for value, _ in knob.choices}
    bad = [v for v in items if allowed and v not in allowed]
    if bad:
        raise SettingError(f"{knob.label} can have: {', '.join(sorted(allowed))}.")
    return list(dict.fromkeys(items))


def parse(arg: str, cfg: Config) -> tuple[Knob, object]:
    """Claude's `ACTION setting: <key> | <value>`."""
    key, _, raw = str(arg or "").partition("|")
    knob = find(key)
    if not raw.strip():
        raise SettingError(f"What should {knob.label.lower()} be?")
    return knob, value_of(knob, raw.strip(), cfg)


def changes(knob: Knob, value) -> dict:
    """For save_settings: {"tts_rate": 200} or {"claude": {"listen_after_question": True}}."""
    if knob.kind == "hours":  # saying the times switches them on; "off" keeps the times
        return {knob.key: value, f"{knob.key}_on": True} if value else {f"{knob.key}_on": False}
    group, _, name = knob.key.rpartition(".")
    return {"claude": {name: value}} if group == "claude" else {name: value}


def shown(knob: Knob, value) -> str:
    """ "Speed: 200 words a minute", "Stop when I start talking: on"."""
    if knob.kind == "bool":
        text = "on" if value else "off"
    elif knob.kind == "list":
        text = ", ".join(value) if value else "none"
    elif knob.kind == "hours":
        text = value.replace("-", " to ") if value else "off"
    elif knob.kind == "text":
        text = value if value else "none"
    elif knob.kind == "choice":
        text = dict(knob.choices).get(value, str(value))
    else:
        text = f"{_num(value)} {knob.unit}".strip() if knob.unit != "%" else f"{_num(value)}%"
    return f"{knob.label}: {text}"


def describe_arg(arg: str) -> str:
    """A step's words for `ACTION setting: <key> | <value>` (without the settings at hand)."""
    key, _, raw = str(arg or "").partition("|")
    knob = _BY_KEY.get(key.strip()) or _OTHERS.get(key.strip())
    return f"Setting: {knob.label} → {raw.strip()}" if knob else f"Setting: {arg}"


def view(cfg: Config) -> list[dict]:
    """The phone's Settings: each section and its settings, with what they are now."""
    out = []
    for section in SECTIONS:
        # one row for a time range and its switch
        both = {f"{k.key}_on" for k in KNOBS if k.kind == "hours"}
        knobs = [k for k in KNOBS if k.section == section and k.key not in both]
        out.append({
            "title": section,
            "settings": [{
                "key": k.key, "label": k.label, "help": k.help, "kind": k.kind,
                "value": current(k, cfg), "choices": [list(c) for c in k.choices],
                "low": k.low, "high": k.high, "step": k.step, "unit": k.unit,
                "restart": k.restart,
                **({"on": getattr(cfg, f"{k.key}_on")} if k.kind == "hours" else {}),
            } for k in knobs],
        })  # fmt: skip
    return out


def ai_section(cfg: Config, account: str, models: list[dict]) -> dict | None:
    """The phone's "AI" card: the model and the effort of the account that answers, with what
    `models` (abdoh.claude.setup.account_models) says it has."""
    from abdoh.claude import effort
    from abdoh_core.ai.agents.models import effort_of

    if account not in effort.SETTINGS or not models:
        return None
    which, how = effort.MODELS[account], effort.SETTINGS[account]
    saved = getattr(cfg.claude, which)
    now = next((m for m in models if saved == m["id"] or saved in m.get("ids", ())), None)
    if now is None and not saved and account == "chatgpt":
        now = models[0]  # Automatic: its first
    rows = []

    def choice(key: str, label: str, help: str, value: str, choices: list) -> None:
        rows.append({"key": f"claude.{key}", "label": label, "help": help, "kind": "choice",
                     "value": value, "choices": choices, "low": 0, "high": 0, "step": 1,
                     "unit": "", "restart": False})  # fmt: skip

    if len(models) <= MANY:  # OpenRouter's hundreds are picked on the computer
        listed = [[m["id"], m["name"]] for m in models]
        if not any(value == "" for value, _ in listed) and account in ("chatgpt", "gemini"):
            listed.insert(0, ["", "Automatic"])
        value = now["id"] if now is not None and saved else saved
        if not any(value == v for v, _ in listed):
            listed.append([value, value])
        choice(which, "Model", "A faster one starts talking sooner.", value, listed)
    efforts = (now or {}).get("efforts") or []
    if efforts:
        chosen = getattr(cfg.claude, how)
        value = effort.nearest(chosen, efforts) or ("" if chosen else effort_of(models, saved))
        own = "As my Claude account" if account == "api" else "The model's own"
        choice(how, "Effort", "Lower answers sooner and uses less.", value,
               [["", own], *([e, effort.NAMES[e]] for e in efforts)])  # fmt: skip
    return {"title": "AI", "settings": rows} if rows else None


def for_claude(cfg: Config | None = None) -> str:
    """The lines that tell Claude what it may change: the everyday ones, then every
    other one with what it is now."""
    cfg = cfg or Config()
    lines = ["(Numeric settings also accept +N / -N for more or less.)"]
    for k in KNOBS:
        if k.kind == "bool":
            what = "on|off"
        elif k.kind == "number":
            unit = f" {k.unit}" if k.unit else ""
            what = f"{_num(k.low)}..{_num(k.high)}{unit}"
        elif k.kind == "hours":
            what = "HH:MM-HH:MM, 24 hours (switches them on too)"
        else:
            what = "|".join(value for value, _ in k.choices[:12])
        lines.append(f"{k.key}: {k.label}: {what}")
    lines.append("Other settings (* ask user first):")
    for k in _OTHERS.values():
        now = current(k, cfg)
        if k.key.endswith("_effort"):  # the other accounts' own: one line for all, below
            continue
        if k.kind == "number":
            what = f"{_num(k.low)}..{_num(k.high)}"
        elif k.kind == "choice":
            what = "|".join(value or '""' for value, _ in k.choices[:12])
        elif k.kind == "list":
            what = "list" + (f" of {'|'.join(v for v, _ in k.choices)}" if k.choices else "")
        else:
            what = k.kind if k.kind == "bool" else "text"
        mark = "*" if k.key in TRUSTED else ""
        after = ", after a restart" if k.restart else ""
        shown_now = json.dumps(now, ensure_ascii=False) if not isinstance(now, bool) else now
        if k.key == "claude.instructions" and len(str(now)) > 80:
            shown_now = json.dumps(str(now)[:80] + "...", ensure_ascii=False)
        value = changing("Your settings now", f"; now {shown_now}", instead="",
                         apart=f"{k.key}: {shown_now}")  # fmt: skip
        lines.append(f"{k.key}{mark}: {what}{after}{value}")
    more = [k.key for k in _OTHERS.values() if k.key.endswith("_effort")]
    lines.append(f"{', '.join(more)}: the same for the other AI accounts, or none|minimal")
    return "\n".join(lines)


def _num(value) -> str:
    return f"{value:g}" if isinstance(value, float) else str(value)

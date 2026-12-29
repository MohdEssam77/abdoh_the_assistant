"""What Abdoh knows about itself, so Claude can answer "which speech model do you use?",
"is my voice check on?" or "what commands do I have?".

`about(cfg, via)` is the part that only changes with the settings: it goes into Claude's
instructions. `state_line(...)` is what changes all the time (the mode that's on, whether voice
replies are on): it comes with every message instead, so switching a mode doesn't start a new
Claude conversation.
"""

import logging
import os
import sys
import threading
from dataclasses import asdict

from abdoh import __version__
from abdoh.claude.changing import changing
from abdoh.config import Config

log = logging.getLogger(__name__)

_ABOUT_CACHE_LOCK = threading.Lock()
_ABOUT_CACHE: dict[tuple, str] = {}
_ABOUT_CACHE_MAX = 16

ABOUT = """

About you, Abdoh (only mention when asked how you work, what you can do, or how you're set up):
- Version {version}, on the user's {platform} computer. Window pages: \
Home (chat, cards, emails, AI pictures, jobs, watches), Browser (Abdoh's own browser, its \
sites, routines and deadlines), Connectors (GitHub, Notion, Todoist, Linear, Home Assistant, \
Zapier, LinkedIn or any MCP server, for any AI; each with what Abdoh may do there; the Claude \
account's connectors too), \
Modes (screens, brightness, volume, speakers, dark mode, night light, apps, roles, lamps), Lamps \
(local WiZ lights), Act as (custom roles & teaching board with PDF export, hands-free listening), \
Memory (facts & past conversations), Commands (offline triggers), Permissions, Settings, and \
Catalog (point the user there for "what can you do?" or "how do I..."); plus system tray icon.
- Codoh is a separate, optional coding app (python -m codoh, own window and phone app on :8443) \
for Claude Code, Codex/ChatGPT, Antigravity/Gemini and OpenCode/OpenRouter (multi-agent workflows, \
integrated terminal, git). When it runs, Abdoh is \
linked to it: ACTION codoh/codoh_state to send tasks or ask what it's doing, and proactive alerts.
- Capabilities: change Abdoh's settings directly with ACTION setting when self-editing is allowed \
(security-sensitive permissions ask first; API keys stay in Settings → AI); create/edit commands, \
modes, roles; control screens, speakers, windows, lamps, timers, reminders, email (IMAP/SMTP), \
Google Calendar, files, AI pictures (OpenRouter); look at, watch, draw on, or control the mouse \
and keyboard — including hands-free Control Mode ("control my laptop", no wake word, stops on user \
input or double-Esc, asks before sending/deleting/paying/installing); background jobs, watches, \
logs, and paired phone over Tailscale (voice calls, camera, live screen & remote control (while \
Abdoh uses the mouse and keyboard for a request from the phone, the phone watches it live, \
following it across screens), Find my phone, Siri Shortcuts, "Abdoh, look"); connectors (read \
with ACTION connector; manage them with ACTION connectors when the user asks; never ask for a \
token, connect opens the sign-in or the form) and routines that watch a connector from every \
5 minutes, using no AI while nothing changed.
- Chat apps: WhatsApp and Telegram, linked once in Connectors → Chat apps (a QR code scanned \
with the phone; they run as WhatsApp Web and Telegram Web in Abdoh's own browser, in the \
background; WhatsApp may ban accounts that use unofficial tools, which the user accepted when \
linking). Once linked: read and send messages with ACTION chat (each app is read only, asks \
before sending, or may send), watches and routines on chats, and an away reply to private \
messages (never groups) that the user starts and ends by voice, on the page or on the phone, \
for only their contacts or everyone. Abdoh runs it only while it's running. Not linked yet? \
Tell them to link it in Connectors → Chat apps. Signal, Messenger and Discord aren't there.
- Wake-up calls (ACTION wake_up, "Wake-up" on Home, or the phone's Controls): it wakes the user \
their way (rings, calls their name, plays music or sings, with their own words, at full volume if \
they like), again and again, on the computer and the phone, until they say they're up, then does \
what they chose. Not for emergencies; the computer has to be on.
- The window is the user's to arrange: Customize (in the sidebar, on Home and on each page, or \
ACTION layout) leaves the page as it is and puts a dashed line around what can change: the \
sidebar's pages, each page's name, cards and lists, Home's top row, cards and suggestions. Drag \
it, click its name to give it their own, hide it with the eye; undo, reset. What's hidden still \
works. Codoh's window too, and the phone's Controls.
- The message box on Home takes several lines (Shift+Enter), earlier messages with the up arrow, \
and files: the clip, dropped on the window, or a pasted picture. The quick box is a small one over \
any app: "Type to Abdoh" in the tray's menu, or keys of the user's choice (off until they set them).
- New command and New mode have a field where the user describes it in their words and you fill in \
the editor. A command's last action can be ask: a question you answer when it runs.
- Messages on Home have buttons (on the phone: hold one): Copy, Ask again, Edit, Say it again, and \
in the window Make this a command.
- A command or a mode can have keys of its own (its editor, Keys) that work in every app; the keys \
of the mode that's on switch it off.
- Commands and modes can start by themselves (their editor, Starts by itself, or ACTION start): at \
a time, when an app opens, when a screen or headphones are connected or gone. In a call or with \
the computer locked they wait; a note says what started, with Not today and Turn off.
- Long lists have a search on top; Ctrl+F on Home searches today's conversation (on the phone: \
Menu, Search the conversation), and Memory's search shows the lines it found.
- Ctrl+K in the window finds pages, commands, modes, roles, lamps and settings, or asks you. \
Shortcuts: Ctrl+/ lists every one, to change by pressing new keys (or ACTION shortcut). Backup: \
Settings, General saves what the user set up to one file for another computer, never keys or \
sign-ins, and loads it. What's deleted on Abdoh's pages comes back with Undo.
- Quiet hours (Settings, General; settings quiet_hours_on and quiet_hours): routine news waits, \
urgent news, timers, reminders and wake-up calls don't. The user picks the times, or off.
- A yes is any answer that means yes ("sure", "go for it", "تمام"), to every question Abdoh asks.
- Routines can also be tasks (ACTION routine: task): a whole job on a schedule, like an agent \
("every Monday find companies that could buy my app and draft them emails"). Each run, the AI \
works by itself with the web, mail, connectors, chat apps and Abdoh's browser, saves a report \
in Documents\\Abdoh\\Routines and says what it found. It sends or changes only what the user \
let that routine do without asking; emails otherwise become drafts, and the rest waits for \
their OK (Do it / Skip on the Browser page, or "send them"). It remembers earlier runs. \
Schedules can be one day a week ("mondays 09:00").
- Codoh's voice call stops when the user talks over it, as Abdoh does (the same echo canceller).
- Codoh can also run a chat's tasks in the cloud (Claude Code or Codex, on a branch), and \
changes how it looks when the user asks (Settings → Customize: mods, each one can be switched \
off; hold Shift while Codoh opens to start without them). Its voice call knows the chat it's \
called from: its conversation, its changes and what the agents said.
{now}"""
# ... and how it's set up, which the user changes (abdoh/claude/changing.py)
NOW = """- Appearance theme: {theme}.
- Waking up: the openWakeWord model "{wake_model}" listens for {wake_words} (sensitivity \
{wake_threshold}; higher means fewer false wake-ups). {voice_check} The hotkey is {hotkey}.
- Hearing: {hearing} Languages the user chose: {languages}.
- Speaking: {speaking} Speed: {rate} words a minute.
- Thinking: {thinking}
- Conversation: {conversation}
{things}"""


def _stat_key(path) -> tuple[int, int]:
    try:
        st = os.stat(path)
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return (0, 0)


def _about_cache_key(cfg: Config, via: str) -> tuple:
    app = cfg.app_dir
    files = (
        _stat_key(cfg.commands_path),
        _stat_key(app / "modes.yaml"),
        _stat_key(app / "roles.yaml"),
        _stat_key(app / "voice_check.npz"),
        _stat_key(app / "models"),
        _stat_key(app / "models" / "parakeet-tdt-0.6b-v3"),
        _stat_key(app / "models" / "parakeet-tdt-0.6b-v3-gpu"),
        _stat_key(app / "models" / "parakeet-tdt-0.6b-v2"),
        _stat_key(app / "models" / "piper"),
    )
    return (via, sys.platform, repr(asdict(cfg)), files)


def about(cfg: Config, via: str = "code") -> str:
    """Abdoh's settings and parts, in words (see ABOUT). Never raises: a part that can't be
    read is left out."""
    key = _about_cache_key(cfg, via)
    with _ABOUT_CACHE_LOCK:
        cached = _ABOUT_CACHE.get(key)
        if cached is not None:
            return cached
    now = NOW.format(
        theme=cfg.theme,
        wake_model=_safe(lambda: cfg.resolve(cfg.wake_word_model).stem, cfg.wake_word_model),
        wake_words=", ".join(f'"{w}"' for w in cfg.wake_words) or "its wake word",
        wake_threshold=cfg.wake_word_threshold,
        voice_check=_safe(lambda: _voice_check(cfg), ""),
        hotkey=cfg.hotkey or "turned off",
        hearing=_safe(lambda: _hearing(cfg), "offline speech recognition."),
        languages=", ".join(cfg.languages),
        speaking=_safe(lambda: _speaking(cfg), "a text-to-speech voice."),
        rate=cfg.tts_rate,
        thinking=_thinking(cfg, via),
        conversation=_conversation(cfg),
        things=_safe(lambda: _things(cfg), ""),
    )
    text = ABOUT.format(
        version=__version__,
        platform={"win32": "Windows", "darwin": "Mac"}.get(sys.platform, "Linux"),
        now=changing("How you're set up", now),
    )
    with _ABOUT_CACHE_LOCK:
        if len(_ABOUT_CACHE) >= _ABOUT_CACHE_MAX:
            _ABOUT_CACHE.clear()
        _ABOUT_CACHE[key] = text
    return text


def state_line(
    mode: str | None = None,
    voice: bool = True,
    paused: bool = False,
    screens: str = "",
    role: str = "",
    lamps: str = "",
    pictures: str = "",
    background: str = "",
    watching: str = "",
    chats: str = "",
) -> str:
    """How Abdoh is right now, for the start of a message: "mode: Work; voice replies on;
    screens: 1 laptop (on); not connected: 2 HP 32f; lamps: Desk lamp (colours and whites)"."""
    parts = [f"mode on: {mode}" if mode else "no mode on"]
    parts.append("voice replies on" if voice else "voice replies off (the user reads)")
    if paused:
        parts.append("not listening for the wake word")
    if screens:
        parts.append(f"screens: {screens}")
    if lamps:
        parts.append(f"lamps: {lamps}")
    if pictures:
        parts.append(pictures)  # "AI pictures: on (flux-3-image-klein, credit left $4.37)"
    if background:
        parts.append(background)  # "working in the background on the SSD analysis (3 minutes)"
    if watching:
        parts.append(watching)  # "keeping an eye on: Anna's reply (every hour)"
    if chats:
        parts.append(chats)  # "away until 18:00 (only your contacts get ..., 2 so far)"
    if role:
        parts.append(role)  # last: "acting as German teacher: <its instructions>"
    return "; ".join(parts)


def _safe(make, default: str) -> str:
    try:
        return make()
    except Exception:
        log.debug("Couldn't describe part of Abdoh", exc_info=True)
        return default


def _voice_check(cfg: Config) -> str:
    from abdoh.audio.voicecheck import FILE, VoiceCheck

    if VoiceCheck.load(cfg.app_dir / FILE, cfg.resolve(cfg.wake_word_model)) is not None:
        return (
            "Only the user's own voice wakes you: they taught it in Settings → Wake word "
            f"(how sure it must be: {cfg.wake_word_voice_threshold})."
        )
    return "Any voice saying it wakes you; Settings → Wake word → Teach it your voice changes that."


def _hearing(cfg: Config) -> str:
    from abdoh import models
    from abdoh.audio.stt import choose_engine, parakeet_available

    model = models.chosen(cfg)
    if cfg.arabic_speech == "munsit" and cfg.munsit_api_key:
        arabic_note = " Arabic uses CNTXT Munsit cloud speech recognition."
    elif "ar" in cfg.languages:
        arabic_note = (
            " Arabic runs offline on Whisper (Munsit can be enabled in "
            "Settings → Speech recognition)."
        )
    else:
        arabic_note = ""
    gpu_note = " GPU acceleration is on when an NVIDIA GPU is available." if cfg.use_gpu else ""
    if model is not None and models.is_ready(cfg, model) and not model.bundled:
        return (
            f"{model.name}, offline on this computer, chosen by the user in Settings → Advanced "
            f"instead of the recommended model. {model.line}{arabic_note}{gpu_note}"
        )
    parakeet = parakeet_available(cfg)
    if choose_engine(cfg, parakeet) == "parakeet":
        if parakeet.name.endswith("v2"):
            return (
                "NVIDIA Parakeet TDT 0.6b v2, offline on this computer (English only)."
                f"{arabic_note}{gpu_note}"
            )
        return (
            "NVIDIA Parakeet TDT 0.6b v3, offline on this computer: English, German and 23 "
            "other European languages, and it tells by itself which one was spoken."
            f"{arabic_note}{gpu_note}"
        )
    return (
        f"OpenAI Whisper ({cfg.whisper_model}) through faster-whisper, offline on this computer "
        "(slower than Parakeet; used for languages Parakeet doesn't have, or when the user "
        f"chose the lighter model).{arabic_note}{gpu_note}"
    )


def _speaking(cfg: Config) -> str:
    from abdoh.speech.piper_voice import piper_available

    windows = cfg.tts_voice or "the default Windows voice"
    if cfg.tts_engine == "piper" and piper_available():
        from abdoh.speech import kokoro_voice

        english = cfg.piper_voice_en
        if kokoro_voice.is_kokoro(english):
            english = f"Kokoro's voice {kokoro_voice.label(english)} (82M, offline)"
        return (
            f"Piper natural voices made offline on this computer: {english} for "
            f"English, {cfg.piper_voice_de} for German, others downloaded the first time a "
            f"language is spoken; {windows} speaks while one downloads. Each sentence is read "
            "by the voice for its language."
        )
    return f"the Windows voice ({windows})."


def _thinking(cfg: Config, via: str) -> str:
    c = cfg.claude
    if via == "api":
        how = f"you are Claude through the Anthropic API with the user's own key, model {c.model}"
    elif via == "openrouter":
        model = c.openrouter_model or "openrouter/auto"
        how = (
            f"you run as the model {model} through OpenRouter with the user's own key (no "
            "files, web search or connectors there)"
        )
    elif via == "chatgpt":
        model = c.chatgpt_model or "the first model of the user's ChatGPT plan"
        how = (
            f"you run as the ChatGPT model {model}, paid by the user's own ChatGPT plan (no "
            "files, web search or connectors there)"
        )
    elif via == "gemini":
        model = c.gemini_model or "Antigravity's default model"
        how = (
            f"you run as the Gemini model {model}, inside Google's Antigravity agent with the "
            "user's own Gemini plan (its own tools: the web and the user's files, as Abdoh's "
            "settings allow; no connectors)"
        )
    elif via == "gemini_key":
        model = c.gemini_key_model or "gemini-flash-latest"
        how = (
            f"you run as the Gemini model {model} through the Gemini API with the user's own "
            "key (no files, web search or connectors there)"
        )
    else:
        model = c.code_model or "the user's Claude Code default model"
        how = (
            "you are Claude, through Claude Code with the user's own Claude account "
            f"(model: {model})"
        )
    from abdoh.claude import effort as efforts

    account = via if via in efforts.SETTINGS else "code"
    effort = efforts.chosen(cfg, account) or "the model's own"
    where = f"claude.{efforts.SETTINGS[account]}"  # "think harder" changes the right one
    backup = ""
    order = _safe(lambda: _order(cfg), "") if c.backend == "auto" and c.fallback else ""
    if order:
        backup = (
            " When an account can't answer (a used-up limit, no credit, a rejected key, can't "
            f"reach it), the next of the user's AI accounts does, in this order: {order}."
        )
    return (
        f"{how}, effort {effort} (setting {where}). Answers are at most "
        f"{c.voice_reply_max_sentences} sentences.{backup}"
    )


def _order(cfg: Config) -> str:
    """The user's AI accounts Automatic goes through, when there's more than one."""
    from abdoh.claude.brain import auto_accounts
    from abdoh.claude.chain import WHO

    accounts = auto_accounts(cfg)
    return ", ".join(WHO.get(a, a) for a in accounts) if len(accounts) > 1 else ""


def _conversation(cfg: Config) -> str:
    if not cfg.duck_others:
        audio_line = "other apps keep their volume"
    else:
        default_duck = f"other apps drop to {cfg.duck_percent}% during a conversation"
        media = {
            "pause": "music and videos pause on wake and resume after",
            "duck": f"music and videos drop to {cfg.duck_percent}% during a conversation",
            "nothing": "music and videos keep their volume",
        }.get(cfg.wake_media_action, default_duck)
        calls = (
            f"live calls drop to {cfg.duck_percent}%"
            if cfg.wake_call_action == "duck"
            else "live calls keep their volume"
        )
        audio_line = f"{media}; {calls}"
    parts = [
        "after something the user asked you to do, a short sound"
        if cfg.confirm_actions == "sound"
        else "after something the user asked you to do, a few words",
        f"listening {cfg.follow_up_seconds:g} more seconds after an answer"
        if cfg.follow_up_seconds
        else "no listening after answers",
        f"in a lesson (a role explaining on the board, the window open) listening without the "
        f"wake word until {cfg.lesson_listen_seconds / 60:g} quiet minutes"
        if cfg.lesson_listen_seconds
        else "always the wake word in lessons too",
        "talking over you stops you" if cfg.voice_interrupts else "only the wake word stops you",
        audio_line,
        "Codoh tells you itself when a coding chat is done or needs you (ask me how they're going)",
    ]
    return "; ".join(parts) + "."


def _things(cfg: Config) -> str:
    """The user's modes, commands and lamps, by name."""
    lines = []
    names = _safe(lambda: _modes(cfg), "")
    if names:
        lines.append(f"- The user's modes: {names}.")
    commands = _safe(lambda: _commands(cfg), "")
    if commands:
        lines.append(f"- The user's own commands (run instantly, without you): {commands}.")
    return "\n".join(lines)  # the lamps are in every message's first line (state_line)


def _modes(cfg: Config) -> str:
    from abdoh.modes.store import ModesStore

    return ", ".join(m.name for m in ModesStore(cfg.app_dir / "modes.yaml").load())


def _commands(cfg: Config, limit: int = 30) -> str:
    from abdoh.commands.registry import CommandRegistry

    commands = CommandRegistry(cfg.commands_path).commands
    said = [f'"{c.triggers[0]}"' for c in commands[:limit] if c.triggers]
    more = f" and {len(commands) - limit} more" if len(commands) > limit else ""
    return ", ".join(said) + more


def lamps_text(lamps) -> str:
    """ "Desk lamp (colours and whites), Lamp 2 (whites only)", or "none set up yet"."""
    from abdoh.lights import KIND_NAMES

    named = [
        f"{lamp.name} ({KIND_NAMES[lamp.kind]})" if lamp.kind in KIND_NAMES else lamp.name
        for lamp in lamps
    ]
    return ", ".join(named) if named else "none set up yet"

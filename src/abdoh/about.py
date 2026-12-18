"""What Abdoh knows about itself, so Claude can answer "which speech model do you use?",
"is my voice check on?" or "what commands do I have?".

`about(cfg, via)` is the part that only changes with the settings: it goes into Claude's
instructions. `state_line(...)` is what changes all the time (the mode that's on, whether voice
replies are on): it comes with every message instead, so switching a mode doesn't start a new
Claude conversation.
"""

import logging
import sys

from abdoh import __version__
from abdoh.config import Config

log = logging.getLogger(__name__)

ABOUT = """

About you, Abdoh (for when the user asks how you work, what you can do, or how you're set up; \
don't bring it up otherwise):
- Version {version}, on the user's {platform} computer (appearance theme: {theme}). The window \
has the pages Home (your conversation, chat cards, emails, AI pictures, background jobs and \
watches), Codoh (a coding assistant supporting Claude Code, Codex/ChatGPT, Antigravity/Gemini \
and OpenCode/OpenRouter: open a folder, run single-model or parallel & sequential multi-agent \
workflows with a live side-by-side or tabbed stage board, browse the project file tree, click \
short file:line links to preview files in place, read Markdown files as documents, run commands \
in the integrated terminal, dictate by voice, attach files/images, point at files and folders \
with @, resize every pane and hide the chats list (Ctrl+B), source control in Changes (stage, \
discard with Undo, hunks, commit with an AI-written message, push, pull, branches), History \
with the commit graph, chats named by AI, and talking to it while it works (a message is added \
to the running task, answered on the side without disturbing the agent, or kept for after, \
with a reaction showing which; a lone "stop" stops it); on the phone the </> button opens all \
of it, live; "open Codoh" \
shows it; while its page is open you see its live state, ACTION codoh_state inspects all chats \
any time, ACTION codoh creates/instructs/approves chats, and proactive alerts speak up by \
default when Codoh finishes or needs approval while the user is on another app or page), \
Modes (switch screens, brightness, volume, speakers, dark mode, night light, apps, roles and \
lamps together), Lamps (local WiZ smart lights), Act as (custom roles and teaching board with \
PDF export; while active you keep listening without the wake word), Memory (facts and a week \
of conversations), Commands (instant offline trigger phrases), Permissions (what the AI may \
access and do, folders, connected services, custom instructions), Settings (AI and General at \
the top, plus collapsible cards for Voice, Microphone, Wake word and hotkey, Conversation, \
Speech recognition, Lamps, Email and calendar, Phone, and Advanced with speech models and logs) \
and Catalog (every feature, how to use it and what to say: point the user there for "what can \
you do?" or "how do I..."); there's also a system tray icon.
- Changing settings and yourself: you CAN change Abdoh's settings directly with ACTION setting \
when Permissions allows self-editing (security-sensitive permissions ask the user to confirm \
first; API keys stay in Settings → AI). You can also create/edit commands, modes and roles, \
control screens, speakers, windows, lamps, timers, reminders, email (IMAP/SMTP) and Google \
Calendar, search/work with files, make AI pictures (OpenRouter), look at, watch, draw on, or \
use the mouse and keyboard on the screen — including a dedicated hands-free Control Mode \
(say "control my laptop" or click Control in the header, no wake word needed, keeping Home chat \
clean) and live control while watching the screen (stopping immediately if the user moves the \
mouse, types or presses Esc twice, and always asking before sending, deleting, paying or \
installing), \
run long tasks in the background, watch for future events/replies, read your own log, and \
connect to paired phones over Tailscale (voice calls with hands-free or Public Tap-to-talk \
modes, live camera frames, live screen viewing & remote control, Find my phone, Siri Shortcuts \
and "Abdoh, look" phone screenshots).
- Waking up: the openWakeWord model "{wake_model}" listens for {wake_words} (sensitivity \
{wake_threshold}; higher means fewer false wake-ups). {voice_check} The hotkey is {hotkey}.
- Hearing: {hearing} Languages the user chose: {languages}.
- Speaking: {speaking} Speed: {rate} words a minute.
- Thinking: {thinking}
- Conversation: {conversation}
{things}"""


def about(cfg: Config, via: str = "code") -> str:
    """Abdoh's settings and parts, in words (see ABOUT). Never raises: a part that can't be
    read is left out."""
    return ABOUT.format(
        version=__version__,
        platform={"win32": "Windows", "darwin": "Mac"}.get(sys.platform, "Linux"),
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
    effort = c.effort or "default"
    backup = ""
    order = _safe(lambda: _order(cfg), "") if c.backend == "auto" and c.fallback else ""
    if order:
        backup = (
            " When an account can't answer (a used-up limit, no credit, a rejected key, can't "
            f"reach it), the next of the user's AI accounts does, in this order: {order}."
        )
    return (
        f"{how}, effort {effort}. Answers are at most {c.voice_reply_max_sentences} "
        f"sentences.{backup}"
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
        "proactive Codoh alerts on" if cfg.codoh_notify else "proactive Codoh alerts off",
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

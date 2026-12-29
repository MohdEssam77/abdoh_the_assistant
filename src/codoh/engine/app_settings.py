"""Codoh's own settings by voice, on a call or through Abdoh: "make new chats start in full
access", "turn off the spoken notices", "use the ocean theme" (`setting | <name> | <value>`,
codoh/engine/voice.py).

Only what's listed here can be changed this way: nothing with a key, an account or a phone's
pairing. The app hands in how a change is saved (`CodohManager.change_settings`), so what the
settings page does with it (the theme shows at once, the phone app starts) happens here too.
"""

from __future__ import annotations

import difflib
import re
from collections.abc import Callable
from dataclasses import dataclass

from abdoh_core import quiet

ON = re.compile(r"\b(on|yes|true|enable|enabled|start|always)\b")
OFF = re.compile(r"\b(off|no|not|never|false|disable|disabled|stop|don'?t|none|without)\b")
SLOWEST, FASTEST = 80, 350  # the voice's words per minute
RATE_STEP = 30
NO_LIMIT = re.compile(r"\b(no limit|unlimited|never|off|none)\b")
MODE_SAID = {"ask": "ask first", "auto_edit": "auto-edit", "plan": "plan only",
             "full": "full access"}  # fmt: skip
WHERE_SAID = {"local": "here", "cloud": "in the cloud", "auto": "wherever it fits (auto)"}
VOICE_SAID = {"piper": "natural", "windows": "Windows", "off": "off"}
MUSIC_SAID = {"pause": "pauses", "duck": "goes quieter", "nothing": "plays on"}
SENT_SAID = {"end": "goes to the end", "stay": "stays where I am"}
LOGO_SAID = {"breathe": "breathes", "turn": "turns", "bounce": "bounces", "still": "stays still"}
LISTEN_SAID = {"always": "after every notice", "questions": "when it asks something", "off": "off"}


def _switch(said: str, now) -> bool | None:
    if OFF.search(said):
        return False
    return True if ON.search(said) else None


def _mode(said: str, now) -> str | None:
    from codoh.engine.voice import mode_in

    return mode_in(said)


def _effort(said: str, now) -> str | None:
    from codoh.engine.voice import effort_in

    if re.search(r"\b(default|normal|automatic|auto)\b", said):
        return ""
    return effort_in(said)[0]


def _where(said: str, now) -> str | None:
    from codoh.engine.voice import place_in

    return "auto" if re.search(r"\bauto(matic)?\b", said) else place_in(said)


def _voice(said: str, now) -> str | None:
    if OFF.search(said):
        return "off"
    if "windows" in said:
        return "windows"
    return "piper" if ON.search(said) or re.search(r"\b(natural|piper)\b", said) else None


def _listen(said: str, now) -> str | None:
    if re.search(r"\b(asks?|asking|questions?|approvals?)\b", said):
        return "questions"
    if OFF.search(said):
        return "off"
    return "always" if ON.search(said) or re.search(r"\b(every|all|after)\b", said) else None


def _music(said: str, now) -> str | None:
    if re.search(r"\b(quieter|quiet|lower|lowers|down|softer|duck)\b", said):
        return "duck"
    if re.search(r"\b(plays? on|keeps? playing|leave|alone|nothing)\b", said) or OFF.search(said):
        return "nothing"
    return "pause" if re.search(r"\b(pauses?|stops?)\b", said) or ON.search(said) else None


def _sent(said: str, now) -> str | None:
    if re.search(r"\b(stays?|staying|where i am|keep|reading)\b", said) or OFF.search(said):
        return "stay"
    return "end" if ON.search(said) or re.search(r"\b(end|down|bottom|scrolls?)\b", said) else None


def _logo(said: str, now) -> str | None:
    if re.search(r"\b(turn(s|ing)?(?! o)|rotat\w+|spin\w*)\b", said):
        return "turn"
    if re.search(r"\b(bounc\w+|jump\w*)\b", said):
        return "bounce"
    if re.search(r"\b(still|quiet|static)\b", said) or OFF.search(said):
        return "still"
    return "breathe" if ON.search(said) or re.search(r"\b(breath\w*|usual)\b", said) else None


def _rate(said: str, now) -> int | None:
    number = re.search(r"\d+", said)
    if number:
        wanted = int(number.group())
    elif re.search(r"\b(fast|faster|quicker|quick)\b", said):
        wanted = int(now) + RATE_STEP
    elif re.search(r"\b(slow|slower)\b", said):
        wanted = int(now) - RATE_STEP
    elif re.search(r"\b(normal|default)\b", said):
        wanted = 175
    else:
        return None
    return max(SLOWEST, min(FASTEST, wanted))


def _minutes(said: str, now) -> int | None:
    number = re.search(r"\d+", said)
    if number is None:
        return 0 if NO_LIMIT.search(said) else None
    minutes = int(number.group()) * (60 if re.search(r"\bhours?\b", said) else 1)
    return min(240, minutes)


_TIME = re.compile(r"\b(midnight|noon|\d{1,2}(?:[:.]\d\d)?(?:\s*[ap]\.?m\b)?)")


def quiet_times(said: str) -> str | None:
    """ "on", "off", or the times: "22:00 to 07:00", "10 pm to 7 am", "from 10 to 7" (nights)."""
    found = _TIME.findall(said)
    if len(found) != 2:
        return "off" if OFF.search(said) else "on" if ON.search(said) else None
    times = []
    for first, words in zip((True, False), found, strict=True):
        if words in ("midnight", "noon"):
            times.append("00:00" if words == "midnight" else "12:00")
            continue
        hour, minute = (int(x) for x in (*re.findall(r"\d+", words), "0")[:2])
        half = re.search(r"([ap])\.?m", words)
        if half and 1 <= hour <= 12:
            hour = hour % 12 + (12 if half[1] == "p" else 0)
        elif first and words.isdigit() and 6 <= hour < 12:
            hour += 12  # a night: "from 10 to 7"
        elif first and words == "12":
            hour = 0
        times.append(f"{hour}:{minute:02d}")
    try:
        return quiet.quiet_range("-".join(times))
    except ValueError:
        return None


def _quiet_said(value) -> str:
    return str(value).replace("-", " to ")


@dataclass(frozen=True)
class Setting:
    key: str  # its name in CodohConfig ("autostart", "explorer_menu": Windows keeps those)
    name: str  # what the AI calls it
    values: str  # what it can be, for the AI
    read: Callable[[str, object], object | None]  # what was said -> the value, None: not one
    said: Callable[[object], str] = lambda value: "on" if value else "off"


SWITCH = "on or off"
SETTINGS = (
    Setting("default_mode", "mode of new chats", ", ".join(MODE_SAID.values()), _mode,
            lambda v: MODE_SAID.get(v, str(v))),
    Setting("default_effort", "effort of new chats", "default, or low to max", _effort,
            lambda v: str(v or "default")),
    Setting("run_where", "where new chats run", "here, in the cloud or auto", _where,
            lambda v: WHERE_SAID.get(v, str(v))),
    Setting("steps_at_once", "steps without asking first", SWITCH, _switch),
    Setting("go_on_after_limit", "go on when a limit resets", SWITCH, _switch),
    Setting("command_limit_minutes", "longest command", "minutes, or no limit", _minutes,
            lambda v: f"{v} minutes" if v else "no limit"),
    Setting("voice_notify", "spoken notices", SWITCH, _switch),
    Setting("quiet_hours", "quiet times",
            "on, off, or from when to when, like 22:00 to 07:00: nothing is said then",
            lambda said, now: quiet_times(said), _quiet_said),
    Setting("listen_after_notice", "hear my answer",
            "after every notice, when it asks something, or off", _listen,
            lambda v: LISTEN_SAID.get(v, str(v))),
    Setting("speak_during_calls", "notices during calls", SWITCH, _switch),
    Setting("listen_during_calls", "listen during calls", SWITCH, _switch),
    Setting("media_while_talking", "music during a notice", "pause, quieter or play on", _music,
            lambda v: MUSIC_SAID.get(v, str(v))),
    Setting("tts_engine", "voice", "natural, Windows or off", _voice,
            lambda v: VOICE_SAID.get(v, str(v))),
    Setting("tts_rate", "voice speed", f"{SLOWEST} to {FASTEST}, faster or slower", _rate, str),
    Setting("call_barge_in", "talking over it on a call", SWITCH, _switch),
    Setting("call_agent", "the chat's own agent answers calls", SWITCH, _switch),
    Setting("tidy_dictation", "tidy dictation", SWITCH, _switch),
    Setting("quotes_lead_back", "quotes lead back to where they're from", SWITCH, _switch),
    Setting("fold_prompts", "long prompts are folded", SWITCH, _switch),
    Setting("dates_with_ai", "AI reads unclear dates", SWITCH, _switch),
    Setting("auto_computers", "Codoh can choose the computer too", SWITCH, _switch),
    Setting("chat_summaries", "new chats know about the others", SWITCH, _switch),
    Setting("agent_reactions", "agents react to your messages", SWITCH, _switch),
    Setting("theme", "theme", "", lambda said, now: None, str),  # its names: themes_of()
    Setting("after_send", "when I send a message", "go to the end or stay where I am", _sent,
            lambda v: SENT_SAID.get(v, str(v))),
    Setting("working_logo", "logo of working chats", "breathes, turns, bounces or stays still",
            _logo, lambda v: LOGO_SAID.get(v, str(v))),
    Setting("update_agents", "keep the agents up to date", SWITCH, _switch),
    Setting("check_updates", "look for updates", SWITCH, _switch),
    Setting("phone", "phone app", SWITCH, _switch),
    Setting("autostart", "start with Windows", SWITCH, _switch),
    Setting("explorer_menu", "Open in Codoh in Explorer's menu", SWITCH, _switch),
)  # fmt: skip


def themes_of(cfg) -> dict[str, str]:
    """The themes there are, by the name to say: Codoh's and the user's own."""
    from codoh import custom_themes, themes

    names = {name.replace("-", " "): name for name in themes.NAMES}
    try:
        names.update({t["name"].lower(): t["id"] for t in custom_themes.all_themes(cfg.app_dir)})
    except Exception:  # noqa: S110 - a broken theme folder: Codoh's own are enough
        pass
    return names


def find(name: str) -> Setting | None:
    """The setting `name` means: its name, or one alike it."""
    said = " ".join(re.findall(r"[a-z]+", str(name or "").lower().replace("_", " ")))
    by_name = {s.name.lower(): s for s in SETTINGS} | {s.key.replace("_", " "): s for s in SETTINGS}
    if said in by_name:
        return by_name[said]
    close = difflib.get_close_matches(said, by_name, n=1, cutoff=0.72)
    return by_name[close[0]] if close else None


def value_of(cfg, setting: Setting):
    return getattr(cfg, setting.key, None)


def words(cfg) -> str:
    """The settings, with what each is now and can be: for the AI that changes them."""
    lines = []
    for s in SETTINGS:
        if not hasattr(cfg, s.key):  # Windows', or an older config
            now, can = "", s.values
        elif s.key == "theme":
            names = themes_of(cfg)
            now = next((n for n, i in names.items() if i == cfg.theme), cfg.theme)
            can = ", ".join(names)
        elif s.key == "quiet_hours":
            now, can = "off", s.values
            if getattr(cfg, "quiet_on", False):
                now = _quiet_said(cfg.quiet_hours)
        else:
            now, can = s.said(value_of(cfg, s)), s.values
        lines.append(f"{s.name}{f': {now} now' if now else ''} ({can})")
    return "; ".join(lines)


def change(cfg, save: Callable[[dict], dict], name: str, wish: str) -> tuple[str, str]:
    """Set `name` to what `wish` says: (what went wrong, what was done), one of them ""."""
    setting = find(name)
    if setting is None:
        return f"Codoh has no setting called {name} that I can change.", ""
    said = " ".join(str(wish or "").lower().replace("-", " ").replace("’", "'").split())
    if setting.key == "theme":
        names = themes_of(cfg)
        named = [
            n
            for n in sorted(names, key=len, reverse=True)
            if re.search(rf"\b{re.escape(n)}\b", said)
        ]
        value = names[named[0]] if named else None
        can, shown = ", ".join(names), named[0] if named else ""
    else:
        value = setting.read(said, value_of(cfg, setting))
        can, shown = setting.values, "" if value is None else setting.said(value)
    if value is None:
        return f"I can set {setting.name} to {can}.", ""
    patch = {setting.key: value}
    if setting.key == "quiet_hours":  # the switch, or the times (which switch it on)
        patch = {"quiet_on": value != "off"} | ({} if value in ("on", "off") else patch)
        shown = value if value == "off" else _quiet_said(patch.get("quiet_hours", cfg.quiet_hours))
    done = save(patch) or {}
    if not done.get("ok", True):
        return str(done.get("error") or "Codoh couldn't save that."), ""
    return "", f"{setting.name.capitalize()}: {shown}."

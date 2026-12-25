"""Describe a command or a mode in your own words, and get it filled in (ABDOH_EPIC_27.md,
story 359): "when I say work time, open Slack, set the volume to 30 and start my focus playlist".

The AI's draft goes through the checks of a saved one, a step at a time: what doesn't pass is
left out and named. Nothing is saved or run here: the editor shows the draft.
"""

from __future__ import annotations

import json
from collections.abc import Callable

from abdoh.commands.registry import CommandsFileError, parse_commands
from abdoh.modes.model import (
    ICONS,
    POWER_MODES,
    ModesFileError,
    parse_mode,
)

SECONDS = 18.0
MOST = 1500  # characters of what you describe
NO_AI = "Connect an AI first (Settings → AI), then Abdoh can fill this in."
NO_ANSWER = "The AI didn't answer in time. Try again, or fill it in yourself."
NOTHING = "Abdoh couldn't make anything of that. Say what it should do, step by step."

EXAMPLES = {
    "say": "Good morning! It's {time}.",
    "open_url": "https://mail.google.com",
    "open_app": "Spotify (an app's name)",
    "play_youtube": "lofi hip hop radio (what to search for)",
    "media": "play_pause | next | previous | volume_up | volume_down | mute",
    "timer": "25 minutes",
    "volume": "30 (0-100, the speakers)",
    "app_volume": "Spotify 30 (an app and 0-100)",
    "brightness": "70 (0-100)",
    "displays": "all | only 2 | 1 off | 3 on",
    "audio_output": "headphones (the speakers' name)",
    "dark_mode": "on | off | toggle",
    "night_light": "on | off",
    "lamp": "Desk lamp warm white 40% (a lamp or all; then on, off, a colour, white, scene or %)",
    "power_mode": "best_performance | balanced | efficiency",
    "power": "screens_off | lock | sleep",
    "keys": "win+d",
    "wait": "2 seconds",
    "close_app": "Spotify",
    "focus_app": "Chrome",
    "window": "Chrome to 2 maximized (or left, right), or Chrome minimize",
    "mode": "Movie (one of the user's modes), or normal",
    "role": "German teacher (one of the user's roles), or off",
    "type": "text to type into the app in front",
    "ask": "What's on my calendar today? (a question Abdoh answers itself; only as the last step)",
    "run": "notepad.exe (a program with its arguments)",
}

COMMAND = """\
Turn what the user describes into one voice command of their assistant Abdoh. Answer with JSON only:
{{"name": "short name", "triggers": ["what they say", "another way to say it"],
 "actions": [{{"type": "...", "value": "..."}}]}}

The actions run in order. The types, each with an example of its value:
{actions}

Rules: triggers are what they'd say, without "Hey Abdoh", one to three. A trigger can have a gap,
{{query}}, that a value uses too (then every trigger has it). Only what they asked for: add no
steps of your own. Anything that isn't a fixed step (news, their calendar, mail) is an "ask".
Keep their language.
"""
MODE = """\
Turn what the user describes into one mode of their computer assistant Abdoh. Answer with JSON only:
{{"name": "short name", "icon": "...", "phrases": ["another way to say it"], "settings": {{...}},
 "actions": [{{"type": "...", "value": "..."}}], "exit_actions": [], "schedule": []}}

settings go back when the mode ends; put in only what they asked for:
displays: "all" or the screens to keep on, like ["2"]; volume, brightness: 0-100; audio_output: a
speaker's name; dark_mode, night_light: true or false; power_mode: {power};
lamps: {{"Desk lamp": "warm white 40%"}} (a lamp or "all"); wake_word, voice_replies, follow_up:
true or false (listens for its name, speaks its answers, keeps listening after them); role: a role.
icon: one of {icons}
schedule: when it switches on by itself, like "weekdays 09:00" or "daily 22:30".
actions happen when it starts, exit_actions when it ends. The types, each with an example:
{actions}

The name has no "mode" at its end. Only what they asked for: add nothing of your own. Keep their
language.
"""
HAS = "\nWhat the user has:\n{has}\n"
NOW = "\nIt exists already; change it as they say and keep the rest:\n{now}\n"
SAID = "\nWhat they describe:\n{text}\n"


def _types(kinds) -> str:
    return "\n".join(f"- {kind}: {EXAMPLES[kind]}" for kind in kinds)


def prompt(kind: str, text: str, has: dict[str, list[str]], now: dict | None, run: bool) -> str:
    """`has`: {"lamps": [...], "modes": [...], ...}; `now`: the form it was, when it's changed;
    `run`: commands may run programs."""
    kinds = [k for k in EXAMPLES if (run or k != "run") and (kind == "command" or k != "ask")]
    if kind == "command":
        head = COMMAND.format(actions=_types(kinds))
    else:
        head = MODE.format(
            actions=_types(kinds), power=" or ".join(POWER_MODES), icons=", ".join(ICONS)
        )
    owned = "\n".join(f"- {name}: {', '.join(items)}" for name, items in has.items() if items)
    return (
        head
        + (HAS.format(has=owned) if owned else "")
        + (NOW.format(now=json.dumps(now, ensure_ascii=False)) if now else "")
        + SAID.format(text=" ".join(text.split())[:MOST])
    )


def read(answer: str) -> dict:
    """The JSON object in the AI's answer ({} when there's none)."""
    start, end = answer.find("{"), answer.rfind("}")
    if start < 0 or end < start:
        return {}
    try:
        found = json.loads(answer[start : end + 1])
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


def _texts(value) -> list[str]:
    value = [value] if isinstance(value, str) else value if isinstance(value, list) else []
    return list(dict.fromkeys(v.strip() for v in value if isinstance(v, str) and v.strip()))


def _steps(value, fits: Callable[[list[dict]], object], left: list[str]) -> list[dict]:
    """The steps that pass `fits` together with the ones before; the others go to `left`."""
    good: list[dict] = []
    for one in value if isinstance(value, list) else []:
        if not isinstance(one, dict):
            continue
        kind, arg = str(one.get("type") or "").strip(), one.get("value")
        if isinstance(arg, bool):
            arg = "on" if arg else "off"
        arg = "" if arg is None or isinstance(arg, dict | list) else str(arg).strip()
        try:
            fits([*({s["type"]: s["value"]} for s in good), {kind: arg}])
        except (CommandsFileError, ModesFileError) as e:
            left.append(f"{kind} {arg}".strip() + f" ({_why(e)})")
        else:
            good.append({"type": kind, "value": arg})
    return good


def _why(error: Exception) -> str:
    """The part of a check's message that's about the step itself."""
    text = str(error).split(": ", 1)[-1]
    return "Abdoh can't do that" if "unknown action" in text else text.rstrip(".")


def command(answer: str, now: dict | None = None) -> tuple[dict | None, list[str]]:
    """The AI's answer as the editor's form, and what was left out. None: nothing usable."""
    draft, left = read(answer), []
    name = str(draft.get("name") or "").strip()[:60] or str((now or {}).get("name") or "")
    triggers = _texts(draft.get("triggers"))[:6]
    if not triggers and name:
        triggers = [name.lower()]

    def fits(actions):
        return parse_commands([{"name": name or "x", "triggers": triggers, "actions": actions}])

    if not triggers:
        return None, left
    actions = _steps(draft.get("actions"), fits, left)
    if not actions:
        return None, left
    return {"name": name, "triggers": triggers, "actions": actions}, left


def mode(answer: str, now: dict | None = None) -> tuple[dict | None, list[str]]:
    draft, left = read(answer), []
    name = str(draft.get("name") or "").strip()[:60]
    if name.lower().endswith(" mode") and len(name) > 5:
        name = name[:-5].strip()
    name = name or str((now or {}).get("name") or "")

    def item(**parts) -> dict:
        return {"name": name or "x", "actions": [{"say": "x"}], **parts}

    def passes(what: str, **parts) -> bool:
        try:
            parse_mode(item(**parts))
        except ModesFileError as e:
            left.append(f"{what} ({_why(e)})")
            return False
        return True

    raw = draft.get("settings")
    settings = {
        key: value
        for key, value in (raw.items() if isinstance(raw, dict) else ())
        if value is not None and passes(f"{key} {value}", settings={key: value})
    }
    icon = str(draft.get("icon") or "")
    form = {
        "name": name,
        "icon": icon if icon in ICONS else "sparkles",
        "phrases": _texts(draft.get("phrases"))[:6],
        "settings": settings,
        "actions": _steps(draft.get("actions"), lambda a: parse_mode(item(actions=a)), left),
        "exit_actions": _steps(
            draft.get("exit_actions"), lambda a: parse_mode(item(exit_actions=a)), left
        ),
        "schedule": [s for s in _texts(draft.get("schedule")) if passes(s, schedule=[s])],
    }
    return (form if settings or form["actions"] else None), left


def describe(
    kind: str,
    text: str,
    ask: Callable[[str, float], str],
    has: dict[str, list[str]],
    now: dict | None = None,
    run: bool = False,
) -> dict:
    """{"ok", "form", "left": what was left out} or {"ok": False, "error"}."""
    if not str(text or "").strip():
        return {"ok": False, "error": "Say what it should do first."}
    now = now if isinstance(now, dict) and now.get("name") else None
    answer = ask(prompt(kind, str(text), has, now, run), SECONDS)
    if not answer:
        return {"ok": False, "error": NO_ANSWER}
    form, left = (command if kind == "command" else mode)(answer, now)
    if form is None:
        return {"ok": False, "error": NOTHING}
    return {"ok": True, "form": form, "left": left}

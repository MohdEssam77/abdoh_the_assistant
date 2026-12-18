"""Zero-LLM direct control fast path for live Control Mode.

Unambiguous voice commands like "scroll down", "press enter", "copy", "undo", "new tab", or
"type hello world" translate directly into `ACTION do:` step syntax and execute in <5 ms without
a screenshot, UI Automation scan, or LLM round-trip. Every step still passes through
`daemon._control_step` (`risky()` confirmation checks and `Controller` user-takeover guards).
"""

from __future__ import annotations

import re

from abdoh.control.steps import StepError, parse

_SCROLL = re.compile(
    r"^(?:please\s+)?scroll\s+(up|down|left|right)(?:\s+(a bit|a little|slightly|more|a lot|way|"
    r"far|\d+))?(?:\s+please)?$",
    re.IGNORECASE,
)
_PRESS = re.compile(r"^(?:please\s+)?(?:press|hit)\s+(.+?)(?:\s+please)?$", re.IGNORECASE)
_TYPE = re.compile(r"^(?:please\s+)?(?:type|write|dictate)\s+(.+)$", re.IGNORECASE)
# Targeted typing ("write hello in notepad", "type cats into the search box") needs vision to
# click the target field first, so leave those for the AI.
_TYPE_TARGET = re.compile(
    r"\b(?:in|into|on|to)\s+(?:the\s+)?(?:notepad|chrome|edge|firefox|browser|word|docs|slack|"
    r"discord|whatsapp|teams|telegram|mail|gmail|outlook|terminal|vscode|code|search|box|field|"
    r"bar|input|chat|message|email|document|file|window|app|here)\b",
    re.IGNORECASE,
)
_PRONOUN_ONLY = frozenset({"it", "that", "this", "them", "something", "anything"})

_SHORTCUTS: dict[str, str] = {
    "enter": "key enter",
    "return": "key enter",
    "escape": "key esc",
    "esc": "key esc",
    "tab": "key tab",
    "next field": "key tab",
    "shift tab": "key shift+tab",
    "previous field": "key shift+tab",
    "backspace": "key backspace",
    "delete": "key delete",
    "space": "key space",
    "spacebar": "key space",
    "page down": "key pagedown",
    "page up": "key pageup",
    "copy": "key ctrl+c",
    "copy that": "key ctrl+c",
    "copy it": "key ctrl+c",
    "paste": "key ctrl+v",
    "paste that": "key ctrl+v",
    "paste it": "key ctrl+v",
    "cut": "key ctrl+x",
    "cut that": "key ctrl+x",
    "undo": "key ctrl+z",
    "undo that": "key ctrl+z",
    "redo": "key ctrl+y",
    "redo that": "key ctrl+y",
    "select all": "key ctrl+a",
    "save file": "key ctrl+s",
    "new tab": "key ctrl+t",
    "open new tab": "key ctrl+t",
    "close tab": "key ctrl+w",
    "close this tab": "key ctrl+w",
    "reopen tab": "key ctrl+shift+t",
    "reopen closed tab": "key ctrl+shift+t",
    "next tab": "key ctrl+tab",
    "previous tab": "key ctrl+shift+tab",
    "prev tab": "key ctrl+shift+tab",
    "refresh": "key ctrl+r",
    "reload": "key ctrl+r",
    "refresh page": "key ctrl+r",
    "reload page": "key ctrl+r",
    "go back": "key alt+left",
    "go forward": "key alt+right",
    "zoom in": "key ctrl+plus",
    "zoom out": "key ctrl+minus",
    "reset zoom": "key ctrl+0",
    "switch window": "key alt+tab",
    "alt tab": "key alt+tab",
    "find": "key ctrl+f",
    "open find": "key ctrl+f",
}

_MOD_ALIASES = {
    "control": "ctrl",
    "ctrl": "ctrl",
    "shift": "shift",
    "alt": "alt",
    "win": "win",
    "windows": "win",
    "command": "win",
    "cmd": "win",
}


def _clean_phrase(text: str) -> str:
    s = re.sub(r"[.,!?;:]+$", "", (text or "").strip())
    s = re.sub(r"^please\s+", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\s+please$", "", s, flags=re.IGNORECASE)
    return " ".join(s.lower().split())


def direct_step(request: str, original: str = "") -> str | None:
    """Return an `ACTION do:` argument string if the voice command can execute locally without
    the LLM, else None."""
    norm = _clean_phrase(request)
    if not norm:
        return None

    # 1. Exact keyboard shortcut or named key
    shortcut = _SHORTCUTS.get(norm)
    if shortcut is not None:
        return shortcut

    # 2. Scrolling (direction + optional amount)
    m = _SCROLL.match(norm)
    if m:
        way = m.group(1).lower()
        amt = (m.group(2) or "").lower()
        if amt.isdigit():
            notches = max(1, min(30, int(amt)))
        elif amt in ("a bit", "a little", "slightly"):
            notches = 2
        elif amt == "more":
            notches = 5
        elif amt in ("a lot", "way", "far"):
            notches = 8
        else:
            notches = 3
        return f"scroll {way} {notches}"

    # 3. "press <key or modifier combo>" / "hit <key>"
    m = _PRESS.match(norm)
    if m:
        raw_key = m.group(1).strip()
        if raw_key in _SHORTCUTS:
            return _SHORTCUTS[raw_key]
        parts = [_MOD_ALIASES.get(p, p) for p in re.split(r"[\s+]+", raw_key) if p]
        if parts:
            combo = "+".join(parts)
            candidate = f"key {combo}"
            try:
                parse(candidate, None)
                return candidate
            except StepError:
                pass

    # 4. Direct typing at the active cursor ("type hello world", preserving original case)
    src = (original or request or "").strip()
    m = _TYPE.match(src)
    if m:
        body = m.group(1).strip()
        # Strip trailing sentence-final period only if user dictated a short unpunctuated phrase?
        # Keep exact STT text as spoken so punctuation & capitalization stay natural.
        low_body = _clean_phrase(body)
        if not low_body or low_body in _PRONOUN_ONLY:
            return None
        if _TYPE_TARGET.search(body):
            return None
        return f"type | {body}"

    return None

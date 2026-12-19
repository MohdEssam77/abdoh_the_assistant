"""Zero-LLM direct control fast path for live Control Mode.

Unambiguous voice commands like "scroll down", "press enter", "copy", "undo", "new tab",
"type hello world", "select all and copy", or exact unique UIA clicks like "click File"
translate directly into `ACTION do:` step syntax and execute in <5 ms without an LLM round-trip.
Every step still passes through `daemon._control_step` (`risky()` confirmation checks and
`Controller` user-takeover guards).
"""

from __future__ import annotations

import re

from abdoh.control.steps import StepError, parse

_SCREEN_NAV = re.compile(
    r"^(?:please\s+)?(?:"
    r"(?:go(?:\s+with\s+(?:the\s+)?(?:mouse|cursor|pointer))?"
    r"|move(?:\s+(?:the\s+)?(?:mouse|cursor|pointer))?"
    r"|switch|jump|hop)\s+(?:over\s+)?to\s+"
    r"(?:the\s+|my\s+)?(?:(?:screen|monitor|display)\s+(?P<after>[a-z0-9][a-z0-9 -]{0,24})"
    r"|(?P<before>[a-z0-9][a-z0-9 -]{0,24})\s+(?:screen|monitor|display))"
    r"|(?P<rel>next|other|previous|prev|left|right|middle|mid|center|centre|primary|main|laptop)\s+"
    r"(?:screen|monitor|display)"
    r"|(?:screen|monitor|display)\s+"
    r"(?P<bare>\d+|one|two|three|four|five|six|first|second|third|fourth|fifth|sixth|"
    r"left|right|middle|mid|center|centre|next|previous|prev)"
    r")(?:\s+please)?$",
    re.IGNORECASE,
)
_NON_MONITOR_TARGETS = frozenset(
    {
        "home",
        "login",
        "log in",
        "sign in",
        "signin",
        "settings",
        "setting",
        "start",
        "lock",
        "welcome",
        "loading",
        "splash",
        "full",
        "split",
        "share",
        "sharing",
        "title",
        "menu",
        "help",
        "about",
        "profile",
        "account",
        "search",
        "checkout",
        "payment",
    }
)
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
_CLICK_ELEMENT = re.compile(
    r"^(?:please\s+)?(double[- ]?click|right[- ]?click|click|tap)\s+(?:on\s+)?(?:the\s+)?"
    r"(.+?)(?:\s+(?:button|link|tab|menu|icon|checkbox|field|option))?(?:\s+please)?$",
    re.IGNORECASE,
)
_SPATIAL_OR_MULTI = re.compile(
    r"\b(?:and|then|first|second|third|last|top|bottom|left|right|next|previous|upper|lower)\b",
    re.IGNORECASE,
)
_STEP_SPLIT = re.compile(r"\s*(?:,\s*then\s+|\s+and\s+then\s+|\s+then\s+|\s+and\s+)", re.IGNORECASE)
_CLICKABLE_KINDS = frozenset(
    {
        "button",
        "checkbox",
        "combo box",
        "field",
        "link",
        "list item",
        "menu item",
        "radio button",
        "slider",
        "tab",
        "tree item",
        "cell",
        "split button",
    }
)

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
    "open a new tab": "key ctrl+t",
    "close tab": "key ctrl+w",
    "close this tab": "key ctrl+w",
    "close that tab": "key ctrl+w",
    "close the tab": "key ctrl+w",
    "reopen tab": "key ctrl+shift+t",
    "reopen closed tab": "key ctrl+shift+t",
    "next tab": "key ctrl+tab",
    "previous tab": "key ctrl+shift+tab",
    "prev tab": "key ctrl+shift+tab",
    "refresh": "key ctrl+r",
    "reload": "key ctrl+r",
    "refresh page": "key ctrl+r",
    "refresh the page": "key ctrl+r",
    "reload page": "key ctrl+r",
    "reload the page": "key ctrl+r",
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


_LEADING_CONTROL_FILLER = re.compile(
    r"^(?:(?:uh+|um+|uhm+|er+m?|ah+|eh+|hm+|mm+|oh|okay|ok|alright|all right|"
    r"got it|now|just|please)[\s,.!?-]+)+",
    re.IGNORECASE,
)


def _clean_phrase(text: str) -> str:
    s = re.sub(r"[.,!?;:]+$", "", (text or "").strip())
    s = _LEADING_CONTROL_FILLER.sub("", s)
    s = re.sub(r"\s+please$", "", s, flags=re.IGNORECASE)
    return " ".join(s.lower().split())


def direct_step(request: str, original: str = "") -> str | None:
    """Return an `ACTION do:` argument string if the voice command can execute locally without
    the LLM, else None."""
    norm = _clean_phrase(request)
    if not norm:
        return None

    shortcut = _SHORTCUTS.get(norm)
    if shortcut is not None:
        return shortcut

    m = _SCREEN_NAV.match(norm)
    if m:
        target = (
            m.group("after") or m.group("before") or m.group("rel") or m.group("bare") or ""
        ).strip()
        if target and target not in _NON_MONITOR_TARGETS and " and " not in f" {target} ":
            return f"screen {target}"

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

    src = _LEADING_CONTROL_FILLER.sub("", (original or request or "").strip()).strip()
    m = _TYPE.match(src)
    if m:
        body = m.group(1).strip()
        low_body = _clean_phrase(body)
        if not low_body or low_body in _PRONOUN_ONLY:
            return None
        if _TYPE_TARGET.search(body):
            return None
        return f"type | {body}"

    return None


def direct_element_step(request: str, elements) -> str | None:
    """Match an unambiguous 'click <name>' against fresh UIA elements (exact single match only)."""
    if elements is None or not getattr(elements, "items", None):
        return None
    norm = _clean_phrase(request)
    m = _CLICK_ELEMENT.match(norm)
    if not m:
        return None
    raw_verb = m.group(1).lower().replace("-", " ")
    target = " ".join(m.group(2).lower().split())
    if not target or target in _PRONOUN_ONLY or _SPATIAL_OR_MULTI.search(target):
        return None
    matches = [
        e
        for e in elements.items
        if e.kind in _CLICKABLE_KINDS and " ".join(e.name.lower().split()) == target
    ]
    if len(matches) != 1:
        return None
    hit = matches[0]
    verb = "double" if "double" in raw_verb else "right" if "right" in raw_verb else "click"
    return f"{verb} #{hit.number} | {hit.name}"


def direct_steps(request: str, original: str = "", elements=None) -> list[str] | None:
    """Return one or more `ACTION do:` steps when the entire utterance can run locally without
    the LLM (including compound commands like 'select all and copy' or 'type hi and press enter'),
    else None."""
    src = (original or request or "").strip()
    parts_orig = _STEP_SPLIT.split(src)
    if 1 < len(parts_orig) <= 4:
        steps: list[str] = []
        for idx, part in enumerate(parts_orig):
            p_norm = _clean_phrase(part)
            one = direct_step(p_norm, part)
            if one is None and idx == len(parts_orig) - 1:
                one = direct_element_step(p_norm, elements)
            if one is None or (idx > 0 and one.startswith("type |")) or one.startswith("screen "):
                steps = []
                break
            steps.append(one)
        if steps:
            return steps
    single = direct_step(request, original) or direct_element_step(request, elements)
    return [single] if single is not None else None

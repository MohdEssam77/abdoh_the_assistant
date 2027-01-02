"""Every keyboard shortcut, and yours (ABDOH_EPIC_27.md, story 351).

`shortcuts.json` in an app's folder has only what you changed: {"version": 1, "keys": {"terminal":
"ctrl+j", "quote": ""}} ("" : no keys). What a window's own shortcuts do is in its page
(web/keys.js); the apps' tables here know what they're called, so they can be changed by voice too
and no two get the same keys. The ones that work in every app are Windows' hotkeys (win_events.py).

Keys are written like the page writes them: "ctrl+alt+shift+k", in this order.
"""

from __future__ import annotations

import json
import logging
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from abdoh_core.files import read_saved, write_atomic
from abdoh_core.layout_words import find_said
from abdoh_core.win_events import MODIFIERS, parse_hotkey

log = logging.getLogger(__name__)

FILE = "shortcuts.json"
VERSION = 1
MOST = 300
UNDOS = 20
ORDER = ("ctrl", "alt", "shift", "win")
SAME = {"control": "ctrl", "strg": "ctrl", "option": "alt", "escape": "esc", "return": "enter",
        "plus": "+", "minus": "-", "comma": ",", "slash": "/", "del": "delete"}  # fmt: skip
WRITTEN = {"up": "↑", "down": "↓", "left": "←", "right": "→", "-": "−"}
# Every text field needs these.
TEXT_KEYS = {f"ctrl+{k}" for k in "cvxaz"}
WINDOWS_KEYS = {"alt+f4", "alt+tab", "alt+shift+tab", "ctrl+alt+delete", "ctrl+alt+tab"}
NEVER = ("enter", "esc")
PLACES = ("Settings", "My pages")  # groups whose keys work only while you're there
NONE_WORDS = ("none", "off", "no keys", "nothing", "remove")
USUAL_WORDS = ("usual", "default", "reset", "back")


@dataclass(frozen=True)
class Shortcut:
    id: str  # as in the page's table
    group: str
    label: str
    keys: tuple[str, ...]  # the usual ones
    everywhere: bool = False  # works in every app: a Windows hotkey
    fixed: bool = False  # can't be changed
    words: tuple[str, ...] = ()  # what else it's called
    suggest: str = ""  # keys to offer when it has none by itself
    yours: bool = False  # for something you made: only listed once it has keys


def pieces(keys: str) -> tuple[list[str], str]:
    """The modifiers, in our order, and the key."""
    text = "".join(str(keys or "").lower().split())
    key = ""
    if text.endswith("++") or text == "+":
        text, key = text[:-1].rstrip("+"), "+"
    parts = [SAME.get(p, p) for p in text.split("+") if p]
    if not key and parts and parts[-1] not in ORDER:
        key = parts.pop()
    return [m for m in ORDER if m in parts] + [p for p in parts if p not in ORDER], key


def plain(keys: str) -> str:
    """However it's written ("Control + Shift+K"): "ctrl+shift+k"."""
    mods, key = pieces(keys)
    return "+".join([*mods, key]) if key else ""


def written(keys: str) -> str:
    """As it's on the keys: Ctrl+Shift+K."""
    mods, key = pieces(keys)
    return "+".join(WRITTEN.get(p, p[:1].upper() + p[1:]) for p in (*mods, key) if p)


def why_not(keys: str, everywhere: bool = False) -> str:
    """Why these keys can't be a shortcut, or ""."""
    mods, key = pieces(keys)
    keys = plain(keys)
    f_key = key[:1] == "f" and key[1:].isdigit()
    if not key or any(m not in MODIFIERS for m in mods):
        return "Press a key together with Ctrl or Alt."
    if key in NEVER or keys in ("tab", "shift+tab"):
        return f"{written(keys)} always stays as it is."
    if keys in TEXT_KEYS:
        return f"{written(keys)} is for text: copy, paste, undo."
    if keys in WINDOWS_KEYS or ("win" in mods and not everywhere):
        return f"Windows keeps {written(keys)} for itself."
    if not f_key and not {"ctrl", "alt", "win"} & set(mods):
        return "It needs Ctrl or Alt, so normal typing isn't taken."
    if everywhere:
        if not mods:
            return "One that works in every app needs Ctrl, Alt or Shift too."
        try:
            parse_hotkey(keys)
        except ValueError:
            return "In every app it can be a letter, a number, an F-key, Space or an arrow."
    return ""


def writes(keys: str) -> str:
    """What these keys type on a keyboard of this PC: Ctrl+Alt is AltGr, so on a German one
    Ctrl+Alt+Q is @. "" when they type nothing."""
    mods, _ = pieces(keys)
    if sys.platform != "win32" or not {"ctrl", "alt"} <= set(mods):
        return ""
    try:
        _, key = parse_hotkey(plain(keys))
        return _typed(key, "shift" in mods)
    except ValueError:
        return ""
    except Exception:
        log.debug("Couldn't ask Windows what %s types", keys, exc_info=True)
        return ""


def _typed(key: int, shift: bool) -> str:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32")
    user32.GetKeyboardLayoutList.argtypes = [ctypes.c_int, ctypes.POINTER(wintypes.HKL)]
    user32.MapVirtualKeyExW.argtypes = [wintypes.UINT, wintypes.UINT, wintypes.HKL]
    user32.ToUnicodeEx.argtypes = [wintypes.UINT, wintypes.UINT, ctypes.c_char_p, wintypes.LPWSTR,
                                   ctypes.c_int, wintypes.UINT, wintypes.HKL]  # fmt: skip
    layouts = (wintypes.HKL * 32)()
    count = user32.GetKeyboardLayoutList(32, layouts)
    held = bytearray(256)
    for vk in (0x11, 0xA2, 0x12, 0xA5, *((0x10, 0xA0) if shift else ())):  # Ctrl, AltGr, Shift
        held[vk] = 0x80
    for layout in layouts[:count]:
        text = ctypes.create_unicode_buffer(8)
        # 4: only ask, so an accent waiting for its letter keeps waiting
        got = user32.ToUnicodeEx(key, user32.MapVirtualKeyExW(key, 0, layout), bytes(held), text,
                                 8, 4, layout)  # fmt: skip
        if got and text.value.strip() and text.value.isprintable():
            return text.value[:1]
    return ""


class ShortcutStore:
    """An app's shortcuts.json. One for each app folder (`of`)."""

    _shared: dict[str, ShortcutStore] = {}
    _shared_lock = threading.Lock()

    def __init__(self, app_dir: Path) -> None:
        self.path = Path(app_dir) / FILE
        self._lock = threading.RLock()

    @classmethod
    def of(cls, app_dir: Path) -> ShortcutStore:
        key = str(Path(app_dir).resolve()).casefold()
        with cls._shared_lock:
            return cls._shared.setdefault(key, cls(app_dir))

    def own(self) -> dict[str, str]:
        """What you changed; a missing or damaged file: nothing."""
        found = read_saved(self.path)
        keys = found.get("keys") if isinstance(found, dict) else None
        if not isinstance(keys, dict):
            return {}
        return {str(k): plain(v) for k, v in list(keys.items())[:MOST] if isinstance(v, str)}

    def save(self, changes: dict[str, str | None]) -> dict[str, str]:
        """None: as usual again."""
        with self._lock:
            own = {**self.own(), **changes}
            own = {k: v for k, v in own.items() if v is not None}
            text = json.dumps({"version": VERSION, "keys": own}, ensure_ascii=False, indent=1)
            write_atomic(self.path, text + "\n")
            return own

    def rename(self, old: str, new: str) -> None:
        """What has those keys is called something else now."""
        with self._lock:
            own = self.own()
            if old != new and old in own:
                self.save({old: None, new: own[old]})


class ShortcutBook:
    """All shortcuts of an app, as they are now, and changing one.

    `table()`: all there are. `listen(changed)`: Windows' hotkeys with these changed ones; it
    gives {id: why not}. `kept`: keys that live in the settings instead ({id: (read, write)}).
    `changed(view)`: told after each change."""

    def __init__(
        self,
        app_dir: Path,
        table: Callable[[], list[Shortcut]],
        listen: Callable[[dict[str, str]], dict[str, str]] = lambda changed: {},
        kept: dict[str, tuple[Callable[[], str], Callable[[str], None]]] | None = None,
        changed: Callable[[dict], None] = lambda view: None,
    ) -> None:
        self.store = ShortcutStore.of(app_dir)
        self.table = table
        self.listen = listen
        self.kept = kept or {}
        self.changed = changed
        self._undo: list[dict[str, str | None]] = []
        self._lock = threading.RLock()

    def _keys(self, one: Shortcut, own: dict[str, str]) -> tuple[str, ...]:
        if one.id in self.kept:
            keys = plain(self.kept[one.id][0]())
            return (keys,) if keys else ()
        if one.fixed or one.id not in own:
            return one.keys
        return (own[one.id],) if own[one.id] else ()

    def keys(self, name: str) -> tuple[str, ...]:
        one = next((s for s in self.table() if s.id == name), None)
        return self._keys(one, self.store.own()) if one else ()

    def everywhere(self) -> dict[str, str]:
        """The ones for Windows: {id: keys}."""
        own = self.store.own()
        found = {s.id: self._keys(s, own) for s in self.table() if s.everywhere}
        return {name: keys[0] for name, keys in found.items() if keys}

    def view(self) -> dict:
        """What the page gets: its own shortcuts it knows itself."""
        own = self.store.own()
        return {
            "own": own,
            "everywhere": [
                {"id": s.id, "group": s.group, "label": s.label, "keys": self._keys(s, own),
                 "usual": s.keys, "suggest": s.suggest}
                for s in self.table() if s.everywhere and (not s.yours or s.id in own)
            ],
        }  # fmt: skip

    def set(
        self, name: str, keys: str | None, sure: bool = False, new_one: Shortcut | None = None
    ) -> dict:
        """New keys for one ("": none, None: the usual). {"ok": True, ...view}, or {"ok": False,
        "error"}, or {"ok": False, "ask"}: a question, and then again with `sure`. `new_one`:
        only whether something that isn't saved yet can have them."""
        with self._lock:
            table, own = self.table(), self.store.own()
            one = next((s for s in table if s.id == name), new_one)
            if one is None or one.fixed:
                return {"ok": False, "error": "That one can't be changed."}
            if keys and one.keys == (plain(keys),):
                keys = None  # the usual ones
            new = one.keys if keys is None else (plain(keys),) if keys else ()
            if keys is not None and keys and (error := why_not(keys, one.everywhere)):
                return {"ok": False, "error": error}
            before = self._keys(one, own)
            if new == before and (keys is None) == (name not in own):
                return {"ok": True, **self.view()}
            others = [s for s in table if s is not one and self._clash(one, new, s, own)]
            ask = [f"{written(k)} is “{s.label}”." for s in others for k in new
                   if k in self._keys(s, own)]  # fmt: skip
            if fixed := next((s for s in others if s.fixed), None):
                return {"ok": False, "error": f"{written(new[0])} stays “{fixed.label}”."}
            if keys and new != before:
                if letter := writes(new[0]):
                    ask.append(f"{written(new[0])} types {letter} on your keyboard.")
                mods, key = pieces(new[0])
                if one.everywhere and mods == ["ctrl"] and len(key) == 1:
                    ask.append(f"{written(new[0])} then stops working in all other apps.")
            if ask and not sure:
                return {"ok": False, "ask": " ".join([*ask, "Use it for this instead?"])}
            if new_one is not None:
                return {"ok": True}
            changes: dict[str, str | None] = {name: None if keys is None else "".join(new[:1])}
            for s in others:
                left = [k for k in self._keys(s, own) if k not in new]
                changes[s.id] = left[0] if left else ""
            for s in (one, *others):  # yours without keys: like before it had some
                if s.yours and not changes[s.id]:
                    changes[s.id] = None
            if error := self._keep(changes, {s.id: s for s in table}, own):
                return {"ok": False, "error": error}
            return {"ok": True, **self.view()}

    def _clash(self, one: Shortcut, keys: tuple[str, ...], other: Shortcut, own) -> bool:
        """The search of Settings has the keys of the search in a chat: only one is ever there."""
        apart = one.group != other.group and (one.group in PLACES or other.group in PLACES)
        if apart and not (one.everywhere or other.everywhere):
            return False
        there = self._keys(other, own)
        if not set(keys) & set(there):
            return False
        return not (set(one.keys) & set(other.keys) & set(keys))  # usually the same ones

    def _keep(self, changes: dict[str, str | None], table: dict[str, Shortcut], own) -> str:
        """Try the hotkeys first, then keep them. Why not, or ""."""
        real = {n: "".join(table[n].keys[:1]) if k is None else k for n, k in changes.items()}
        hotkeys = {n: k for n, k in real.items() if table[n].everywhere}
        if hotkeys:
            errors = self.listen(hotkeys)
            if error := next((errors[n] for n in hotkeys if n in errors), ""):
                self.listen({})  # as they were
                return error
        self._undo = [
            *self._undo,
            {n: "".join(self._keys(table[n], own)[:1]) if n in self.kept else own.get(n)
             for n in changes},
        ][-UNDOS:]  # fmt: skip
        self._write(changes, real)
        return ""

    def _write(self, changes: dict[str, str | None], real: dict[str, str]) -> None:
        for name in self.kept.keys() & changes.keys():
            self.kept[name][1](real[name])
        if rest := {n: k for n, k in changes.items() if n not in self.kept}:
            self.store.save(rest)
        self.tell()

    def refresh(self) -> None:
        """What you made changed: a new name, gone, or back. (Their ids have a ":".)"""
        if any(":" in name for name in self.store.own()):
            self.listen({})
            self.tell()

    def tell(self) -> None:
        try:
            self.changed(self.view())
        except Exception:
            log.exception("Couldn't tell the page about its shortcuts")

    def undo(self) -> bool:
        with self._lock:
            if not self._undo:
                return False
            *self._undo, changes = self._undo
            table = {s.id: s for s in self.table()}
            changes = {n: k for n, k in changes.items() if n in table}
            real = {n: "".join(table[n].keys[:1]) if k is None else k for n, k in changes.items()}
            self._write(changes, real)
            self.listen({})
            return True

    # ----- by voice -----

    def do(self, line: str, sure: bool = False) -> tuple[str, str]:
        """`terminal | ctrl+j`, `terminal | usual`, `terminal | none`, `undo`. ("done", what it
        is now), ("ask", the question) or ("no", why not)."""
        what, keys = ([p.strip() for p in str(line).split("|")] + [""] * 2)[:2]
        if what.lower() == "undo":
            return ("done", "") if self.undo() else ("no", "There's no shortcut to put back.")
        table = [s for s in self.table() if not s.fixed]
        name = find_said(what, [(s.id, s.label) for s in table]) or next(
            (s.id for s in table if what.casefold() in s.words), None
        )
        if name is None:
            return "no", f"I don't know a shortcut for {what or 'that'}."
        label = next(s.label for s in table if s.id == name)
        if not keys:
            now = " or ".join(written(k) for k in self.keys(name))
            return "done", f"{label}: {now or 'no keys yet'}."
        wanted = keys.lower()
        told = self.set(
            name, None if wanted in USUAL_WORDS else "" if wanted in NONE_WORDS else keys, sure
        )
        if not told["ok"]:
            return ("ask", told["ask"]) if "ask" in told else ("no", told["error"])
        now = " or ".join(written(k) for k in self.keys(name))
        return "done", f"{label}: {now or 'no keys now'}."

    def for_ai(self) -> str:
        """What there is to change, in one line; without the keys: they change."""
        return "; ".join(f"{s.id} ({s.label})" for s in self.table() if not s.fixed and not s.yours)

"""Your layout: the order of pages, cards, buttons and lists, and what you hid (ABDOH_EPIC_26.md).

Kept in `layout.json` beside the settings, one per app, only for the places you changed:

    {"version": 1, "places": {"sidebar": {"order": ["home", "modes"], "hidden": ["lamps"]}}}

`names` are your own names for things ({"modes": "Scenes"}). A place can have `zones` too (the two
sides of Codoh's message box: {"left": [...]}) and `options` (how a list is sorted). It's only how
things are shown: files that mean something by their order (commands.yaml) are never rewritten for
it. The page's side is web/arrange.js, which has the same `arranged`.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable, Iterable
from pathlib import Path

from abdoh_core.files import read_saved, write_atomic

log = logging.getLogger(__name__)

FILE = "layout.json"
VERSION = 1
MOST_NAMES = 500  # in one place
MOST_PLACES = 100
MOST_OPTIONS = 100  # of one place
LONGEST = 300  # letters of a name (a project's is its folder)
LONGEST_OWN = 60  # letters of a name you gave something
UNDOS = 50


def _names(found) -> list[str]:
    """A list of names as the page or a file gives it: text only, each once."""
    if not isinstance(found, list | tuple):
        return []
    kept = (n for n in found if isinstance(n, str) and n and len(n) <= LONGEST)
    return list(dict.fromkeys(kept))[:MOST_NAMES]


def _own_names(found) -> dict[str, str]:
    """What you call things: {name: your name for it}, on one line, none empty."""
    if not isinstance(found, dict):
        return {}
    kept = {
        k: " ".join(v.split())[:LONGEST_OWN].strip()
        for k, v in list(found.items())[:MOST_NAMES]
        if isinstance(k, str) and 0 < len(k) <= LONGEST and isinstance(v, str)
    }
    return {k: v for k, v in kept.items() if v}


def clean(value) -> dict:
    """One place's layout, whatever it was given as. {}: nothing changed there."""
    if not isinstance(value, dict):
        return {}
    done: dict = {}
    for key in ("order", "hidden"):
        if names := _names(value.get(key)):
            done[key] = names
    if own := _own_names(value.get("names")):
        done["names"] = own
    zones = value.get("zones")
    if isinstance(zones, dict):
        done["zones"] = {str(k)[:40]: _names(v) for k, v in list(zones.items())[:10]}
    options = value.get("options")
    if isinstance(options, dict):
        plain = {
            str(k)[:40]: v if isinstance(v, bool) else str(v)[:LONGEST]
            for k, v in list(options.items())[:MOST_OPTIONS]
            if isinstance(v, bool | str)
        }
        if plain:
            done["options"] = plain
    return done


def arranged(order: Iterable[str], names: Iterable[str], new_last: bool = False) -> list[str]:
    """`names` (all there are, in the usual order) as `order` has them. One that isn't in it (new
    in this version) goes after its usual neighbour, or to the end (`new_last`: your own lists)."""
    names = list(dict.fromkeys(names))
    there = set(names)
    done = [n for n in dict.fromkeys(order) if n in there]
    if new_last:
        return done + [n for n in names if n not in set(done)]
    for i, name in enumerate(names):
        if name in done:
            continue
        before = next((n for n in reversed(names[:i]) if n in done), None)
        done.insert(done.index(before) + 1 if before is not None else 0, name)
    return done


def in_zones(saved, usual: dict[str, Iterable[str]]) -> dict[str, list[str]]:
    """The sides of a place ({"left": [...], "menu": [...]}) as you arranged them; a new thing
    goes where it usually is (the same as `inZones` in web/arrange.js)."""
    saved = saved if isinstance(saved, dict) else {}
    known = {name for names in usual.values() for name in names}
    used: set[str] = set()
    done: dict[str, list[str]] = {}
    for zone in usual:
        done[zone] = [n for n in dict.fromkeys(saved.get(zone) or []) if n in known - used]
        used.update(done[zone])
    for zone, names in usual.items():
        names = list(names)
        for i, name in enumerate(names):
            if name in used:
                continue
            before = next((n for n in reversed(names[:i]) if n in done[zone]), None)
            done[zone].insert(done[zone].index(before) + 1 if before is not None else 0, name)
            used.add(name)
    return done


def _keep_away(new: dict, old: dict) -> dict:
    """What isn't there just now (a lamp that's off, a connector being reconnected) keeps its
    place: the page only knows the names it shows."""
    was = old.get("order") or []
    shown = new.get("order") or []
    if not shown:
        return new
    here = set(shown)
    order = list(shown)
    for i, name in enumerate(was):
        if name not in here and len(order) < MOST_NAMES:
            before = next((n for n in reversed(was[:i]) if n in order), None)
            order.insert(order.index(before) + 1 if before is not None else 0, name)
    new = {**new, "order": order}
    away = [n for n in old.get("hidden") or [] if n not in here]
    if hidden := _names([*(new.get("hidden") or []), *away]):
        new["hidden"] = hidden
    return new


class LayoutStore:
    """An app's layout.json. One for each app folder (`of`): the window, the phone and the voice
    change the same one. `changed`: called with `view()` after each change."""

    _shared: dict[str, LayoutStore] = {}
    _shared_lock = threading.Lock()

    def __init__(self, app_dir: Path) -> None:
        self.path = Path(app_dir) / FILE
        self.changed: Callable[[dict], None] | None = None
        self._lock = threading.RLock()
        self._undo: list[tuple[str, dict]] = []  # (place, how it was); "" : all places
        self._turn = 0  # changes since the start: the page leaves out news older than what it has

    @classmethod
    def of(cls, app_dir: Path) -> LayoutStore:
        key = str(Path(app_dir).resolve()).casefold()
        with cls._shared_lock:
            if key not in cls._shared:
                cls._shared[key] = cls(app_dir)
            return cls._shared[key]

    def places(self) -> dict[str, dict]:
        """Every place you changed. A missing or damaged file: none, the usual layout."""
        found = read_saved(self.path)
        places = found.get("places") if isinstance(found, dict) else None
        if not isinstance(places, dict):
            return {}
        cleaned = {str(k): clean(v) for k, v in list(places.items())[:MOST_PLACES]}
        return {k: v for k, v in cleaned.items() if v}

    def view(self) -> dict:
        """What the page gets."""
        with self._lock:
            return {"turn": self._turn, "places": self.places()}

    def place(self, place: str) -> dict:
        return self.places().get(place, {})

    def _write(self, places: dict[str, dict]) -> dict[str, dict]:
        text = json.dumps({"version": VERSION, "places": places}, ensure_ascii=False, indent=1)
        write_atomic(self.path, text + "\n")
        self.tell()
        return places

    def tell(self) -> None:
        """It changed: the page gets it."""
        with self._lock:
            self._turn += 1
            if self.changed is not None:
                try:
                    self.changed(self.view())
                except Exception:
                    log.exception("Couldn't tell the page about its new layout")

    def _remember(self, place: str, value: dict) -> None:
        self._undo = [*self._undo, (place, value)][-UNDOS:]

    def save(self, place: str, value) -> dict:
        """A place as it's arranged now (`None` or {}: as usual again). What it became."""
        place = str(place or "")[:80]
        if not place:
            return {}
        with self._lock:
            places = self.places()
            old = places.get(place, {})
            new = clean(value)
            new = _keep_away(new, old) if new else new
            if new == old:
                return old
            if place not in places and len(places) >= MOST_PLACES:
                return old
            self._remember(place, old)
            places = {k: v for k, v in places.items() if k != place}
            self._write({**places, **({place: new} if new else {})})
            return new

    def change(self, place: str, how: Callable[[dict], dict]) -> dict:
        """A place as `how` makes it of what it is now, with nothing else in between."""
        with self._lock:
            return self.save(place, how(self.place(place)))

    def reset(self, place: str = "") -> bool:
        """The usual layout again, of one place or of all. False: it was already."""
        with self._lock:
            places = self.places()
            if place:
                if place not in places:
                    return False
                self.save(place, None)
                return True
            if not places:
                return False
            self._remember("", places)
            self._write({})
            return True

    def undo(self) -> bool:
        """Take back the last change. False: there's none since the app started."""
        with self._lock:
            if not self._undo:
                return False
            *self._undo, (place, value) = self._undo
            if not place:
                self._write(value)
                return True
            places = {k: v for k, v in self.places().items() if k != place}
            self._write({**places, **({place: value} if value else {})})
            return True

    # ----- one change, as said by voice -----

    def _with(self, place: str, names: list[str], new_last: bool = False) -> tuple[dict, list[str]]:
        value = self.place(place)
        return dict(value), arranged(value.get("order") or [], names, new_last)

    def move(self, place: str, names: list[str], name: str, to: str, other: str = "",
             new_last: bool = False) -> bool:  # fmt: skip
        """`name` goes "before" or "after" `other`, "up" or "down" one, "first" or "last".
        `names`: all that are there, in the usual order. False: it's there already, or unknown."""
        with self._lock:
            value, order = self._with(place, names, new_last)
            if name not in order or (to in ("before", "after") and other not in order):
                return False
            was = list(order)
            at = order.index(name)
            order.remove(name)
            if to in ("before", "after"):
                if name == other:
                    return False
                at = order.index(other) + (to == "after")
            else:
                at = {"first": 0, "last": len(order), "up": max(0, at - 1)}.get(to, at + 1)
            order.insert(at, name)
            if order == was:
                return False
            self.save(place, {**value, "order": order})
            return True

    def hide(self, place: str, names: list[str], name: str, hidden: bool = True) -> bool:
        """Hide one, or show it again. False: it is already."""
        with self._lock:
            value, order = self._with(place, names)
            away = list(value.get("hidden") or [])
            if name not in order or (name in away) == hidden:
                return False
            away = [*away, name] if hidden else [n for n in away if n != name]
            self.save(place, {**value, "order": order, "hidden": away})
            return True

    def call(self, place: str, name: str, own: str) -> bool:
        """Your own name for something in a place ("": the usual one). False: it's that already."""
        with self._lock:
            value = dict(self.place(place))
            names = {k: v for k, v in value.pop("names", {}).items() if k != name}
            names |= _own_names({name: own})
            if names == self.place(place).get("names", {}):
                return False
            self.save(place, {**value, "names": names})
            return True

    def rename(self, place: str, old: str, new: str) -> None:
        """Something of yours got another name: it stays where you put it."""
        with self._lock:
            places = self.places()
            value = places.get(place)
            if not value or old == new or not new:
                return
            swapped = {
                k: [new if n == old else n for n in v] if isinstance(v, list) else v
                for k, v in value.items()
            }
            if swapped != value:
                self._write({**places, place: clean(swapped)})

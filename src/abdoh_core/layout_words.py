"""Your layout by voice (ABDOH_EPIC_26.md, story 341 and 344): "put Modes above Browser", "hide
the Run button", "what have I hidden?", for both apps.

An AI writes one line, `LayoutWords.do` changes the app's `LayoutStore` and says what to say:

    move | sidebar | Modes | before Browser     (after ..., up, down, first, last, and in a bar
                                                 with two sides: left, right)
    hide | sidebar | Lamps                      (or show)
    rename | sidebar | Modes | Scenes           (without a new name: the usual one again)
    reset | sidebar                             (reset | everything asks first)
    start | sidebar | Connectors                (an option of a place: which page opens first)
    colours | look | Ocean                      (or #3a6cf0, where a place takes a colour)
    text | look | up                            (or down: one step of an option that has steps)
    undo
    hidden                                      (what's hidden, said in words)
"""

from __future__ import annotations

import difflib
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace

from abdoh_core.layout import LayoutStore, in_zones

COLOUR = re.compile(r"#[0-9a-fA-F]{6}")
EVERYTHING = ("everything", "all", "whole window", "window")


class LayoutError(ValueError):
    """Why it couldn't be arranged like that; the message is for people."""


class AskFirstError(Exception):
    """Resetting everything: the app asks before it calls `LayoutWords.reset_all`."""


@dataclass(frozen=True)
class Place:
    id: str  # as in layout.json
    title: str  # as it's said: "the sidebar"
    items: tuple[tuple[str, str], ...]  # (name, what it's called), in the usual order
    hide: bool = True  # its things can be hidden
    fixed: frozenset[str] = frozenset()  # these can't
    least: int = 0  # so many stay shown
    new_last: bool = False  # a list of yours: new ones go to the end
    zones: dict[str, tuple[str, ...]] = field(default_factory=dict)  # sides, with their usual names
    menu: str = ""  # the side that hiding moves to
    options: dict[str, tuple[tuple[str, str], ...]] = field(default_factory=dict)  # name: choices
    own_colour: str = ""  # the option that takes any colour too (kept as "own")
    steps: tuple[str, ...] = ()  # options whose choices go from less to more: up, down
    usual: dict[str, str] = field(default_factory=dict)  # what such an option is by itself
    words: tuple[str, ...] = ()  # other names of the place
    renames: tuple[str, ...] | bool = ()  # these can get a name of your own (True: all of them)
    own: dict[str, str] = field(default_factory=dict)  # the names you gave

    def names(self) -> list[str]:
        return [name for name, _ in self.items]

    def label(self, name: str) -> str:
        return self.own.get(name) or dict(self.items).get(name, name)

    def said(self) -> list[tuple[str, str]]:
        """What a thing may be called: your own name first, and the usual one."""
        return [*self.own.items(), *self.items]


def _plain(text: str) -> str:
    text = re.sub(r"[^\w\s.+-]", " ", str(text).casefold().replace("_", " "))
    words = [w for w in text.split() if w not in ("the", "my", "your", "page", "card", "button")]
    return " ".join(words) or " ".join(text.split())


def find_said(said: str, choices: Iterable[tuple[str, str]]) -> str | None:
    """The one that's meant: by its name or what it's called, a little misheard too."""
    choices = list(choices)
    wanted = _plain(said)
    if not wanted:
        return None
    for name, label in choices:
        if wanted in (_plain(name), _plain(label)):
            return name
    starts = [n for n, label in choices if _plain(label).startswith(wanted)]
    if len(starts) == 1:
        return starts[0]
    near = {_plain(label): name for name, label in choices}
    close = difflib.get_close_matches(wanted, near, n=1, cutoff=0.8)
    return near[close[0]] if close else None


def _and(names: list[str]) -> str:
    return ", ".join(names[:-1]) + f" and {names[-1]}" if len(names) > 1 else "".join(names)


class LayoutWords:
    def __init__(self, store: LayoutStore, places: Callable[[], list[Place]]) -> None:
        self.store = store
        self.usual_places = places

    def places(self) -> list[Place]:
        """The places, with your own names for what's in them."""
        kept = self.store.places()
        found = []
        for place in self.usual_places():
            own = kept.get(place.id, {}).get("names", {})
            own = {name: own[name] for name in place.names() if name in own}
            found.append(replace(place, own=own) if own else place)
        return found

    # ----- which place, which thing -----

    def _place(self, said: str) -> Place | None:
        wanted = _plain(said)
        for place in self.places():
            if wanted in {_plain(w) for w in (place.id, place.title, *place.words)}:
                return place
        return None

    def _thing(self, where: str, what: str) -> tuple[Place, str]:
        """The place and the thing in it. A wrong place is forgiven when only one has it."""
        place = self._place(where)
        if place is not None:
            name = find_said(what, place.said())
            if name is not None:
                return place, name
        found = [(p, find_said(what, p.said())) for p in self.places()]
        there = [(p, name) for p, name in found if name is not None]
        exact = [(p, n) for p, n in there if _plain(what) in (_plain(n), _plain(p.label(n)))]
        for found in (exact, there):
            if len(found) == 1:
                return found[0]
        if place is not None:
            raise LayoutError(f"There's no {what} in {place.title}.")
        raise LayoutError(f"I don't know where {what or 'that'} is.")

    # ----- how it is -----

    def _zones(self, place: Place) -> dict[str, list[str]]:
        return in_zones(self.store.place(place.id).get("zones"), place.zones)

    def hidden(self, place: Place) -> list[str]:
        if place.zones:
            # what's in the menu by itself wasn't hidden by you
            usual = place.zones.get(place.menu, ())
            return [n for n in self._zones(place).get(place.menu, []) if n not in usual]
        away = self.store.place(place.id).get("hidden", [])
        return [n for n in place.names() if n in away]

    def say_hidden(self) -> str:
        said = [
            f"{_and([p.label(n) for n in names])} in {p.title}"
            for p in self.places()
            if (names := self.hidden(p))
        ]
        return f"Hidden: {'; '.join(said)}." if said else "Nothing is hidden."

    # ----- one line -----

    def do(self, line: str) -> str:
        """Do what one line asks. "" when it's done, else what to say (`hidden`: the answer).
        Raises LayoutError (it couldn't) or AskFirstError (resetting everything)."""
        what, where, thing, to = ([p.strip() for p in str(line).split("|")] + [""] * 4)[:4]
        what = what.lower()
        if what == "hidden":
            return self.say_hidden()
        if what == "undo":
            if not self.store.undo():
                raise LayoutError("There's nothing to undo in the layout.")
            return ""
        if what == "reset":
            return self._reset(where)
        if what in ("hide", "show"):
            return self._hide(*self._thing(where, thing), hidden=what == "hide")
        if what == "move":
            return self._move(*self._thing(where, thing), to)
        if what == "rename":
            return self._rename(*self._thing(where, thing), to)
        return self._option(what, where, thing)

    def reset_all(self) -> str:
        return "Everything is back to the usual layout." if self.store.reset() else "It already is."

    def _reset(self, where: str) -> str:
        place = self._place(where)
        if place is None:
            if _plain(where) not in EVERYTHING:
                raise LayoutError(f"I can't arrange {where or 'that'}.")
            if not self.store.places():
                raise LayoutError("Everything is as usual already.")
            raise AskFirstError
        if not self.store.reset(place.id):
            raise LayoutError(f"{_cap(place.title)} is as usual already.")
        return ""

    def _option(self, option: str, where: str, value: str) -> str:
        place = self._place(where)
        if place is None or option not in place.options:
            raise LayoutError("I can't arrange it like that.")
        now = self.store.place(place.id)
        options = now.get("options", {})
        choices = place.options[option]
        new = {}
        if option == place.own_colour and COLOUR.fullmatch(value):
            found, new = "own", {"own": value.lower()}
        elif option in place.steps and value.lower() in ("up", "down"):
            names = [name for name, _ in choices]
            usual = place.usual.get(option, names[0])
            now_is = options[option] if options.get(option) in names else usual
            at = names.index(now_is) + (1 if value.lower() == "up" else -1)
            if not 0 <= at < len(names):
                raise LayoutError(f"That's as far as it goes: {dict(choices)[now_is]}.")
            found = names[at]
        else:
            found = find_said(value, choices)
        if found is None:
            raise LayoutError(f"I can't do that with {value or 'nothing'}.")
        self.store.save(place.id, {**now, "options": {**options, option: found, **new}})
        return ""

    def _hide(self, place: Place, name: str, hidden: bool) -> str:
        label = place.label(name)
        if hidden and name in place.fixed:
            raise LayoutError(f"{label} always stays.")
        if place.zones:
            return self._to_zone(place, name, place.menu if hidden else self._side(place, name))
        away = self.hidden(place)
        if hidden:
            if not place.hide:
                raise LayoutError(
                    f"{_cap(place.title)} can be reordered, but nothing in it hidden."
                )
            if place.least and len(place.items) - len(away) <= place.least and name not in away:
                raise LayoutError(f"One always stays, so I left {label} there.")
        if not self.store.hide(place.id, place.names(), name, hidden):
            raise LayoutError(f"{label} {'is hidden' if hidden else 'shows'} already.")
        return ""

    def _rename(self, place: Place, name: str, own: str) -> str:
        if place.renames is not True and name not in (place.renames or ()):
            raise LayoutError(f"{place.label(name)} can't get another name.")
        usual = dict(place.items)[name]
        if not self.store.call(place.id, name, "" if own.strip() == usual else own):
            raise LayoutError(f"It's called {place.label(name)} already.")
        return ""

    def _side(self, place: Place, name: str) -> str:
        """The side a thing of the menu comes back to."""
        sides = [z for z in place.zones if z != place.menu]
        return next((z for z in sides if name in place.zones[z]), sides[0])

    def _to_zone(self, place: Place, name: str, zone: str, at: int | None = None) -> str:
        now = self._zones(place)
        new = {z: [n for n in names if n != name] for z, names in now.items()}
        if at is None:
            at = len(new[zone])
            if zone == place.menu:  # at the top of the menu, after what was hidden before
                usual = place.zones[zone]
                at = next((i for i, n in enumerate(new[zone]) if n in usual), at)
        new[zone].insert(at, name)
        if new == now:
            raise LayoutError(f"{place.label(name)} is there already.")
        self.store.save(place.id, {**self.store.place(place.id), "zones": new})
        return ""

    def _move(self, place: Place, name: str, to: str) -> str:
        words = to.split()
        how = words[0].lower() if words else ""
        how = {"above": "before", "below": "after", "under": "after", "top": "first",
               "bottom": "last"}.get(how, how)  # fmt: skip
        other = ""
        if how in ("before", "after"):
            other = find_said(" ".join(words[1:]), place.said()) or ""
            if not other:
                raise LayoutError(f"There's no {' '.join(words[1:])} in {place.title}.")
        if place.zones:
            return self._move_in_zones(place, name, how, other)
        if how not in ("before", "after", "up", "down", "first", "last"):
            raise LayoutError("Where should it go: before or after which one?")
        if not self.store.move(place.id, place.names(), name, how, other, place.new_last):
            raise LayoutError(f"{place.label(name)} is there already.")
        return ""

    def _move_in_zones(self, place: Place, name: str, how: str, other: str) -> str:
        now = self._zones(place)
        if how in now:
            return self._to_zone(place, name, how)
        zone = next(z for z, names in now.items() if (other or name) in names)
        if zone == place.menu == "away" and how in ("before", "after", "first", "last"):
            # what isn't shown has no place of its own: it's shown there then
            zone, other = self._side(place, name), ""
        rest = [n for n in now[zone] if n != name]
        at = now[zone].index(name) if name in now[zone] else len(rest)
        if other:
            if other == name:
                raise LayoutError(f"{place.label(name)} is there already.")
            at = rest.index(other) + (how == "after")
        elif how in ("first", "last", "up", "down"):
            at = {"first": 0, "last": len(rest), "up": max(0, at - 1)}.get(how, at + 1)
        else:
            raise LayoutError("Where should it go: before or after which one?")
        return self._to_zone(place, name, zone, at)

    # ----- for the AI -----

    def for_ai(self) -> str:
        """The places and their things, as they're called. Without how they are now: it's part of
        the AI's instructions, and those should stay the same."""
        rows = []
        for p in self.usual_places():
            things = "the user's own, by name" if p.new_last else ", ".join(n for _, n in p.items)
            if not p.items and p.options:
                things = "; ".join(
                    f"{name} ({', '.join(label for _, label in choices)})"
                    for name, choices in p.options.items()
                )
            notes = []
            if p.zones:
                notes.append("sides: " + ", ".join(z for z in p.zones if z != p.menu))
            if not p.hide and not p.zones:
                notes.append("move only")
            rows.append(f"- {p.id}: {things}" + (f" ({'; '.join(notes)})" if notes else ""))
        return "\n".join(rows)


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]

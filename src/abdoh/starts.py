"""Commands and modes that start by themselves (ABDOH_EPIC_27.md, story 373): at a time, when an
app opens, when a screen or headphones are connected or gone.

`starts.json` in the app's folder: {"version": 1, "starts": [{"id", "do": {"kind", "name"},
"when": {"kind", ...}, "on"}]}. A mode's own times stay in modes.yaml. A start whose command or
mode is gone stays in the file and does nothing: with Undo it's back too.

What happens in Windows comes in from outside (abdoh/starts_windows.py), so the rules here need
no Windows. Nothing is looked at that no start needs.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from abdoh_core.files import read_saved, write_atomic

log = logging.getLogger(__name__)

FILE = "starts.json"
VERSION = 1
MOST = 100
COMMAND, MODE = "command", "mode"
TIME, APP, SCREEN, SOUND = "time", "app", "screen", "sound"
ONCE_SECONDS = 60.0  # the same start at most this often
DAY_WORDS = {"daily": "every day", "every day": "every day", "weekdays": "on weekdays",
             "weekends": "on weekends"}  # fmt: skip


class StartError(ValueError):
    """It can't be a start; the message is safe to show."""


@dataclass(frozen=True)
class Start:
    id: str
    kind: str  # COMMAND or MODE
    name: str
    when: dict
    on: bool = True
    skip: str = ""  # "Not today": the day it was said

    def as_item(self) -> dict:
        item = {"id": self.id, "do": {"kind": self.kind, "name": self.name}, "when": self.when,
                "on": self.on}  # fmt: skip
        return {**item, "skip": self.skip} if self.skip else item

    @property
    def what(self) -> str:
        return f"{self.name} mode" if self.kind == MODE else self.name

    def view(self) -> dict:
        """For the pages."""
        return {"id": self.id, "kind": self.kind, "name": self.name, "when": self.when,
                "on": self.on, "text": in_words(self.when)}  # fmt: skip


def checked(kind: str, when) -> dict:
    """What a start waits for, tidied up. Raises StartError."""
    when = when if isinstance(when, dict) else {}
    how = when.get("kind")
    if how == TIME:
        if kind == MODE:
            raise StartError("A mode's times are in the mode itself.")
        from abdoh.modes.model import parse_schedule

        at = " ".join(str(when.get("at") or "").lower().split())
        try:
            parse_schedule(at)
        except ValueError as e:
            raise StartError(str(e)) from None
        return {"kind": TIME, "at": at}
    if how == APP:
        app = " ".join(str(when.get("app") or "").split())[:80]
        if not app:
            raise StartError("Which app?")
        until = {"until_closed": True} if kind == MODE and when.get("until_closed") else {}
        return {"kind": APP, "app": app, **until}
    if how in (SCREEN, SOUND):
        found = {"kind": how, "id": str(when.get("id") or "")[:400],
                 "name": " ".join(str(when.get("name") or "").split())[:80]}  # fmt: skip
        if how == SOUND and not found["id"] and not found["name"]:
            raise StartError("Which headphones or speaker?")
        return {**found, "gone": True} if when.get("gone") else found
    raise StartError("It can start at a time, or when an app, a screen or headphones are there.")


def in_words(when: dict) -> str:
    """'when Spotify opens', 'on weekdays at 07:30'."""
    how = when["kind"]
    if how == TIME:
        days, _, at = when["at"].rpartition(" ")
        return f"{DAY_WORDS.get(days) or 'on ' + days} at {at}"
    if how == APP:
        until = ", until it closes" if when.get("until_closed") else ""
        return f"when {when['app']} opens{until}"
    name = when["name"] or ("another screen" if how == SCREEN else "it")
    return f"when {name} is {'disconnected' if when.get('gone') else 'connected'}"


def because(when: dict) -> str:
    """Why it started, for the note: 'Spotify opened'."""
    how = when["kind"]
    if how == TIME:
        return f"it's {when['at'].rpartition(' ')[2]}"
    if how == APP:
        return f"{when['app']} opened"
    name = when["name"] or "another screen"
    return f"{name} was {'disconnected' if when.get('gone') else 'connected'}"


def why_not(command) -> str:
    """Why a command (its name, triggers and actions) can't start by itself, or ""."""
    from abdoh.commands.registry import BUILTIN_PLACEHOLDERS, PLACEHOLDER

    texts = [*(str(arg) for _, arg in command.actions)]
    gaps = {gap for text in texts for gap in PLACEHOLDER.findall(text)} - BUILTIN_PLACEHOLDERS
    if gaps:
        return f"It needs your words ({{{min(gaps)}}}), so it can't start by itself."
    return ""


class StartStore:
    """starts.json. One for each app folder (`of`); read once, then kept."""

    _shared: dict[str, StartStore] = {}
    _shared_lock = threading.Lock()

    def __init__(self, app_dir: Path) -> None:
        self.path = Path(app_dir) / FILE
        self._lock = threading.RLock()
        self._starts: list[Start] | None = None

    @classmethod
    def of(cls, app_dir: Path) -> StartStore:
        key = str(Path(app_dir).resolve()).casefold()
        with cls._shared_lock:
            return cls._shared.setdefault(key, cls(app_dir))

    def all(self) -> list[Start]:
        with self._lock:
            if self._starts is None:
                self._starts = self._read()
            return list(self._starts)

    def read_again(self) -> None:
        with self._lock:
            self._starts = None

    def get(self, start_id: str) -> Start | None:
        return next((s for s in self.all() if s.id == start_id), None)

    def _read(self) -> list[Start]:
        """A missing or damaged file: none. One it can't use is left out."""
        data = read_saved(self.path)
        items = data.get("starts") if isinstance(data, dict) else None
        found = []
        for item in items[:MOST] if isinstance(items, list) else []:
            try:
                found.append(parse(item))
            except StartError as e:
                log.warning("Left out a start: %s", e)
        return found

    def put(self, starts: list[Start]) -> None:
        with self._lock:
            if len(starts) > MOST:
                raise StartError(f"There can be {MOST} starts.")
            if starts == self.all():
                return
            data = {"version": VERSION, "starts": [s.as_item() for s in starts]}
            write_atomic(self.path, json.dumps(data, ensure_ascii=False, indent=1) + "\n")
            self._starts = list(starts)

    def set(self, kind: str, name: str, wanted: list) -> list[Start]:
        """These are the starts of this command or mode from now on ([{"when", "on"?, "id"?}])."""
        with self._lock:
            before = {s.id: s for s in self.all()}
            new = []
            for item in wanted if isinstance(wanted, list) else []:
                one = parse({**item, "do": {"kind": kind, "name": name}}
                            if isinstance(item, dict) else item)  # fmt: skip
                old = before.get(one.id)
                if old is None or not same(old, kind, name):
                    one = replace(one, id=_new_id())
                elif old.when == one.when and one.on:
                    one = replace(one, skip=old.skip)  # still "Not today"
                if all(one.when != other.when for other in new):
                    new.append(one)
            self.put([*(s for s in self.all() if not same(s, kind, name)), *new])
            return new

    def change(self, start_id: str, **fields) -> Start | None:
        with self._lock:
            starts = self.all()
            found = next((s for s in starts if s.id == start_id), None)
            if found is None:
                return None
            new = replace(found, **fields)
            self.put([new if s is found else s for s in starts])
            return new

    def rename(self, kind: str, old: str, new: str) -> None:
        if old != new:
            self.put([replace(s, name=new) if same(s, kind, old) else s for s in self.all()])


def _new_id() -> str:
    return uuid.uuid4().hex[:8]


def same(start: Start, kind: str, name: str) -> bool:
    return start.kind == kind and start.name.casefold() == str(name).casefold()


def parse(item) -> Start:
    """One start as it's in the file. Raises StartError."""
    do = item.get("do") if isinstance(item, dict) else None
    if not isinstance(do, dict) or do.get("kind") not in (COMMAND, MODE):
        raise StartError("A start needs a command or a mode.")
    name = str(do.get("name") or "").strip()
    if not name:
        raise StartError("A start needs a command or a mode.")
    return Start(str(item.get("id") or "") or _new_id(), do["kind"], name,
                 checked(do["kind"], item.get("when")), item.get("on") is not False,
                 str(item.get("skip") or ""))  # fmt: skip


def means(when: dict, thing: str, name: str) -> bool:
    """Is this screen, or are these headphones ({id: name}), the ones the start waits for? They
    can get another id when they're paired again."""
    wanted = "".join(when["name"].casefold().split())
    name = "".join(name.casefold().split())
    if when["id"]:
        return when["id"] == thing or bool(name) and name == wanted
    return not wanted or (len(wanted) > 1 and wanted in name)


class Nothing:
    """No news from Windows: only times (and tests)."""

    def listen(self, apps: bool, screens: bool) -> None:
        pass

    def screens(self) -> dict[str, str]:
        return {}

    def sounds(self) -> dict[str, str]:
        return {}

    def busy(self) -> bool:
        return False

    def closed(self, app) -> bool:
        return False

    def fits(self, wanted: str, app) -> bool:
        return False

    def stop(self) -> None:
        pass


@dataclass
class _Until:
    """A mode that's on until this app closes."""

    start: Start
    app: object
    seen_on: bool = False
    looks: int = 0  # how often it wasn't on yet, or the app was closed


class Starts:
    """What starts when. `there(kind, name)`: that command or mode exists and can start by
    itself; `run(start)`: start it, `end(start)`: the mode goes off again (both return at once);
    `mode()`: the one that's on; `windows`: abdoh/starts_windows.py, or Nothing."""

    def __init__(
        self,
        store: StartStore,
        there: Callable[[str, str], bool],
        run: Callable[[Start], None],
        clock: Callable[[], float] = time.monotonic,
        today: Callable[[], datetime] = datetime.now,
        windows=None,
        mode: Callable[[], str | None] = lambda: None,
        end: Callable[[Start], None] = lambda start: None,
    ) -> None:
        self.store = store
        self.windows = windows or Nothing()
        self._there = there
        self._run = run
        self._end = end
        self._mode = mode
        self._clock = clock
        self._today = today
        self._ran: dict[str, float] = {}  # start id: when
        self._minute = ""
        self._was: dict[str, dict[str, str] | None] = {}  # what's connected: SCREEN, SOUND
        self._late: set[str] = set()  # these changed while it had to wait
        self._waiting: dict[str, object] = {}  # start id: its app, opened while it had to wait
        self._until: _Until | None = None
        self._lock = threading.RLock()

    def use(self) -> None:
        """The starts changed: from now on Windows is asked for what they need, and for nothing
        else."""
        with self._lock:
            needed = {s.when["kind"] for s in self.active() if self._there(s.kind, s.name)}
            for how in (SCREEN, SOUND):
                if how not in needed:
                    self._was[how] = None
                elif self._was.get(how) is None:
                    self._was[how] = self._connected(how)
            self.windows.listen(APP in needed, SCREEN in needed)

    def stop(self) -> None:
        self.windows.stop()

    def _connected(self, how: str) -> dict[str, str] | None:
        """None: Windows doesn't say. (No speaker at all is no answer either.)"""
        try:
            return self.windows.screens() if how == SCREEN else self.windows.sounds() or None
        except Exception:
            log.exception("Couldn't look at what's connected")
            return None

    def changed(self, how: str) -> None:
        """A screen, or a speaker or headphones, came or went (maybe). While the computer is
        locked or in a call it waits: what's different afterwards counts, not every flicker."""
        with self._lock:
            if self._was.get(how) is None:
                return
            if self.windows.busy():
                self._late.add(how)
                return
            self._late.discard(how)
            was, now = self._was[how] or {}, self._connected(how)
            if now is None:
                return
            self._was[how] = now
        came = [item for item in now.items() if item[0] not in was]
        gone = [item for item in was.items() if item[0] not in now]
        for start in self.active(how):
            things = gone if start.when.get("gone") else came
            if any(means(start.when, *thing) for thing in things):
                self.start(start)

    def opened(self, app) -> None:
        """An app was opened (it had no window before)."""
        found = [s for s in self.active(APP) if self.windows.fits(s.when["app"], app)]
        if not found:
            return
        if self.windows.busy():
            with self._lock:
                self._waiting.update({s.id: app for s in found})
            return
        for start in found:
            self._start_for(start, app)

    def _start_for(self, start: Start, app) -> None:
        if self.start(start) and start.when.get("until_closed"):
            self._until = _Until(start, app)

    def _what_waited(self) -> None:
        if not (self._late or self._waiting) or self.windows.busy():
            return
        for how in list(self._late):
            self.changed(how)
        with self._lock:
            waited, self._waiting = self._waiting, {}
        for start_id, app in waited.items():
            start = self.store.get(start_id)
            if start is not None and start.on and not self.windows.closed(app):
                self._start_for(start, app)

    def _end_closed(self) -> None:
        """Its app closed: the mode goes off again, unless you switched it yourself since. Looked
        at twice, so an app that starts again (an update) doesn't count."""
        until = self._until
        if until is None:
            return
        if (self._mode() or "").casefold() != until.start.name.casefold():
            until.looks += 1
            if until.seen_on or until.looks > 3:  # not on any more, or it didn't go on at all
                self._until = None
            return
        if not until.seen_on:
            until.seen_on, until.looks = True, 0
        until.looks = until.looks + 1 if self.windows.closed(until.app) else 0
        if until.looks >= 2:
            self._until = None
            log.info("%s goes off again: %s closed", until.start.what, until.start.when["app"])
            self._end(until.start)

    def active(self, how: str = "") -> list[Start]:
        """The ones that are switched on (of this kind)."""
        return [s for s in self.store.all() if s.on and (not how or s.when["kind"] == how)]

    def start(self, start: Start) -> bool:
        """It's time for this one, unless it just ran, or not today."""
        if start.kind == MODE and (self._mode() or "").casefold() == start.name.casefold():
            return False  # it's on
        with self._lock:
            now, day = self._clock(), self._today().strftime("%Y-%m-%d")
            if start.skip == day or now - self._ran.get(start.id, -ONCE_SECONDS) < ONCE_SECONDS:
                return False
            if not self._there(start.kind, start.name):
                return False
            self._ran[start.id] = now
        log.info("%s starts by itself: %s", start.what, because(start.when))
        self._run(start)
        return True

    def tick(self, now: datetime) -> None:
        """Every 20 seconds, from the loop that switches modes on at their times. Each time
        counts once; one that passed while Abdoh was off doesn't come later."""
        self._what_waited()
        self._end_closed()
        minute = now.strftime("%Y-%m-%d %H:%M")
        if minute == self._minute:
            return
        self._minute = minute
        timed = self.active(TIME)
        if not timed:
            return
        from abdoh.modes.model import parse_schedule

        for start in timed:
            days, hour, mins = parse_schedule(start.when["at"])
            if now.weekday() in days and (now.hour, now.minute) == (hour, mins):
                self.start(start)


# ----- by voice: ACTION start -----

OFF_WORDS, ON_WORDS = ("off", "pause", "stop"), ("on", "resume")
GONE_WORDS = ("gone", "disconnected", "disconnects", "off")
KINDS = {"time": TIME, "at": TIME, "app": APP, "screen": SCREEN, "monitor": SCREEN, "sound": SOUND,
         "speaker": SOUND, "headphones": SOUND}  # fmt: skip


@dataclass
class There:
    """What there is to choose from: `commands` (their name, and why they can't, or ""), `modes`,
    `timed` (a mode, and when: its own times), `app(name)`: what it's called on this computer,
    `connected(kind)`: {id: name}."""

    commands: dict[str, str]
    modes: list[str]
    timed: list[tuple[str, str]]
    app: Callable[[str], str] = str
    connected: Callable[[str], dict[str, str]] = lambda how: {}


class StartsByVoice:
    def __init__(self, store: StartStore, there: Callable[[], There]) -> None:
        self.store = store
        self._there = there
        self._before: list[tuple[list[Start], list[Start]]] = []  # and how it was then

    def do(self, line: str) -> tuple[bool, str]:
        """`Work mode | app | VS Code | until closed`, `Work mode | off`, `list`, `undo`.
        (changed something, what to say)."""
        from abdoh_core.layout_words import find_said

        what, *how = [p.strip() for p in str(line).split("|")]
        if what.casefold() == "undo" and not how:
            return self._undo()
        there = self._there()
        if what.casefold() == "list" and not how:
            return False, self.listed(there)
        names = [((COMMAND, n), n) for n in there.commands] + [
            ((MODE, n), f"{n} mode") for n in there.modes]  # fmt: skip
        found = find_said(what, [(str(i), label) for i, (_, label) in enumerate(names)])
        if found is None:
            return False, f"You have no command or mode called {what or 'that'}."
        (kind, name), label = names[int(found)]
        mine = [s for s in self.store.all() if same(s, kind, name)]
        word = how[0].casefold() if how else ""
        try:
            if not word:
                return False, self.listed(there, label) or f"{label} doesn't start by itself."
            if word in KINDS:
                if kind == COMMAND and there.commands[name]:
                    return False, there.commands[name]
                when = checked(kind, self._when(KINDS[word], how[1:], there))
                kept = [s for s in self.store.all() if s not in mine or s.when != when]
                self._keep([*kept, Start(_new_id(), kind, name, when)])
                return True, f"{label} starts {in_words(when)}."
            if not mine and word in (*OFF_WORDS, *ON_WORDS, "remove"):
                return False, f"{label} doesn't start by itself."
            if word in OFF_WORDS or word in ON_WORDS:
                on = word in ON_WORDS
                self._keep([replace(s, on=on, skip="") if s in mine else s
                            for s in self.store.all()])  # fmt: skip
                now = "starts by itself again" if on else "no longer starts by itself"
                return True, f"{label} {now}."
            if word == "remove":
                self._keep([s for s in self.store.all() if s not in mine])
                return True, f"{label} no longer starts by itself."
        except StartError as e:
            return False, str(e)
        return False, "It can start at a time, or when an app, a screen or headphones are there."

    def _when(self, how: str, more: list[str], there: There) -> dict:
        said = more[0] if more else ""
        rest = " ".join(more[1:]).casefold()
        if how == TIME:
            return {"kind": how, "at": said}
        if how == APP:
            until = {"until_closed": True} if "clos" in rest else {}
            return {"kind": how, "app": there.app(said) if said else "", **until}
        name = "" if said.casefold() in ("any", "another", "another screen", "a screen") else said
        alike = [(i, n) for i, n in there.connected(how).items()
                 if name and means({"id": "", "name": name}, i, n)]  # fmt: skip
        thing, name = alike[0] if len(alike) == 1 else ("", name)
        gone = {"gone": True} if any(w in rest.split() for w in GONE_WORDS) else {}
        return {"kind": how, "id": thing, "name": name, **gone}

    def listed(self, there: There, only: str = "") -> str:
        """What starts by itself, in sentences (`only`: of this one)."""
        lines = [(f"{name} mode", in_words({"kind": TIME, "at": at}), True)
                 for name, at in there.timed]  # fmt: skip
        names = {(COMMAND, n.casefold()) for n in there.commands}
        names |= {(MODE, n.casefold()) for n in there.modes}
        lines += [(s.what, in_words(s.when), s.on) for s in self.store.all()
                  if (s.kind, s.name.casefold()) in names]  # fmt: skip
        said = [f"{what} starts {when}{'' if on else ' (switched off)'}."
                for what, when, on in lines
                if not only or what.casefold() == only.casefold()]  # fmt: skip
        return " ".join(said) or ("" if only else "Nothing starts by itself yet.")

    def _keep(self, starts: list[Start]) -> None:
        before = self.store.all()
        self.store.put(starts)
        self._before = [*self._before, (before, starts)][-20:]

    def _undo(self) -> tuple[bool, str]:
        if not self._before:
            return False, "There's no start to put back."
        *self._before, (before, now) = self._before
        if now != self.store.all():  # changed in the window since
            self._before = []
            return False, "There's no start to put back."
        self.store.put(before)
        return True, "It's as it was."

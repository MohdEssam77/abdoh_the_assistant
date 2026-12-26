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


class Starts:
    """What starts when. `there(kind, name)`: that command or mode exists and can start by
    itself; `run(start)`: start it (returns at once)."""

    def __init__(
        self,
        store: StartStore,
        there: Callable[[str, str], bool],
        run: Callable[[Start], None],
        clock: Callable[[], float] = time.monotonic,
        today: Callable[[], datetime] = datetime.now,
    ) -> None:
        self.store = store
        self._there = there
        self._run = run
        self._clock = clock
        self._today = today
        self._ran: dict[str, float] = {}  # start id: when
        self._minute = ""
        self._lock = threading.RLock()

    def active(self, how: str = "") -> list[Start]:
        """The ones that are switched on (of this kind)."""
        return [s for s in self.store.all() if s.on and (not how or s.when["kind"] == how)]

    def start(self, start: Start) -> bool:
        """It's time for this one, unless it just ran, or not today."""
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

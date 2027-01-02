"""Wake-up calls: Abdoh rings and speaks, again and again, until you answer (ABDOH_EPIC_26.md,
story 344B). "Wake me at 7 and don't stop until I'm up."

Here is only when to call: what's set, kept in `<app_dir>/wakeups.json`, and the state each call
is in. `tick()` looks at the clock and does what's due, so nothing depends on a timer that slept
with the computer, and a restart in the middle of a call goes on calling. Ringing, speaking and
listening are the daemon's (wakeup_calls.py); the words are in wakeup_words.py.
"""

from __future__ import annotations

import json
import logging
import secrets
import threading
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime, timedelta
from pathlib import Path

from abdoh_core.files import read_saved, write_atomic

log = logging.getLogger(__name__)

FILE = "wakeups.json"
MAX_WAKEUPS = 30
WHERES = ("both", "computer", "phone")
RING, NAME, MUSIC, SING = WAYS = ("ring", "name", "music", "sing")  # how it wakes you
SING_PAUSE = 10  # seconds between two songs: it keeps singing
GIVE_UP_MINUTES, PAUSE_SECONDS, SNOOZE_MINUTES = 30, 60, 10
CHECK_SECONDS = 5 * 60  # "make sure I'm up": it asks once more after this
HOLD_SECONDS = 60  # the phone's call was answered: time to talk before it goes on ringing
KEEP_AWAKE_HOURS = 16  # the computer is kept awake at most this long before a call
LOOK_SECONDS = 20.0  # the clock is looked at this often (the computer may have slept)
SET, CALLING, SNOOZED, CHECKING = "set", "calling", "snoozed", "checking"


class WakeUpError(ValueError):
    """Why a wake-up can't be set like that, to say to the user."""


@dataclass
class WakeUp:
    id: str
    at: str  # the next time it calls: local time, as ISO
    text: str = ""  # what it's for ("take your pills"); "" = waking up
    days: list[int] = field(default_factory=list)  # 0 = Monday; [] = once
    how: str = RING  # one of WAYS
    music: str = ""  # what to play: words to search for, or a link; "" = something cheerful
    say: str = ""  # your own words, instead of "Time to get up"
    loud: bool = False  # full volume from the start, instead of louder each time
    then: list[str] = field(default_factory=list)  # what Abdoh does once you're up, in words
    where: str = "both"
    give_up: int = GIVE_UP_MINUTES
    pause: int = PAUSE_SECONDS
    snooze: bool = True
    check: bool = False
    awake: bool = False  # keep the computer awake until then
    state: str = SET
    started: str = ""  # this call's beginning
    next: str = ""  # its next round, or the end of a snooze
    round: int = 0
    done_then: bool = False  # `then` was done for this call (the check afterwards may call again)

    @property
    def when(self) -> datetime:
        return datetime.fromisoformat(self.at)

    @property
    def rest(self) -> int:
        """Seconds from the end of a round to the next one."""
        return min(self.pause, SING_PAUSE) if self.how == SING else self.pause

    @property
    def due(self) -> datetime:
        return datetime.fromisoformat(self.next or self.at)


def next_time(at: datetime, days: list[int], after: datetime) -> datetime:
    """The first time after `after` with this clock time, on one of these days."""
    when = after.replace(hour=at.hour, minute=at.minute, second=0, microsecond=0)
    while when <= after or (days and when.weekday() not in days):
        when += timedelta(days=1)
    return when


def _number(value, least: int, most: int, what: str) -> int:
    try:
        number = int(round(float(value)))
    except (TypeError, ValueError, OverflowError):
        raise WakeUpError(f"I didn't catch {what}.") from None
    return min(most, max(least, number))


def checked(given: dict, now: datetime) -> dict:
    """The fields of a wake-up, as they're kept. Raises WakeUpError."""
    out: dict = {}
    if "days" in given:
        try:
            out["days"] = sorted({int(d) for d in given["days"] or []} & set(range(7)))
        except (TypeError, ValueError):
            raise WakeUpError("I didn't catch the days.") from None
    if "at" in given:
        try:
            at = datetime.fromisoformat(str(given["at"])).replace(tzinfo=None)
        except ValueError:
            raise WakeUpError("I didn't catch when to call you.") from None
        if out.get("days"):
            at = next_time(at, out["days"], max(now, at - timedelta(seconds=1)))
        elif at <= now:
            raise WakeUpError("That time has passed.")
        out["at"] = at.isoformat(timespec="seconds")
    if "text" in given:
        out["text"] = " ".join(str(given["text"] or "").split())[:200]
    if "then" in given:
        steps = given["then"] or []
        steps = [steps] if isinstance(steps, str) else list(steps)
        out["then"] = [s for s in (" ".join(str(x).split())[:300] for x in steps) if s][:6]
    if "where" in given:
        if given["where"] not in WHERES:
            raise WakeUpError("I can call on the computer, the phone, or both.")
        out["where"] = given["where"]
    if "how" in given:
        if given["how"] not in WAYS:
            raise WakeUpError("I can ring, call your name, play music or sing.")
        out["how"] = given["how"]
    for name, most in (("music", 300), ("say", 300)):
        if name in given:
            out[name] = " ".join(str(given[name] or "").split())[:most]
    if "give_up" in given:
        out["give_up"] = _number(given["give_up"], 5, 180, "when to give up")
    if "pause" in given:
        out["pause"] = _number(given["pause"], 15, 600, "the pause between two calls")
    for name in ("snooze", "check", "awake", "loud"):
        if name in given:
            out[name] = bool(given[name])
    return out


class WakeUps:
    """The wake-ups that are set. `ring(item)` does one round (it may take a while), `over(item)`
    says that a call ended or changed (every place stops ringing), `gave_up(item, why)` says
    that nobody answered ("no answer") or that the time was slept through ("missed")."""

    def __init__(
        self,
        path: Path,
        ring: Callable[[WakeUp], None],
        over: Callable[[], None] = lambda: None,
        gave_up: Callable[[WakeUp, str], None] = lambda item, why: None,
        changed: Callable[[], None] = lambda: None,
        now: Callable[[], datetime] = datetime.now,
        power=None,
    ) -> None:
        self.path = Path(path)
        self._ring, self._over, self._gave_up = ring, over, gave_up
        self.changed = changed
        self._now = now
        self._power = power  # awake.Power: keeps the computer awake, or wakes it
        self._lock = threading.RLock()
        self._look = threading.Event()
        self.usual: list[str] | None = None  # what to do once you're up, as answered last
        self.told: list[str] = []  # what was explained once already
        self.way: dict | None = None  # how to wake you, as chosen last (how, music, loud)
        self.name = ""  # what it calls you
        # The speakers while a call is loud: [their volume before, muted before, now]
        self.louder: list | None = None
        self._items: list[WakeUp] = []
        self._read()

    # ----- the file -----

    def _read(self) -> None:
        known = {f.name for f in fields(WakeUp)}

        def parse(text: str) -> dict:
            data = json.loads(text)
            items = [WakeUp(**{k: v for k, v in d.items() if k in known}) for d in data["items"]]
            for item in items:
                _ = item.when, item.due  # a damaged time is found here, not at 7 in the morning
            usual, way, louder = data.get("usual"), data.get("way"), data.get("louder")
            return {"items": items, "told": [str(t) for t in data.get("told") or []],
                    "usual": None if usual is None else [str(s) for s in usual],
                    "way": None if way is None else _way(way), "name": str(data.get("name") or ""),
                    "louder": None if louder is None else [int(louder[0]), bool(louder[1]),
                                                          int(louder[2])]}  # fmt: skip

        found = read_saved(self.path, {}, parse)
        self._items = found.get("items", [])
        self.usual, self.told = found.get("usual"), found.get("told", [])
        self.way, self.name = found.get("way"), found.get("name", "")
        self.louder = found.get("louder")

    def _write(self) -> None:
        data = {"usual": self.usual, "way": self.way, "name": self.name, "told": self.told,
                "louder": self.louder, "items": [asdict(i) for i in self._items]}  # fmt: skip
        try:
            write_atomic(self.path, json.dumps(data, ensure_ascii=False, indent=1))
        except OSError:
            log.warning("Couldn't save the wake-ups", exc_info=True)

    def _saved(self) -> None:
        self._items.sort(key=lambda i: i.due)
        self._write()
        self._look.set()

    # ----- setting them -----

    def add(self, **given) -> WakeUp:
        with self._lock:
            if len(self._items) >= MAX_WAKEUPS:
                raise WakeUpError("That's a lot of wake-up calls. Delete one first.")
            item = WakeUp(secrets.token_hex(4), **checked({"at": "", **given}, self._now()))
            self._items.append(item)
            self._saved()
        log.info("Wake-up call set for %s", item.at)
        self.changed()
        return item

    def change(self, key: str, **given) -> WakeUp:
        with self._lock:
            item = self._get(key)
            if "days" in given and "at" not in given:
                given["at"] = item.at
            elif "at" in given:  # a new time keeps its days
                given = {"days": item.days, **given}
            for name, value in checked(given, self._now()).items():
                setattr(item, name, value)
            was_calling = item.state != SET
            if "at" in given:
                self._rest(item)
            self._saved()
        if was_calling:
            self._over()
        self.changed()
        return item

    def cancel(self, key: str) -> bool:
        with self._lock:
            found = [i for i in self._items if i.id == key]
            if not found:
                return False
            self._items.remove(found[0])
            self._saved()
        if found[0].state != SET:
            self._over()
        self.changed()
        return True

    def cancel_all(self) -> int:
        return sum(self.cancel(item.id) for item in self.all())

    def skip(self, key: str) -> WakeUp:
        """One that repeats: not the next time, but the one after."""
        with self._lock:
            item = self._get(key)
            if not item.days:
                raise WakeUpError("That one only calls once. Cancel it instead.")
            ringing = item.state != SET
            after = max(self._now(), item.when)
            item.at = next_time(item.when, item.days, after).isoformat(timespec="seconds")
            self._rest(item)
            self._saved()
        if ringing:
            self._over()
        self.changed()
        return item

    def _get(self, key: str) -> WakeUp:
        item = next((i for i in self._items if i.id == key), None)
        if item is None:
            raise WakeUpError("That wake-up call is gone.")
        return item

    def all(self) -> list[WakeUp]:
        with self._lock:
            return list(self._items)

    def items(self) -> list[dict]:
        """As the lists show them, soonest first (`at` in epoch seconds, like the timers)."""
        with self._lock:
            return [{**asdict(i), "kind": "wakeup", "at": i.due.timestamp(), "phone": "",
                     "clock": f"{i.when:%H:%M}", "date": f"{i.when:%Y-%m-%d}"}
                    for i in self._items]  # fmt: skip

    def remember_usual(self, steps: list[str]) -> None:
        with self._lock:
            self.usual = list(steps)
            self._write()

    def remember_way(self, item: WakeUp) -> None:
        with self._lock:
            self.way = _way(asdict(item))
            self._write()

    def remember_name(self, name: str) -> None:
        with self._lock:
            self.name = " ".join(name.split())[:60]
            self._write()

    def keep_louder(self, louder: list | None) -> None:
        """The volume to go back to: kept, so a restart in the middle of a call knows it too."""
        with self._lock:
            self.louder = louder
            self._write()

    def tell_once(self, what: str) -> bool:
        """Whether this still has to be explained (and now it has been)."""
        with self._lock:
            if what in self.told:
                return False
            self.told.append(what)
            self._write()
            return True

    # ----- a call -----

    def calling(self) -> WakeUp | None:
        """The one that's calling now (also between two rounds, and while it checks)."""
        with self._lock:
            return next((i for i in self._items if i.state == CALLING
                         or (i.state == CHECKING and i.round)), None)  # fmt: skip

    def answered(self) -> list[WakeUp]:
        """You're up: every call that's on ends. The ones whose `then` is to be done now."""
        with self._lock:
            now, todo = self._now(), []
            on = [i for i in self._items
                  if i.state == CALLING or (i.state == CHECKING and i.round)]  # fmt: skip
            for item in on:
                if not item.done_then:
                    todo.append(WakeUp(**asdict(item)))
                    item.done_then = True
                if item.check and item.state == CALLING:
                    item.state, item.round = CHECKING, 0
                    item.next = _iso(now + timedelta(seconds=CHECK_SECONDS))
                else:
                    self._finish(item)
            if on:
                self._saved()
        if on:
            log.info("The wake-up call was answered")
            self._over()
            self.changed()
        return todo

    def snooze(self, minutes: float = SNOOZE_MINUTES) -> bool:
        """Call again after that. False: "no snooze" was asked for, or nothing is calling."""
        with self._lock:
            on = [i for i in self._items if i.state == CALLING and i.snooze]
            for item in on:
                item.state, item.round, item.started = SNOOZED, 0, ""
                item.next = _iso(self._now() + timedelta(minutes=min(120.0, max(1.0, minutes))))
            if on:
                self._saved()
        if on:
            log.info("The wake-up call was snoozed")
            self._over()
            self.changed()
        return bool(on)

    def hold(self, seconds: float = HOLD_SECONDS) -> None:
        """The phone's call was answered: no ringing while you talk. Without a word it goes on."""
        with self._lock:
            for item in self._items:
                if item.state in (CALLING, CHECKING) and item.round:
                    item.next = _iso(self._now() + timedelta(seconds=seconds))
            self._saved()

    def still(self, item: WakeUp) -> bool:
        """This round is still wanted: nobody answered, snoozed or cancelled it meanwhile."""
        with self._lock:
            now = next((i for i in self._items if i.id == item.id), None)
            return now is not None and (now.state, now.round) == (item.state, item.round)

    def _rest(self, item: WakeUp) -> None:
        item.state, item.started, item.next = SET, "", ""
        item.round, item.done_then = 0, False

    def _finish(self, item: WakeUp) -> None:
        """This call is over: the next day it's set for, or it's gone."""
        if not item.days:
            self._items.remove(item)
            return
        item.at = next_time(item.when, item.days, self._now()).isoformat(timespec="seconds")
        self._rest(item)

    def tick(self) -> None:
        """Do what's due: at most one round of one call."""
        with self._lock:
            now = self._now()
            self._plan(now)
            item = next((i for i in sorted(self._items, key=lambda i: i.due) if i.due <= now), None)
            if item is None:
                return
            why = ""
            if item.state == SET and now - item.when > timedelta(minutes=item.give_up):
                why = "missed"
            elif (
                item.state == CALLING
                and item.started
                and now - datetime.fromisoformat(item.started) >= timedelta(minutes=item.give_up)
            ):
                why = "no answer"
            before = WakeUp(**asdict(item))
            if why:
                self._finish(item)
            else:
                if item.state == CHECKING and item.round:  # it asked once more: no answer
                    item.state, item.round = CALLING, 0
                    item.started = _iso(now)
                elif item.state in (SET, SNOOZED):
                    item.state, item.started, item.round = CALLING, _iso(now), 0
                item.round += 1
                item.next = _iso(now + timedelta(seconds=item.rest))
            self._saved()
            this = WakeUp(**asdict(item))
        if why:
            log.info("The wake-up call of %s: %s", before.at, why)
            self._over()
            self._gave_up(before, why)
            self.changed()
            return
        log.info("Wake-up call, round %d", this.round)
        if this.round == 1:
            self.changed()
        try:
            self._ring(this)
        except Exception:
            log.exception("A round of the wake-up call failed")  # the next one is tried anyway
        with self._lock:  # the pause begins when the round is over
            item = next((i for i in self._items if i.id == this.id), None)
            if item is not None and self.still(this) and item.next == this.next:
                item.next = _iso(self._now() + timedelta(seconds=item.rest))
                self._saved()

    def _plan(self, now: datetime) -> None:
        """Keep the computer awake for a call (when that was asked for), and ask Windows to wake
        it if it sleeps anyway."""
        if self._power is None:
            return
        first = min((i.due for i in self._items), default=None)
        soon = now + timedelta(hours=KEEP_AWAKE_HOURS)
        hold = any(i.state != SET or (i.awake and i.when <= soon) for i in self._items)
        try:
            self._power.plan(hold, max(0.0, (first - now).total_seconds()) if first else None)
        except Exception:
            log.warning("Couldn't plan the computer's sleep", exc_info=True)

    def run(self, stop: threading.Event) -> None:
        """Until `stop`: on one thread of its own (Windows keeps "stay awake" per thread)."""
        try:
            while not stop.is_set():
                try:
                    self.tick()
                except Exception:
                    log.exception("Couldn't look after the wake-ups")
                    stop.wait(5.0)
                with self._lock:
                    due = min((i.due for i in self._items), default=None)
                    wait = (due - self._now()).total_seconds() if due else LOOK_SECONDS
                if wait > 0:
                    self._look.wait(min(wait + 0.02, LOOK_SECONDS))
                    self._look.clear()
        finally:
            if self._power is not None:
                self._power.close()

    def wake_loop(self) -> None:
        self._look.set()


def _way(given: dict) -> dict:
    """How to wake you, without the wake-up it was chosen for."""
    how = given.get("how")
    return {"how": how if how in WAYS else RING, "music": str(given.get("music") or ""),
            "loud": bool(given.get("loud"))}  # fmt: skip


def _iso(when: datetime) -> str:
    return when.isoformat(timespec="microseconds")

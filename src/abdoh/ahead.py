"""What's ahead for you: the AI knows it from the start of a conversation, so it can say "by the
way, you have the dentist that morning" without being asked to look.

One line, with full dates (a conversation may go on past midnight): the coming weeks of your
calendar, your reminders, and dated things you told Abdoh (`ahead.json`: "my exam is on the 20th",
written by ACTION remember with a date, or found in a finished day by day_summary.py). An event
that repeats is said once, with its days.

The calendar is read in the background every quarter of an hour, and after Abdoh changed it, and
is only kept in memory: an answer never waits for it. While it can't be read (offline), the last
reading counts. The line begins with today, so it stays the same all day unless something
changes; being ONE line, a change sends all of it again to a conversation that's open
(brain.added_since), so what was deleted is gone too.
"""

import json
import logging
import threading
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path

from rapidfuzz import fuzz

from abdoh.conversations import MONTHS, WEEKDAYS
from abdoh.google.calendar import EVENTS
from abdoh_core.files import read_saved, write_atomic

log = logging.getLogger(__name__)

FILE = "ahead.json"
DAYS = 45  # of the calendar
SOON = 7  # the first of them come before everything else
READ_EVERY = 900.0  # seconds
LOOKS = 3  # a full calendar comes in parts
MAX_CHARS = 3_000  # of the line (about 800 tokens; a usual calendar needs far less)
TITLE, PLACE = 80, 50
MAX_NOTES, MAX_NOTE_CHARS = 40, 200
OFTEN = 3  # an event this often is said once, with its days
SAME = 88  # how alike two notes of one day are to be the same (0-100)

_lines: dict[Path, str] = {}  # each app folder's line (one, but for tests)
_lock = threading.Lock()


def line(app_dir: Path) -> str:
    """What's ahead, as last read ("" when there's nothing, or it isn't read yet)."""
    return _lines.get(Path(app_dir), "")


def _short(text, most: int) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= most else text[: most - 1].rstrip() + "…"


def _day(day: date) -> str:
    return f"{WEEKDAYS[day.weekday()][:3]} {day.day} {MONTHS[day.month - 1][:3]} {day.year}"


class Notes:
    """The dated things you told Abdoh: [{date, text, from (the day you said it)}]."""

    def __init__(self, app_dir: Path, today: Callable[[], date] = date.today):
        self.path = Path(app_dir) / FILE
        self.today = today

    def all(self) -> list[dict]:
        """Those that aren't past, soonest first."""

        def parse(text: str) -> list[dict]:
            return [{"date": date.fromisoformat(i["date"]).isoformat(), "text": str(i["text"]),
                     "from": str(i.get("from") or "")} for i in json.loads(text)]  # fmt: skip

        now = self.today().isoformat()
        with _lock:
            found = read_saved(self.path, [], parse)
        return sorted((i for i in found if i["date"] >= now), key=lambda i: i["date"])

    def _write(self, items: list[dict]) -> None:
        with _lock:
            write_atomic(self.path, json.dumps(items, ensure_ascii=False, indent=1))

    def add(self, day: date, text: str, said: date | None = None) -> bool:
        """Whether it's there now (not when it's past, or there are too many)."""
        text, items = _short(text, MAX_NOTE_CHARS), self.all()
        if not text or day < self.today():
            return False
        if any(i["date"] == day.isoformat() and _alike(i["text"], text) for i in items):
            return True
        if len(items) >= MAX_NOTES:
            return False
        note = {"date": day.isoformat(), "text": text, "from": (said or self.today()).isoformat()}
        self._write([*items, note])
        return True

    def forget(self, text: str) -> dict | None:
        """The one meant by `text` is gone (None: there's none)."""
        items = self.all()
        found = max(items, key=lambda i: _likeness(i["text"], text), default=None)
        if found is None or _likeness(found["text"], text) < SAME:
            return None
        self._write([i for i in items if i is not found])
        return found


def _likeness(a: str, b: str) -> float:
    return fuzz.ratio(a.casefold().strip(" ."), b.casefold().strip(" ."))


def _alike(a: str, b: str) -> bool:
    return _likeness(a, b) >= SAME


def _when(event: dict) -> str:
    start, end = event["start"], event["end"]
    if event.get("timed", True):
        last = "" if end.date() == start.date() else f"{_day(end.date())} "
        return f"{start:%H:%M}-{last}{end:%H:%M} "
    last = end - timedelta(days=1)  # Google's end of a whole-day event is the day after
    return f"(until {_day(last)}) " if last > start else ""


def _said(event: dict) -> str:
    place = _short(event.get("place"), PLACE)
    at = f" (at {place})" if place and not place.startswith(("http://", "https://")) else ""
    return f"{_when(event)}{_short(event['title'], TITLE)}{at}"


def _start_day(event: dict, today: date) -> date:
    start = event["start"]
    return max(start.date() if isinstance(start, datetime) else start, today)


def compose(events: list[dict], reminders: list[dict], notes: list[dict], today: date,
            pages: list[tuple[date, str]] = ()) -> str:  # fmt: skip
    """The line ("" when nothing is ahead). `reminders`: desk.Reminders.items(); `pages`: what's
    due on your pages (pages/digest.coming)."""
    days: dict[date, list[str]] = {}
    often: dict[tuple[str, str], list[date]] = {}
    events = [e for e in events if not e.get("declined")]
    for e in events:
        if e.get("series"):
            often.setdefault((e["series"], _said(e)), []).append(_start_day(e, today))
    repeats = {key: on for key, on in often.items() if len(on) >= OFTEN}
    for e in events:
        if (e.get("series"), _said(e)) not in repeats:
            days.setdefault(_start_day(e, today), []).append(_said(e))
    for r in reminders:
        at = datetime.fromtimestamp(r["at"])
        if today <= at.date() <= today + timedelta(days=DAYS):
            days.setdefault(at.date(), []).append(
                f"{at:%H:%M} reminder: {_short(r['text'], TITLE)}"
            )
    for n in notes:
        days.setdefault(date.fromisoformat(n["date"]), []).append(f"{n['text']} (they told you)")
    for day, said in pages:
        days.setdefault(day, []).append(_short(said, 2 * TITLE))
    parts = []
    for (_, said), on in repeats.items():
        parts.append(f"{said}, on " + ", ".join(_day(d) for d in sorted(set(on))))
    # the next days first: a full timetable used to push today's own appointments out
    soon = today + timedelta(days=SOON)
    while len("; ".join(parts)) > MAX_CHARS // 2:  # the soonest of them stay
        parts.pop()
    often = [f"Again and again: {'; '.join(parts)}"] if parts else []
    said = {day: f"{_day(day)}: {'; '.join(days[day])}" for day in sorted(days)}
    parts = [
        *(line for day, line in said.items() if day < soon),
        *often,
        *(line for day, line in said.items() if day >= soon),
    ]
    if not parts:
        return ""
    kept, size = [], 0
    for part in parts:
        size += len(part) + 3
        if size > MAX_CHARS:
            kept.append(_short(part, MAX_CHARS // 3) if not kept else "(more after that)")
            break
        kept.append(part)
    return " | ".join(kept)


class Ahead:
    """Keeps the line. `calendar()`: the connected calendar or None; `reminders()`: the ones set;
    `on()`: whether you want it; `today()` tests give."""

    def __init__(
        self,
        app_dir: Path,
        calendar: Callable[[], object | None],
        reminders: Callable[[], list[dict]],
        on: Callable[[], bool],
        today: Callable[[], date] = date.today,
        pages: Callable[[date], list[tuple[date, str]]] = lambda today: [],
    ):
        self.app_dir, self._pages = Path(app_dir), pages
        self.notes = Notes(app_dir, today)
        self._calendar, self._reminders = calendar, reminders
        self._on, self._today = on, today
        self._events: list[dict] = []
        self._read_at: float | None = None
        self._busy = threading.Lock()

    def again(self) -> None:
        """The calendar changed: read it at the next look."""
        self._read_at = None

    def tick(self, now: float | None = None) -> None:
        """Every half minute: the line is made again (cheap), the calendar read when it's time."""
        now = time.monotonic() if now is None else now
        if not self._on():
            self._events, self._read_at = [], None
            _lines.pop(self.app_dir, None)
            return
        if self._read_at is None or now - self._read_at >= READ_EVERY:
            self._read_at = now
            threading.Thread(target=self.read, name="abdoh-ahead", daemon=True).start()
        else:
            self.compose()

    def read(self) -> None:
        """Read the calendar (in the background), then make the line."""
        if not self._busy.acquire(blocking=False):
            return
        try:
            calendar = self._calendar()
            self._events = self._look(calendar) if calendar is not None else []
        except Exception as e:  # offline, signed out: what was read last still counts
            log.info("Couldn't read what's ahead in the calendar: %s", e)
        finally:
            self._busy.release()
        self.compose()

    def _look(self, calendar) -> list[dict]:
        start = datetime.combine(self._today(), datetime.min.time()).astimezone()
        end, found = start + timedelta(days=DAYS), {}
        for _ in range(LOOKS):
            before = len(found)
            events = calendar.events(start, end)
            found.update({(e["id"], str(e["start"])): e for e in events})
            timed = [e["start"] for e in events if e.get("timed", True)]
            if len(events) < EVENTS or len(found) == before or not timed:
                break  # that was all of them
            start = max(start, timed[-1])
        return list(found.values())

    def compose(self) -> None:
        if not self._on():
            return
        try:
            reminders = self._reminders()
        except Exception:
            log.debug("No reminders for what's ahead", exc_info=True)
            reminders = []
        today = self._today()
        events = [e for e in self._events if _last_day(e) >= today]
        try:
            pages = self._pages(today)
        except Exception:
            log.debug("No pages for what's ahead", exc_info=True)
            pages = []
        _lines[self.app_dir] = compose(events, reminders, self.notes.all(), today, pages)


def _last_day(event: dict) -> date:
    end = event["end"]
    return end.date() if isinstance(end, datetime) else end - timedelta(days=1)

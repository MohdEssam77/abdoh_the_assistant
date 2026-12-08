"""Abdoh speaks up by itself before an event in your calendar (ABDOH_EPIC_14.md, story 186).

"Heads up: Team sync starts in 10 minutes." The minutes are the setting
`calendar_heads_up_minutes` (0: never), chosen in Settings → Email and calendar or by voice.

Every few minutes `HeadsUp` reads the coming hours of the calendar (one call to Google), and
every few seconds it checks those events against the clock: an event is told once for its start
(an event moved to a new time is told again then). Whole-day events, events you declined and
"Show as available" ones are left out. If the laptop was asleep at the time, an event that
hasn't started yet is still told when it wakes; one that has started isn't.
"""

import logging
import threading
from collections.abc import Callable
from datetime import datetime, timedelta

log = logging.getLogger(__name__)

READ_EVERY = 300.0  # seconds between looks at the calendar
CHECK_EVERY = 15.0  # seconds between checks of the clock
AHEAD = timedelta(hours=3)  # how far ahead each look reads (plus the heads-up's minutes)
LATE = timedelta(minutes=1)  # an event that started this long ago isn't told any more


def _minutes_text(minutes: int) -> str:
    if minutes <= 0:
        return "now"
    if minutes == 1:
        return "in 1 minute"
    if minutes < 60 or minutes % 60:
        if minutes > 90:
            hours, rest = divmod(minutes, 60)
            return f"in {hours} hour{'s' * (hours > 1)} and {rest} minutes"
        return f"in {minutes} minutes"
    hours = minutes // 60
    return f"in {hours} hour{'s' * (hours > 1)}"


def heads_up_text(event: dict, now: datetime, others: list[dict] = ()) -> str:
    """What Abdoh says: 'Heads up: Team sync starts in 10 minutes, at Room 4. It overlaps with
    Lunch.'"""
    left = round((event["start"] - now).total_seconds() / 60)
    text = f"Heads up: {event['title']} starts {_minutes_text(left)}"
    place = str(event.get("place") or "").strip()
    if place and not place.startswith(("http://", "https://")):
        text += f", at {place}"
    text += "."
    clash = [o["title"] for o in others if o is not event and o["start"] < event["end"]
             and event["start"] < o["end"] and o["id"] != event["id"]]  # fmt: skip
    if clash:
        text += f" It overlaps with {clash[0]}."
    if event.get("link"):
        text += " The link is in the chat."
    return text


class HeadsUp:
    """`calendar()`: the connected calendar or None; `minutes()`: the setting now;
    `tell(text, event)`: say it (and send it to the phone); `now()`: an aware datetime."""

    def __init__(
        self,
        calendar: Callable[[], object | None],
        minutes: Callable[[], int],
        tell: Callable[[str, dict], None],
        now: Callable[[], datetime] = lambda: datetime.now().astimezone(),
    ):
        self._calendar = calendar
        self._minutes = minutes
        self._tell = tell
        self._now = now
        self._events: list[dict] = []
        self._read_at: datetime | None = None
        self._told: dict[tuple[str, str], datetime] = {}  # (id, start) told -> its start
        self._wake = threading.Event()

    def again(self) -> None:
        """Read the calendar at the next check (it was just connected, or the setting changed)."""
        self._read_at = None
        self._wake.set()

    def check(self) -> list[str]:
        """Read the calendar when it's time to, and tell what's due. Returns what was told."""
        minutes = int(self._minutes() or 0)
        if minutes <= 0:
            self._events = []
            return []
        now = self._now()
        if self._read_at is None or (now - self._read_at).total_seconds() >= READ_EVERY:
            self._read(now, minutes)
        told = []
        for event in self._events:
            key = (event["id"], event["start"].isoformat())
            if key in self._told:
                continue
            if event["start"] - timedelta(minutes=minutes) > now:
                continue  # not yet
            self._told[key] = event["start"]
            if now - event["start"] > LATE:
                continue  # started a while ago (the laptop slept): too late
            text = heads_up_text(event, now, self._events)
            log.info("Calendar heads-up: %s", text)
            try:
                self._tell(text, event)
            except Exception:
                log.exception("Couldn't tell about an event")
            told.append(text)
        return told

    def _read(self, now: datetime, minutes: int) -> None:
        self._read_at = now
        calendar = self._calendar()
        if calendar is None:
            self._events = []
            return
        try:
            found = calendar.events(now - LATE, now + AHEAD + timedelta(minutes=minutes))
        except Exception as e:  # offline, signed out: try again at the next read
            log.info("Couldn't read the calendar for heads-ups: %s", e)
            return
        self._events = [e for e in found if e.get("timed") and not e.get("declined")
                        and not e.get("free")]  # fmt: skip
        # forget what was told about events long gone
        self._told = {k: start for k, start in self._told.items() if now - start < AHEAD}

    def run(self, stop: threading.Event) -> None:
        """Check until `stop` is set (a thread of its own)."""
        while not stop.is_set():
            try:
                self.check()
            except Exception:
                log.exception("Calendar heads-up check failed")
            self._wake.wait(CHECK_EVERY)
            self._wake.clear()

"""A brief of the day, by itself (ABDOH_EPIC_14.md story 190, an idea from OpenAI's Dots).

With `morning_brief` set ("08:00"), the first time you talk to Abdoh after that time each day,
Claude first gives a short brief: today's events, the reminders due today, and new mail worth
knowing about; then it answers what you said. With `morning_brief_spoken` on, Abdoh doesn't
wait to be woken: it speaks up at the time (when it's free). Once a day: the day it was given
is kept in <app_dir>/brief.json, so a restart doesn't give it again.
"""

import json
import logging
import re
from datetime import date, datetime, time, timedelta
from pathlib import Path

log = logging.getLogger(__name__)

FILE = "brief.json"
WINDOW = timedelta(hours=12)  # after its time, the brief is due this long
ASK = "Morning brief"  # the request Abdoh makes itself when it speaks up at the time
NOTE = """This is the first time the user talks to you \
today since {time}, the time of their morning brief. Before you answer, give it: a few spoken \
sentences about their day, the most important first, and the details in the chat ([board]).
{parts}
If there's nothing in a part, say so in a few words or leave it out. Then answer what they said \
(if it was only a greeting or "{ask}", the brief is the answer).
"""
CALENDAR = "- Today's events: look with ACTION calendar: list | {day}"
MAIL = (
    "- New mail worth knowing about (from people, not newsletters or ads): look with "
    "ACTION mail: search | is:unread newer_than:1d"
)
NO_GOOGLE = "- (Email and the calendar aren't connected: the brief is the reminders.)"


def parse_time(text: str) -> time | None:
    """ "08:00", "8:30", "7" -> a time; "" or nonsense -> None."""
    found = re.fullmatch(r"\s*(\d{1,2})(?::(\d{2}))?\s*", str(text or ""))
    if not found:
        return None
    hour, minute = int(found.group(1)), int(found.group(2) or 0)
    if hour > 23 or minute > 59:
        return None
    return time(hour, minute)


class Brief:
    """When the brief is due. `at()`: the setting's text, read each time (Settings can change
    it); `folder`: where brief.json is kept."""

    def __init__(self, at, folder: Path):
        self._at = at
        self._path = Path(folder) / FILE
        self._given: date | None = self._load()

    def _load(self) -> date | None:
        try:
            return date.fromisoformat(json.loads(self._path.read_text("utf-8"))["given"])
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def due(self, now: datetime) -> bool:
        """Set, after its time today (within WINDOW: not a "morning" brief at midnight), and
        not given today yet."""
        at = parse_time(self._at())
        if at is None or self._given == now.date():
            return False
        start = datetime.combine(now.date(), at)
        return start <= now < start + WINDOW

    def given(self, now: datetime) -> None:
        self._given = now.date()
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._path.write_text(json.dumps({"given": self._given.isoformat()}), "utf-8")
        except OSError:
            log.warning("Couldn't keep the day of the morning brief", exc_info=True)

    def note(
        self,
        reminders: list[str],
        mail: bool,
        calendar: bool,
        today: date,
        deadlines: list[str] | None = None,
    ) -> str:
        """What Claude is told before the first request of the day."""
        parts = [CALENDAR.format(day=today.isoformat())] if calendar else []
        if reminders:
            parts.append("- Reminders due today: " + "; ".join(reminders))
        else:
            parts.append("- Reminders due today: none")
        if deadlines:
            parts.append("- Upcoming tracked deadlines: " + "; ".join(deadlines))
        if mail:
            parts.append(MAIL)
        if not (mail or calendar):
            parts.append(NO_GOOGLE)
        at = parse_time(self._at())
        when = at.strftime("%H:%M") if at else "the morning"
        return NOTE.format(time=when, parts="\n".join(parts), ask=ASK) + "\n"


def due_today(pending: list[tuple[datetime, str]], now: datetime) -> list[str]:
    """The reminders still to ring today, as "14:30 call the bank"."""
    today = sorted((at, text) for at, text in pending if at.date() == now.date() and at >= now)
    return [f"{at:%H:%M} {text}" for at, text in today]

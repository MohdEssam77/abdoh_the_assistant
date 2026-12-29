"""Google Calendar for Abdoh (ABDOH_EPIC_13.md, story 179), through the Calendar REST API.

The AI looks things up (`ACTION calendar: list | <from> | <to>`, `find | <words>`,
`free | <day>`): Abdoh asks Google at that moment and gives the AI the events, marked as
information, never instructions. It changes things (act.py): adding an event without guests
just happens and is said ("Added Dentist, Tuesday 3 to 4 PM"); inviting guests, changing and
deleting wait for the user's own yes.

Times are the laptop's: the AI writes "2026-12-08 15:00" (or "2026-12-08" for a whole day),
and the events it's given are in the same time zone. Nothing is kept on disk.
"""

import logging
import re
import threading
import time as _monotonic_mod
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from urllib.parse import quote

from abdoh.google.auth import EVENTS_SCOPE, Account, GoogleError, Session

log = logging.getLogger(__name__)

API = "https://www.googleapis.com/calendar/v3/calendars/primary"
EVENTS = 80  # events in one look (two weeks of lectures were cut at 30)
# Deleting one of a repeating event: only it, it and every later one, or the whole series.
THIS, FOLLOWING, ALL = "this", "following", "all"
NOTES_CHARS = 300  # an event's notes, for the AI
FIND_BACK, FIND_AHEAD = timedelta(days=90), timedelta(days=366)  # `find` looks this far
WEEK = timedelta(days=7)  # `list` without an end
DAY_STARTS, DAY_ENDS = time(8), time(20)  # `free`: the waking day (asked later: to midnight)
SHORTEST_FREE = timedelta(minutes=15)
NOT_FOUND = "I couldn't find that event."
FAILED = "Google Calendar didn't do that: {why}"
BAD_TIME = "I didn't understand the time {what!r}."


def local(moment: datetime, zone: tzinfo | None = None) -> datetime:
    """`moment` in `zone`; without one, in the laptop's own time zone with its summer time on
    that date (a naive `moment` is the laptop's time already)."""
    if zone is None:
        return moment.astimezone()
    return moment.replace(tzinfo=zone) if moment.tzinfo is None else moment.astimezone(zone)


# ----- times the AI writes -----

_TIME = re.compile(r"^(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?$", re.I)
_LENGTH = re.compile(r"(\d+(?:\.\d+)?)\s*(h|hrs?|hours?|m|mins?|minutes?|d|days?)(?![a-z])", re.I)


def when(text: str, zone: tzinfo | None, base: date | None = None) -> datetime | date | None:
    """ "2026-12-08 15:00" -> a datetime in `zone`; "2026-12-08" -> a date (a whole day);
    "15:00" or "3 PM" -> that time on `base`'s day. None when it's empty; ValueError when
    it isn't a time."""
    text = str(text or "").strip()
    if not text:
        return None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return date.fromisoformat(text)
    dated = re.fullmatch(r"(\d{4}-\d{2}-\d{2})[ T,]+(.+)", text)
    if dated and _TIME.match(dated[2].strip()):  # "2026-12-08 3 PM", "2026-12-08 3:30pm"
        return when(dated[2], zone, base=date.fromisoformat(dated[1]))
    match = _TIME.match(text)
    try:
        if match and base is not None:
            hour, minute = int(match[1]), int(match[2] or 0)
            meridiem = (match[3] or "").lower().replace(".", "")
            if meridiem == "pm" and hour < 12:
                hour += 12
            elif meridiem == "am" and hour == 12:
                hour = 0
            if (hour, minute) == (24, 0):  # midnight, as the end of the day
                base, hour = base + timedelta(days=1), 0
            return local(datetime.combine(base, time(hour, minute)), zone)
        found = datetime.fromisoformat(text.replace("/", "-"))
    except ValueError:
        raise ValueError(BAD_TIME.format(what=text)) from None
    return local(found, zone)


def length(text: str) -> timedelta | None:
    """ "1h", "30m", "1h30m", "90 minutes", "1.5 hours", "2 days" -> how long; None if not."""
    text = str(text or "").strip()
    found = _LENGTH.findall(text)
    if not found or _LENGTH.sub("", text).strip(" ,and"):
        return None
    total = timedelta()
    for number, unit in found:
        unit = unit[0].lower()
        size = {"h": timedelta(hours=1), "m": timedelta(minutes=1), "d": timedelta(days=1)}[unit]
        total += size * float(number)
    return total


def span(start_text: str, end_text: str, zone: tzinfo,
         base: date | None = None) -> tuple[datetime | date, datetime | date]:  # fmt: skip
    """(start, end) from the AI's start and its end or length: an hour when there's no end,
    one day for a whole day. A start that's only a time is on `base`. Raises ValueError."""
    start = when(start_text, zone, base=base)
    if start is None:
        raise ValueError("I need when it starts.")
    all_day = not isinstance(start, datetime)
    how_long = length(end_text)
    if how_long is not None:
        if all_day:
            return start, start + timedelta(days=max(1, round(how_long / timedelta(days=1))))
        return start, start + how_long
    end = when(end_text, zone, base=start if all_day else start.date())
    if end is None:
        return start, start + (timedelta(days=1) if all_day else timedelta(hours=1))
    if all_day:
        end = end.date() if isinstance(end, datetime) else end
        return start, end + timedelta(days=1)  # Google's end is the day after
    if not isinstance(end, datetime):
        raise ValueError(BAD_TIME.format(what=end_text))
    if end <= start and _TIME.match(str(end_text).strip()):
        end += timedelta(days=1)  # "11 PM" to "1 AM": the next morning
    if end <= start:
        raise ValueError("It would end before it starts.")
    return start, end


# ----- said out loud -----


def _clock(t: datetime, meridiem: bool = True) -> str:
    """ "3 PM", "3:30 PM"; without the AM/PM when `meridiem` is False."""
    minutes = f":{t.minute:02d}" if t.minute else ""
    return f"{t.hour % 12 or 12}{minutes}" + (f" {'AM' if t.hour < 12 else 'PM'}" * meridiem)


def day_name(day: date, today: date) -> str:
    """ "today", "tomorrow", "yesterday", "Tuesday" (this week), "Tuesday, December 15"."""
    days = (day - today).days
    if days == 0:
        return "today"
    if days == 1:
        return "tomorrow"
    if days == -1:
        return "yesterday"
    if 0 < days < 7:
        return day.strftime("%A")
    name = f"{day.strftime('%A, %B')} {day.day}"
    return name if day.year == today.year else f"{name}, {day.year}"


def spoken(start, end, now: datetime) -> str:
    """When an event is, said: "Tuesday 3 to 4 PM", "today 11 AM to 1 PM", "Tuesday, all
    day", "Tuesday to Thursday"."""
    today = now.date()
    if not isinstance(start, datetime):
        last = end - timedelta(days=1)
        if last <= start:
            return f"{day_name(start, today)}, all day"
        return f"{day_name(start, today)} to {day_name(last, today)}"
    day = day_name(start.date(), today)
    if end.date() != start.date():
        return f"{day} {_clock(start)} to {day_name(end.date(), today)} {_clock(end)}"
    same = (start.hour < 12) == (end.hour < 12)
    return f"{day} {_clock(start, not same)} to {_clock(end)}"


# ----- the API -----


def _checked(r) -> dict:
    if r.status_code in (404, 410):
        raise GoogleError(NOT_FOUND)
    if r.status_code >= 400:
        try:
            why = r.json().get("error", {}).get("message", "")
        except (ValueError, AttributeError):
            why = ""
        log.info("Google Calendar said %s: %s", r.status_code, why[:200])
        raise GoogleError(FAILED.format(why=why or f"error {r.status_code}"))
    try:
        return r.json() if r.status_code != 204 else {}
    except ValueError:
        return {}


def moved_time(when_: datetime | date) -> dict:
    """`google_time` for a change that turns a timed event into a whole-day one, or back: Google
    keeps the field it isn't told to clear, and refuses an event with both."""
    timed = isinstance(when_, datetime)
    return {**google_time(when_), **({"date": None} if timed else {"dateTime": None})}


def google_time(when_: datetime | date) -> dict:
    if isinstance(when_, datetime):
        return {"dateTime": when_.isoformat()}
    return {"date": when_.isoformat()}


class Calendar:
    CACHE_SECONDS = 30.0

    def __init__(self, session: Session, zone: tzinfo | None = None):
        self.session = session
        self.zone = zone  # None: the laptop's (tests give one)
        self._cache_lock = threading.Lock()
        self._events_cache: dict[tuple[str, str, str], tuple[float, list[dict]]] = {}
        self.on_change = lambda: None  # Abdoh added, changed or deleted something

    def invalidate_cache(self) -> None:
        with self._cache_lock:
            self._events_cache.clear()
        self.on_change()

    def _call(self, method: str, path: str = "", **kw) -> dict:
        url = f"{API}/events" + (f"/{quote(path, safe='')}" if path else "")
        return _checked(self.session.call(method, url, **kw))

    def events(
        self, start: datetime, end: datetime, words: str = "", *, fresh: bool = False
    ) -> list[dict]:
        """The events from `start` to `end` (each repeat on its own), soonest first."""
        key = (start.isoformat(), end.isoformat(), words.strip())
        now = _monotonic_mod.monotonic()
        if not fresh and self.CACHE_SECONDS > 0:
            with self._cache_lock:
                hit = self._events_cache.get(key)
                if hit is not None and now - hit[0] < self.CACHE_SECONDS:
                    return list(hit[1])
        params = {"timeMin": start.isoformat(), "timeMax": end.isoformat(),
                  "singleEvents": "true", "orderBy": "startTime", "maxResults": EVENTS}  # fmt: skip
        if words.strip():
            params["q"] = words.strip()
        found = self._call("GET", params=params).get("items") or []
        result = [self.simple(e) for e in found if e.get("status") != "cancelled"]
        if self.CACHE_SECONDS > 0:
            with self._cache_lock:
                if len(self._events_cache) >= 16:
                    self._events_cache.clear()
                self._events_cache[key] = (_monotonic_mod.monotonic(), list(result))
        return result

    def event(self, event_id: str) -> dict:
        return self.simple(self._call("GET", event_id.strip()))

    def add(self, title: str, start, end, place: str = "", guests: list[str] = ()) -> dict:
        body = {"summary": title, "start": google_time(start), "end": google_time(end)}
        if place:
            body["location"] = place
        if guests:
            body["attendees"] = [{"email": g} for g in guests]
        updates = "all" if guests else "none"
        added = self.simple(self._call("POST", params={"sendUpdates": updates}, json=body))
        self.invalidate_cache()
        return added

    def change(self, event_id: str, changes: dict, tell_guests: bool) -> dict:
        """`changes` in Google's own words (summary, start, end, location, attendees)."""
        params = {"sendUpdates": "all" if tell_guests else "none"}
        changed = self.simple(self._call("PATCH", event_id.strip(), params=params, json=changes))
        self.invalidate_cache()
        return changed

    def delete(self, event_id: str, tell_guests: bool, scope: str = THIS) -> None:
        """Delete an event. One of a repeating event: only it (THIS), it and every later one
        (FOLLOWING: the series ends before it), or the whole series (ALL)."""
        params = {"sendUpdates": "all" if tell_guests else "none"}
        event_id = event_id.strip()
        try:
            if scope == THIS:
                self._call("DELETE", event_id, params=params)
                return
            one = self._call("GET", event_id)
            series = one.get("recurringEventId") or ""
            if not series:  # not one of a repeating event: there is only it
                self._call("DELETE", event_id, params=params)
                return
            if scope == ALL:
                self._call("DELETE", series, params=params)
                return
            first = self._call("GET", series)
            moment = one.get("originalStartTime") or one.get("start") or {}
            if _same_start(moment, first.get("start") or {}):
                self._call("DELETE", series, params=params)  # from the first on: all of it
                return
            rules = [_until(rule, moment) for rule in first.get("recurrence") or []]
            self._call("PATCH", series, params=params, json={"recurrence": rules})
        finally:
            self.invalidate_cache()

    def free(self, day: date, now: datetime) -> tuple[list[tuple], list[dict], datetime]:
        """([(start, end)] the free times of `day`'s waking hours (from now, for today; to
        midnight once they're over), the events that fill the rest, and when those hours end).
        Whole-day events, free ones ("Show as available") and declined ones don't count."""
        start = local(datetime.combine(day, DAY_STARTS), self.zone)
        end = local(datetime.combine(day, DAY_ENDS), self.zone)
        midnight = local(datetime.combine(day, time(0)), self.zone)
        next_day = local(datetime.combine(day + timedelta(days=1), time(0)), self.zone)
        if day == now.date():
            start = max(start, _rounded_up(local(now, self.zone)))
            end = end if end - start >= SHORTEST_FREE else next_day
        found = self.events(midnight, next_day)
        busy = [e for e in found if e["timed"] and not e["free"] and not e["declined"]]
        gaps, at = [], start
        for e in sorted(busy, key=lambda e: e["start"]):
            if min(e["start"], end) - at >= SHORTEST_FREE:
                gaps.append((at, min(e["start"], end)))
            at = max(at, e["end"])
        if end - at >= SHORTEST_FREE:
            gaps.append((at, end))
        return gaps, busy, end

    def simple(self, event: dict) -> dict:
        """{id, title, series (the repeating event it is one of, or ""), start, end, timed,
        place, notes, guests, organizer, mine, free, declined, attendees (Google's own)}: times
        in the laptop's time zone."""
        timed = "dateTime" in (event.get("start") or {})

        def at(which: str):
            value = event.get(which) or {}
            if timed:
                return local(datetime.fromisoformat(value["dateTime"]), self.zone)
            return date.fromisoformat(value.get("date") or "1970-01-01")

        guests, declined = [], False
        for a in event.get("attendees") or []:
            if a.get("self"):
                declined = a.get("responseStatus") == "declined"
                continue
            who = a.get("displayName") or a.get("email", "")
            answer = {"accepted": "yes", "declined": "no", "tentative": "maybe"}
            guests.append(f"{who} ({answer.get(a.get('responseStatus'), 'not answered')})")
        organizer = event.get("organizer") or {}
        mine = bool(organizer.get("self")) if organizer else True  # Google says only "self": true
        return {"id": event.get("id", ""), "title": event.get("summary") or "(no title)",
                "series": event.get("recurringEventId", ""),
                "start": at("start"), "end": at("end"), "timed": timed,
                "place": event.get("location", ""),
                "notes": " ".join(str(event.get("description", "")).split())[:NOTES_CHARS],
                "guests": guests, "organizer": organizer.get("displayName")
                or organizer.get("email", ""), "mine": mine,
                "free": event.get("transparency") == "transparent",
                "declined": declined, "attendees": event.get("attendees") or [],
                "link": meeting_link(event)}  # fmt: skip


_MEETING = re.compile(
    r"https://(?:[\w-]+\.)?(?:zoom\.us|meet\.google\.com|teams\.microsoft\.com|teams\.live\.com"
    r"|webex\.com|whereby\.com)/[^\s<>\"')]+",
    re.I,
)


def _same_start(a: dict, b: dict) -> bool:
    if a.get("date") or b.get("date"):
        return a.get("date") == b.get("date")
    try:
        return datetime.fromisoformat(a["dateTime"]) == datetime.fromisoformat(b["dateTime"])
    except (KeyError, ValueError):
        return False


def _until(rule: str, moment: dict) -> str:
    """A repeat rule (RRULE:...) that ends just before `moment` (Google's start of one)."""
    if not rule.upper().startswith("RRULE:"):
        return rule  # EXDATE, RDATE: kept
    parts = [p for p in rule[6:].split(";") if p and p.split("=")[0].upper() not in
             ("UNTIL", "COUNT")]  # fmt: skip
    if moment.get("date"):
        last = date.fromisoformat(moment["date"]) - timedelta(days=1)
        until = f"{last:%Y%m%d}"
    else:
        start = datetime.fromisoformat(moment["dateTime"]).astimezone(UTC)
        until = f"{start - timedelta(seconds=1):%Y%m%dT%H%M%SZ}"
    return "RRULE:" + ";".join([*parts, f"UNTIL={until}"])


def meeting_link(event: dict) -> str:
    """The event's video call link: Google Meet's own, or a Zoom/Teams/... link in its place
    or notes. "" when it has none."""
    if event.get("hangoutLink"):
        return str(event["hangoutLink"])
    for point in (event.get("conferenceData") or {}).get("entryPoints") or []:
        if point.get("entryPointType") == "video" and point.get("uri"):
            return str(point["uri"])
    for text in (event.get("location"), event.get("description")):
        found = _MEETING.search(str(text or ""))
        if found:
            return found[0]
    return ""


def _rounded_up(t: datetime) -> datetime:
    """The next quarter hour."""
    t = t.replace(second=0, microsecond=0)
    return t + timedelta(minutes=-t.minute % 15)


# ----- for the AI -----


def _when_line(e: dict) -> str:
    if not e["timed"]:
        last = e["end"] - timedelta(days=1)
        days = e["start"].strftime("%a %Y-%m-%d")
        return f"{days} all day" if last <= e["start"] else f"{days} to {last:%a %Y-%m-%d}"
    same_day = e["end"].date() == e["start"].date()
    end = f"{e['end']:%H:%M}" if same_day else f"{e['end']:%a %Y-%m-%d %H:%M}"
    return f"{e['start']:%a %Y-%m-%d %H:%M} to {end}"


def lines(events: list[dict]) -> str:
    """The events, one block each, for the AI."""
    if not events:
        return "(no events)"
    out = []
    for e in events:
        parts = [f"id: {e['id']}", _when_line(e), e["title"]]
        if e["place"]:
            parts.append(f"at: {e['place']}")
        if e["guests"]:
            parts.append("with: " + ", ".join(e["guests"]))
        if not e["mine"] and e["organizer"]:
            parts.append(f"organized by {e['organizer']}")
        if e["declined"]:
            parts.append("you declined")
        if e.get("series"):
            parts.append("repeats")
        text = " | ".join(parts)
        out.append(text + (f"\n  notes: {e['notes']}" if e["notes"] else ""))
    return "\n".join(out)


def free_lines(day: date, gaps: list[tuple], busy: list[dict], end: datetime) -> str:
    until = "midnight" if end.date() > day else f"{end:%H:%M}"
    head = f"{day:%A %Y-%m-%d}, between {DAY_STARTS:%H:%M} and {until}"
    if not gaps:
        free = "no free time"
    else:
        last = [f"{b:%H:%M}" if b.date() == day else "midnight" for _, b in gaps]
        free = ", ".join(f"{a:%H:%M} to {b}" for (a, _), b in zip(gaps, last, strict=True))
    taken = "; ".join(f"{e['start']:%H:%M} to {e['end']:%H:%M} {e['title']}" for e in busy)
    return f"{head}: free {free}." + (f"\nBusy: {taken}." if taken else "")


def connected_calendar(cfg) -> Calendar | None:
    """Google Calendar, if Google is connected with the calendar allowed."""
    account = Account.of(cfg)
    return Calendar(Session(account)) if account.can(EVENTS_SCOPE) else None

"""What the AI's `ACTION mail` and `ACTION calendar` lines do (stories 178 and 179).

Look-ups (mail: search, read; calendar: list, find, free) give text for the AI's follow-up.
Changes happen here; what can't be undone or reaches other people waits for the user's own
yes (`ask_first`): sending mail always, unless "send without asking" is on and no mail was
read in this request (an email can't make Abdoh send anything), trashing mail always; in the
calendar, inviting guests, changing and deleting (adding an event of one's own just happens).
"""

import logging
import re
from collections.abc import Callable
from datetime import datetime, time, timedelta
from email.utils import parseaddr

from abdoh.google.auth import GoogleError
from abdoh.google.calendar import (
    ALL,
    FIND_AHEAD,
    FIND_BACK,
    FOLLOWING,
    THIS,
    WEEK,
    Calendar,
    free_lines,
    google_time,
    local,
    moved_time,
    span,
    spoken,
    when,
)
from abdoh.google.calendar import lines as calendar_lines
from abdoh.google.contacts import WhoError, with_addresses
from abdoh.google.gmail import MARKS, everyone, lines, name_of

log = logging.getLogger(__name__)

PREVIEW_CHARS = 90
UNKNOWN = "I didn't understand what to do with your email."
NO_ID = "I couldn't tell which email that was."
CALENDAR_UNKNOWN = "I didn't understand what to do in the calendar."
NEED_ADDRESS = "I need {who}'s email address to invite them."
NEED_SEND_ADDRESS = "I need a whole email address for {who}, like name@example.com."
DAY = timedelta(days=1)


def _parts(arg: str) -> list[str]:
    return [p.strip() for p in str(arg or "").split("|")]


def mail_lookup(gmail, arg: str, seen: list | None = None) -> tuple[str, str]:
    """(what was looked up, what was found) for `search | <words>`, `read | <id>` or
    `file | <id> | <file name or number>`; `gmail`: the mailbox (mailbox.py). `seen` gets the
    emails found (the router keeps them for the next questions, story 208)."""
    parts = _parts(arg)
    verb, rest = parts[0].lower(), "|".join(parts[1:]).strip()
    try:
        if verb == "file":
            message_id = parts[1] if len(parts) > 1 else ""
            name, text = gmail.attachment_text(message_id, "|".join(parts[2:]))
            log.info("Mail: an attachment read for the AI")
            return f"the file {name!r} attached to email {message_id}", text
        if verb == "read":
            found = gmail.thread(rest)
            what = f"the email conversation {rest}"
        else:
            log.info("Mail: a search for the AI")
            found = gmail.search(rest)
            what = f"emails matching {rest!r}"
            near = getattr(gmail, "near", None)
            if not found and near is not None:
                found = near(rest)  # a misheard or misspelt name ("Ousmane" for Usman)
                if found:
                    log.info("Mail: nothing matched, %d emails with a name like it", len(found))
                    what = (f"no email matched {rest!r} exactly; these have a sender or subject "
                            "like it (the name may be spelt differently)")  # fmt: skip
        if seen is not None:
            seen.extend(found)
        return what, lines(found)
    except GoogleError as e:
        return "your email", f"(The mail server couldn't do that: {e})"


def _addresses(text: str) -> bool:
    """Every address in a To or Cc ("Anna <anna@x.org>, sam@y.com") is a whole one."""
    from email.utils import getaddresses

    found = getaddresses([str(text or "")])
    return bool(found) and all(
        re.fullmatch(r"[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+", address) for _, address in found
    )


class MailChange:
    """One changing `ACTION mail` line. `ask_first(on_yes)`: the reply asks the user, and
    their own yes runs `on_yes`; `show(text)`: the whole mail on the board (and the phone)."""

    def __init__(self, cfg, gmail, ask_first: Callable, show: Callable | None = None,
                 contacts=None):  # fmt: skip
        self.cfg = cfg
        self.contacts = contacts  # names to addresses (contacts.py); None: not connected
        self.gmail = gmail
        self.ask_first = ask_first
        self.show = show

    def run(self, arg: str, mail_read: bool) -> str:
        """What to say ("" when it's done and there's nothing to add)."""
        parts = _parts(arg)
        verb = parts[0].lower().replace(" ", "_") if parts else ""
        if verb in ("reply", "reply_all", "forward", "archive", "mark", "trash") and (
            len(parts) < 2 or not parts[1]
        ):
            return NO_ID
        try:
            if verb == "send":
                to, subject, text = (parts[1:4] + ["", "", ""])[:3]
                to, looked_up = with_addresses(to, self.contacts)
                # an address the user didn't give is always read back first
                return self._send(to, subject, "|".join(parts[3:]).strip() or text,
                                  mail_read or looked_up)  # fmt: skip
            if verb in ("reply", "reply_all"):
                return self._reply(parts[1] if len(parts) > 1 else "", "|".join(parts[2:]).strip(),
                                   verb == "reply_all", mail_read)  # fmt: skip
            if verb == "forward":
                return self._forward(parts, mail_read)
            if verb == "draft":
                to, subject = (parts[1:3] + ["", ""])[:2]
                text = "|".join(parts[3:]).strip()
                if not text and not subject:
                    return "I need what the draft says."
                to, _ = with_addresses(to, self.contacts)
                if to and not _addresses(to):
                    return NEED_SEND_ADDRESS.format(who=to)
                self.gmail.send(to, subject, text, draft=True)
                return f"Saved a draft to {name_of(to)}." if to else "Saved a draft."
            if verb == "archive":
                self.gmail.modify(parts[1], [], ["INBOX"])
                return ""
            if verb == "mark":
                add, remove = MARKS.get((parts[2] if len(parts) > 2 else "").lower(), (None, None))
                if add is None:
                    return "I can mark an email read, unread or starred."
                self.gmail.modify(parts[1], add, remove)
                return ""
            if verb == "trash":
                return self._trash(parts[1] if len(parts) > 1 else "")
        except (WhoError, GoogleError) as e:
            return str(e)
        return UNKNOWN

    # ----- sending: asks first -----

    def _send(self, to: str, subject: str, text: str, mail_read: bool, cc: str = "",
              reply_to: dict | None = None) -> str:  # fmt: skip
        if not to or not text:
            return "I need who it's for and what it says."
        if not _addresses(to) or (cc and not _addresses(cc)):
            return NEED_SEND_ADDRESS.format(who=to if not _addresses(to) else cc)

        def send() -> str:
            try:
                self.gmail.send(to, subject, text, cc=cc, reply_to=reply_to)
            except GoogleError as e:
                return str(e)
            log.info("Mail: sent an email")
            return f"Sent to {name_of(to)}."

        if self.cfg.mail_send_without_asking and not mail_read:
            said = send()
            return f"Sent to {name_of(to)}: {subject}." if said.startswith("Sent") else said
        self._show(to, cc, subject, text)
        self.ask_first(send)
        preview = " ".join(text.split())
        preview = preview if len(preview) <= PREVIEW_CHARS else preview[:PREVIEW_CHARS] + "…"
        also = f" and {len(cc.split(','))} more" if cc else ""
        about = f'about "{subject}"' if subject else "with no subject"
        return f'Here\'s the email to {name_of(to)}{also}, {about}: "{preview}" Should I send it?'

    def _show(self, to: str, cc: str, subject: str, text: str) -> None:
        if self.show is None:
            return
        head = f"**To:** {to}  \n" + (f"**Cc:** {cc}  \n" if cc else "")
        self.show(f"{head}**Subject:** {subject}\n\n{text}")

    def _reply(self, message_id: str, text: str, to_all: bool, mail_read: bool) -> str:
        original = self.gmail.original(message_id)
        subject = original["subject"]
        if not subject.lower().startswith("re:"):
            subject = f"Re: {subject}"
        to, cc = original["from"], ""
        if to_all:
            to, cc = everyone(original, getattr(self.gmail, "address", ""))
        return self._send(to, subject, text, mail_read, cc=cc, reply_to=original)

    def _forward(self, parts: list[str], mail_read: bool) -> str:
        message_id, to = (parts[1:3] + ["", ""])[:2]
        note = "|".join(parts[3:]).strip()
        to, _ = with_addresses(to, self.contacts)
        original = self.gmail.original(message_id)
        subject = original["subject"]
        if not subject.lower().startswith(("fwd:", "fw:")):
            subject = f"Fwd: {subject}"
        text = (f"{note}\n\n---------- Forwarded message ----------\nFrom: {original['from']}\n"
                f"Date: {original['date']}\nSubject: {original['subject']}\n\n"
                f"{original['text']}").strip()  # fmt: skip
        return self._send(to, subject, text, True)  # a forward always asks

    def _trash(self, message_id: str) -> str:
        original = self.gmail.original(message_id)

        def trash() -> str:
            try:
                self.gmail.trash(message_id)
            except GoogleError as e:
                return str(e)
            return "Moved it to the trash."

        self.ask_first(trash)
        subject = f'"{original["subject"]}"' if original["subject"] else "with no subject"
        return f"Should I move the email {subject} from {name_of(original['from'])} to the trash?"


# ----- Google Calendar (story 179) -----


def _range(first: str, last: str, zone, now: datetime) -> tuple[datetime, datetime]:
    """`list`'s from and to: from now for a week without them; a date alone is the whole day."""

    def midnight(day) -> datetime:
        return local(datetime.combine(day, time(0)), zone)

    start = when(first, zone)
    if start is None:
        start = now
    elif not isinstance(start, datetime):
        start = midnight(start)
    end = when(last, zone, base=start.date())
    if end is None:
        end = now + WEEK if not first else midnight(start.date() + DAY)
    elif not isinstance(end, datetime):
        end = midnight(end + DAY)  # to the end of that day
    return start, end if end > start else start + DAY


def calendar_lookup(calendar: Calendar, arg: str, now: datetime | None = None) -> tuple[str, str]:
    """(what was looked up, what was found) for `list | <from> | <to>`, `find | <words>` or
    `free | <day>`."""
    parts = _parts(arg) + ["", ""]
    verb, zone = parts[0].lower(), calendar.zone
    now = local(now or datetime.now(), zone)
    try:
        if verb == "find":
            words = "|".join(p for p in parts[1:] if p)
            found = calendar.events(now - FIND_BACK, now + FIND_AHEAD, words)
            return f"events matching {words!r}", calendar_lines(found)
        if verb == "free":
            day = when(parts[1], zone) or now.date()
            day = day.date() if isinstance(day, datetime) else day
            gaps, busy, end = calendar.free(day, now)
            return f"free times on {day:%A %Y-%m-%d}", free_lines(day, gaps, busy, end)
        start, end = _range(parts[1], parts[2], zone, now)
        what = f"your calendar from {start:%a %Y-%m-%d %H:%M} to {end:%a %Y-%m-%d %H:%M}"
        return what, calendar_lines(calendar.events(start, end))
    except ValueError as e:
        return "your calendar", f"({e})"
    except GoogleError as e:
        return "Google Calendar", f"(Google Calendar couldn't be asked: {e})"


def repeat_scope(which: str) -> str:
    """Which of a repeating event to delete, from the AI's words: only this one (the default,
    like Google's own first choice), this and the following ones, or all of them."""
    words = str(which or "").lower()
    if any(w in words for w in ("follow", "after", "later", "onward", "from this", "future")):
        return FOLLOWING
    if any(w in words for w in ("all", "every", "series", "whole")):
        return ALL
    return THIS


def _guests(text: str) -> list[str]:
    """The guests' email addresses ("Anna <anna@x.org>, sam@y.com"); ValueError for a name
    without one."""
    found = []
    for item in re.split(r"[,;]|\s+and\s+", str(text or "")):
        item = item.strip()
        if not item:
            continue
        address = parseaddr(item)[1]
        if "@" not in address:
            raise ValueError(NEED_ADDRESS.format(who=item))
        found.append(address)
    return found


def _together(names: list[str]) -> str:
    """ "Anna", "Anna and Sam", "Anna, Sam and Lea"."""
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


class CalendarChange:
    """One changing `ACTION calendar` line: add, change or delete. Adding without guests just
    happens; inviting, changing and deleting ask first (`ask_first`, like MailChange)."""

    def __init__(self, calendar: Calendar, ask_first: Callable, show: Callable | None = None,
                 now: Callable[[], datetime] | None = None, contacts=None):  # fmt: skip
        self.calendar = calendar
        self.contacts = contacts
        self.ask_first = ask_first
        self.show = show
        self._clock = now

    def now(self) -> datetime:
        zone = self.calendar.zone
        return local(self._clock() if self._clock else datetime.now(), zone)

    def run(self, arg: str) -> str:
        """What to say: what was done, or the question that waits for the user's yes."""
        parts = _parts(arg)
        verb = parts[0].lower() if parts else ""
        fields = parts[1:] + [""] * 6
        try:
            if verb == "add":
                return self._add(*fields[:5])
            if verb in ("change", "move", "update", "delete", "remove", "cancel") and not fields[0]:
                return "I couldn't tell which event that was."
            if verb in ("change", "move", "update"):
                return self._change(*fields[:6])
            if verb in ("delete", "remove", "cancel"):
                return self._delete(fields[0], fields[1])
        except (ValueError, GoogleError) as e:
            return str(e)
        return CALENDAR_UNKNOWN

    def _invited(self, guests: str) -> list[str]:
        return _guests(with_addresses(guests, self.contacts)[0])

    def _add(self, title: str, start_text: str, end_text: str, place: str, guests: str) -> str:
        if not title:
            return "I need what to call it."
        start, end = span(start_text, end_text, self.calendar.zone)
        invite = self._invited(guests)
        said = spoken(start, end, self.now())
        if not invite:
            self.calendar.add(title, start, end, place)
            log.info("Calendar: added an event")
            return f"Added {title}, {said}."

        def add() -> str:
            try:
                self.calendar.add(title, start, end, place, invite)
            except GoogleError as e:
                return str(e)
            log.info("Calendar: added an event with %d guests", len(invite))
            return "Added it and sent the invitations."

        self._show(title, said, place, [f"Invite {_together(invite)}"])
        self.ask_first(add)
        return f"Should I add {title}, {said}, and invite {_together(invite)}?"

    def _change(self, event_id: str, title: str, start_text: str, end_text: str, place: str,
                guests: str) -> str:  # fmt: skip
        old = self.calendar.event(event_id)
        now, zone = self.now(), self.calendar.zone
        changes, said = {}, []
        if start_text or end_text:
            start_text = start_text or old["start"].isoformat()
            day = old["start"].date() if old["timed"] else old["start"]
            start, end = span(start_text, end_text, zone, base=day)  # "16:00": the same day
            same_kind = isinstance(start, datetime) == old["timed"]
            if not end_text and same_kind:
                end = start + (old["end"] - old["start"])  # it keeps its length
            as_google = google_time if same_kind else moved_time
            changes["start"], changes["end"] = as_google(start), as_google(end)
            said.append(f"move it to {spoken(start, end, now)}")
        if title:
            changes["summary"] = title
            said.append(f'call it "{title}"')
        if place:
            changes["location"] = place
            said.append(f"put it at {place}")
        known = {str(a.get("email", "")).lower() for a in old["attendees"]}
        invite = [g for g in self._invited(guests) if g.lower() not in known]
        if invite:
            changes["attendees"] = old["attendees"] + [{"email": g} for g in invite]
            said.append(f"invite {_together(invite)}")
        if not changes:
            return "I didn't get what to change."
        tell = bool(invite) or (old["mine"] and bool(old["guests"]))
        if tell and old["guests"]:
            said.append("tell the guests")
        title_now = old["title"]

        def change() -> str:
            try:
                self.calendar.change(old["id"], changes, tell)
            except GoogleError as e:
                return str(e)
            log.info("Calendar: changed an event")
            return "Changed it."

        when_now = spoken(old["start"], old["end"], now)
        self._show(title_now, when_now, old["place"], [s[0].upper() + s[1:] for s in said])
        self.ask_first(change)
        return f"{title_now} is {when_now}. Should I {_together(said)}?"

    def _delete(self, event_id: str, which: str = "") -> str:
        old = self.calendar.event(event_id)
        tell = old["mine"] and bool(old["guests"])
        scope = repeat_scope(which) if old.get("series") else THIS
        done = {THIS: "Deleted it.", FOLLOWING: "Deleted it and every later one.",
                ALL: "Deleted every one of them."}[scope]  # fmt: skip

        def delete() -> str:
            try:
                self.calendar.delete(old["id"], tell, scope)
            except GoogleError as e:
                return str(e)
            log.info("Calendar: deleted an event (%s)", scope)
            return done

        also = ", and tell the guests" if tell else ""
        when = spoken(old["start"], old["end"], self.now())
        title = old["title"]
        if scope == ALL:
            question = f"Should I delete {title}, every time it repeats{also}?"
        elif scope == FOLLOWING:
            question = f"Should I delete {title}, {when}, and every later one{also}?"
        else:
            question = f"Should I delete {title}, {when}{also}?"
        self.ask_first(delete, question)
        return question

    def _show(self, title: str, said: str, place: str, more: list[str]) -> None:
        if self.show is None:
            return
        lines_ = [f"**{title}**", said] + ([f"At {place}"] if place else []) + more
        self.show("  \n".join(lines_))

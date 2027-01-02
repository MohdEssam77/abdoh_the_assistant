"""Away replies (ABDOH_EPIC_25.md, story 323).

"I'm out until 6, tell people who write that I'll answer later": an away period, until a time
or until "I'm back". Meanwhile someone who writes to the user in a private chat (never a group,
a channel or the user's own chat) gets the reply once in that period. Who gets it is the user's
choice each time: only their contacts (saved in the app or in Google Contacts; on Telegram,
which has no saved names, also anyone they wrote to before), or everyone.

An answer that is itself an automatic reply ("auto-reply", "out of office", the same words
twice in a row, our own reply's words) never gets one, so two auto-replies can't loop. Kept in
`<app_dir>/away.json`, so a restart goes on until its end; it runs while Abdoh runs.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from abdoh.chat_apps import APPS, Chat, ChatAppError, ChatApps, Message
from abdoh_core.files import read_saved, write_atomic

log = logging.getLogger(__name__)

FILE = "away.json"
CONTACTS, EVERYONE = "contacts", "everyone"
AUDIENCES = {CONTACTS: "only your contacts", EVERYONE: "everyone who writes privately"}
MOST = 60  # replies in one away period, at most (nothing in bulk)
_AUTO = re.compile(
    r"auto(matic)?[- ]?(reply|replies|response|message|antwort)|away message|"
    r"out of (the )?office|i'?m (currently )?(away|out of office|unavailable)|"
    r"abwesenheit|رد تلقائي",
    re.I,
)
_CONTACT_WORDS = re.compile(r"\b(contacts?|people i know|friends|known|saved)\b|جهات", re.I)
_EVERYONE_WORDS = re.compile(r"\b(every ?(one|body)|any ?(one|body)|all|all of them)\b|الكل", re.I)


def audience_of(words: str) -> str:
    """'just contacts' -> contacts, 'everybody' -> everyone, else ''."""
    words = str(words or "")
    if _CONTACT_WORDS.search(words):
        return CONTACTS
    if _EVERYONE_WORDS.search(words):
        return EVERYONE
    return ""


def apps_of(words: str, linked: list[str]) -> list[str]:
    said = {ChatApps.app_id(w) for w in re.split(r"[,\s/]+", str(words or ""))}
    return [a for a in linked if a in said] or list(linked)


def until_of(words: str, now: float) -> float:
    """'2026-12-22 18:00' (the AI writes it so) -> time.time(); 0 for 'back', '' or a time
    that already passed."""
    words = str(words or "").strip()
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d"):
        try:
            at = datetime.strptime(words[:16], fmt).timestamp()
        except ValueError:
            continue
        return at if at > now else 0.0
    return 0.0


def when_words(until: float) -> str:
    if not until:
        return "until you're back"
    at = datetime.fromtimestamp(until)
    day = "" if at.date() == datetime.now().date() else at.strftime(" on %a %d %b")
    return f"until {at.strftime('%H:%M')}{day}"


@dataclass
class Period:
    text: str
    until: float  # time.time(); 0: until the user is back
    audience: str
    apps: list[str]
    started: float
    answered: dict[str, str] = field(default_factory=dict)  # "app:chat" -> the name
    last_text: dict[str, str] = field(default_factory=dict)  # "app:chat" -> what came last


class Away:
    """The away period. `is_contact(name)`: in the user's Google Contacts; `tell(words)`: Abdoh
    says it (the end); `on_change(view)`: the window and the phone redraw."""

    def __init__(self, folder: Path, hub: ChatApps, is_contact: Callable[[str], bool],
                 tell: Callable[[str], None], now: Callable[[], float] = time.time,
                 on_change: Callable[[dict | None], None] | None = None,
                 start: Callable[[Callable[[], None]], None] | None = None):  # fmt: skip
        self._path = Path(folder) / FILE
        self._hub = hub
        self._is_contact = is_contact
        self._tell = tell
        self._now = now
        self._on_change = on_change or (lambda view: None)
        self._start = start or (lambda fn: threading.Thread(target=fn, daemon=True,
                                                            name="abdoh-away").start())  # fmt: skip
        self._lock = threading.Lock()
        self._replying = threading.Lock()  # one reply at a time
        self.period: Period | None = self._load()
        hub.listen(self._news)

    # ----- kept -----

    def _load(self) -> Period | None:
        def parse(text: str) -> Period | None:
            data = json.loads(text)
            return Period(**data) if data else None

        return read_saved(self._path, None, parse)

    def _save(self) -> None:
        try:
            data = asdict(self.period) if self.period else {}
            write_atomic(self._path, json.dumps(data, indent=1, ensure_ascii=False))
        except OSError:
            log.warning("Couldn't keep the away period", exc_info=True)
        self._on_change(self.view())

    # ----- the user -----

    def view(self) -> dict | None:
        p = self.period
        if p is None:
            return None
        names = list(p.answered.values())
        return {"text": p.text, "until": p.until, "when": when_words(p.until),
                "audience": p.audience, "audience_words": AUDIENCES[p.audience],
                "apps": [APPS.get(a, a) for a in p.apps], "answered": names,
                "count": len(names)}  # fmt: skip

    def describe(self, text: str, until: float, audience: str, apps: list[str]) -> str:
        where = " and ".join(APPS.get(a, a) for a in apps)
        who = AUDIENCES.get(audience, "")
        return (f"{when_words(until).capitalize()}, {who or 'people'} who write to you "
                f"privately on {where} get: “{text}”")  # fmt: skip

    def start(self, text: str, until: float, audience: str, apps: list[str]) -> str:
        text = " ".join(str(text or "").split())
        if not text:
            return "Tell me what the away reply should say."
        if not apps:
            return "Link WhatsApp or Telegram on the Connectors page first."
        with self._lock:
            self.period = Period(text, until, audience if audience in AUDIENCES else CONTACTS,
                                 list(apps), self._now())  # fmt: skip
            self._save()
        log.info("Away period started (%s, %s)", when_words(until), audience)
        return (f"Done: {self.describe(text, until, self.period.audience, apps)}. It works "
                "while Abdoh runs and the computer is awake.")  # fmt: skip

    def set_audience(self, audience: str) -> str:
        with self._lock:
            if self.period is None:
                return "You aren't away."
            if audience not in AUDIENCES:
                return "Only your contacts, or everyone?"
            self.period.audience = audience
            self._save()
        return f"Okay: {AUDIENCES[audience]} get your away reply now."

    def back(self, said: bool = True) -> str:
        with self._lock:
            p, self.period = self.period, None
            if p is None:
                return "You weren't away."
            self._save()
        names = list(p.answered.values())
        if not names:
            words = "You're back. Nobody got your away reply."
        elif len(names) == 1:
            words = f"You're back. {names[0]} got your away reply."
        else:
            listed = ", ".join(names[:-1]) + f" and {names[-1]}"
            words = f"You're back. {len(names)} people got your away reply: {listed}."
        log.info("Away period ended: %d replies", len(names))
        if not said:
            self._tell(words)
        return words

    def tick(self) -> None:
        """Called every half minute: the period ends at its time."""
        p = self.period
        if p is not None and p.until and self._now() >= p.until:
            self.back(said=False)

    # ----- someone wrote -----

    def _news(self, app_id: str, chat: Chat, messages: list[Message]) -> None:
        p = self.period
        if p is None or app_id not in p.apps or chat.group or chat.kind == "self":
            return
        if p.until and self._now() >= p.until:
            return
        key = f"{app_id}:{chat.id}"
        if key in p.answered or len(p.answered) >= MOST:
            return
        self._start(lambda: self._reply(app_id, chat, key))

    def _reply(self, app_id: str, chat: Chat, key: str) -> None:
        with self._replying:
            p = self.period
            if p is None or key in p.answered:
                return
            try:
                app = self._hub.ready(app_id)
                chat, messages = app.read(chat, 8)  # opens it: now it's known what it is
                self._hub.remember_kind(app_id, chat)
            except ChatAppError as e:
                log.info("No away reply: %s", e)
                return
            if chat.kind != "private":
                log.info("No away reply: a %s chat", chat.kind)
                return
            incoming = [m for m in messages if not m.from_me]
            if not incoming:
                return
            last = incoming[-1].text.strip()
            if _AUTO.search(last) or last == p.text or last == p.last_text.get(key):
                log.info("No away reply: that message looks automatic")
                p.last_text[key] = last
                return
            p.last_text[key] = last
            if p.audience == CONTACTS and not self._known(app_id, chat, messages):
                log.info("No away reply: not one of your contacts")
                return
            if self.period is not p or (p.until and self._now() >= p.until):
                log.info("No away reply: you're back")  # while the chat was being read
                return
            try:
                app.send(chat, p.text)
            except ChatAppError as e:
                log.warning("Couldn't send an away reply: %s", e)
                return
            with self._lock:
                if self.period is p:
                    p.answered[key] = chat.name
                    self._save()
            log.info("Sent an away reply on %s", APPS.get(app_id, app_id))

    def _known(self, app_id: str, chat: Chat, messages: list[Message]) -> bool:
        try:
            if self._is_contact(chat.name):
                return True
        except Exception:
            log.debug("Couldn't look in the contacts", exc_info=True)
        if app_id == "telegram":  # no saved names there: someone the user wrote to
            return any(m.from_me for m in messages)
        return chat.saved

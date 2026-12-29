"""Today's chat as the window shows it, kept on this computer (`conversations/chat.json`): it's
still there when you quit Abdoh and open it again. A new day (at 4 in the morning,
conversations.day_of) starts with an empty one; what was said stays on the Memory page.

`ChatLines` turns the daemon's events into the chat's lines. The window (ui/api.py) has one, and
`DayChat` keeps its own in the file. Nothing is written with memory or "Keep conversations" off.
"""

import json
import logging
import threading
from collections import deque
from collections.abc import Iterable
from pathlib import Path

from abdoh import conversations
from abdoh.config import Config
from abdoh.conversations import CHAT, FOLDER, keeping
from abdoh_core.files import read_text, write_atomic

log = logging.getLogger(__name__)

HISTORY = 200
# A card (a table, math, code...) in the chat: CARD_MARK, its id, a NUL, then its text.
CARD_MARK = "\x00card "
# An email in the chat: MAIL_MARK, its key, a NUL, then its card as JSON.
MAIL_MARK = "\x00mail "
KINDS = frozenset(
    {
        "history",
        "history_replace",
        "not_for_me",
        "chat_card",
        "mail_view",
        "chat_clear",
        "chat_back",
    }
)


def mail_card(shown: dict) -> dict:
    """What the page needs to draw an email's card (its HTML comes from mail_page)."""
    card = {k: shown.get(k, "") for k in ("key", "id", "from", "to", "cc", "date", "subject")}
    card["html"] = bool(shown.get("html"))
    card["remote"] = bool(shown.get("remote"))
    card["text"] = "" if card["html"] else str(shown.get("text") or "")[:20_000]
    card["attachments"] = list(shown.get("attachments") or [])
    return card


def forget(lines: deque[str], line: str) -> bool:
    """Take the last one that says this out of the chat."""
    for i in range(len(lines) - 1, -1, -1):
        if lines[i] == line:
            del lines[i]
            return True
    return False


class ChatLines:
    """The chat, line by line: "You: ...", "Abdoh: ...", and the cards and emails between."""

    def __init__(self, lines: Iterable[str] = ()):
        self._lines: deque[str] = deque(lines, maxlen=HISTORY)

    def __iter__(self):
        return iter(self._lines)

    def clear(self) -> None:
        self._lines.clear()

    def take(self, kind: str, value) -> None:
        """One event of KINDS."""
        lines = self._lines
        if kind == "history":
            lines.append(value)
        elif kind == "history_replace":  # what you said, heard better now
            if lines and str(lines[-1]).startswith("You: "):
                lines[-1] = value
            else:
                lines.append(value)
        elif kind == "not_for_me":  # you said it to someone else: it isn't kept
            forget(lines, f"You: {value}")
        elif kind == "chat_card":  # where it came first, and replaced while it grows
            mark = f"{CARD_MARK}{value['id']}\x00"
            line = mark + str(value.get("text") or "")
            at = next((i for i, h in enumerate(lines) if h.startswith(mark)), None)
            if at is None:
                lines.append(line)
            else:
                lines[at] = line
        elif kind == "mail_view":
            lines.append(f"{MAIL_MARK}{value['key']}\x00{json.dumps(mail_card(value))}")
        elif kind == "chat_clear":
            lines.clear()
        elif kind == "chat_back":  # deleting today was undone: before what came since
            since = list(lines)
            lines.clear()
            lines.extend([*value, *since])


def path_of(cfg: Config) -> Path:
    return cfg.app_dir / FOLDER / CHAT


def load(cfg: Config, day=None) -> list[str]:
    """The lines kept of `day` (today)."""
    if not keeping(cfg):
        return []
    try:
        data = json.loads(read_text(path_of(cfg)))
        if data["day"] == (day or conversations.today()).isoformat():
            return [line for line in data["lines"] if isinstance(line, str)]
    except FileNotFoundError:
        pass
    except (OSError, ValueError, KeyError, TypeError):
        log.warning("Couldn't read today's chat", exc_info=True)
    return []


def texts(lines: Iterable[str]) -> list[str]:
    """What was said, without the cards and emails (the phone shows those otherwise)."""
    return [line for line in lines if not line.startswith("\x00")]


def cards(lines: Iterable[str]) -> list[str]:
    """The text of each card."""
    return [line.split("\x00", 2)[2] for line in lines if line.startswith(CARD_MARK)]


def _to_keep(line: str) -> str:
    """An email's words stay in your mailbox: only who wrote what about is kept, and the page
    says to ask for it again."""
    if not line.startswith(MAIL_MARK):
        return line
    head, _, data = line[1:].partition("\x00")
    card = {**json.loads(data), "text": "", "html": True, "remote": False, "attachments": []}
    return f"\x00{head}\x00{json.dumps(card)}"


class DayChat:
    """Keeps today's chat in its file, a moment after each change."""

    SAVE_AFTER = 2.0  # an answer's lines come close together

    def __init__(self, cfg: Config, bus, today=None):
        self.cfg = cfg
        self.bus = bus
        self._today = today or conversations.today  # looked up now: a test can set the day
        self._day = self._today()
        self._chat = ChatLines(load(cfg, self._day))
        self._lock = threading.Lock()
        self._writing = threading.Lock()
        self._timer: threading.Timer | None = None

    def start(self) -> None:
        self.bus.listen(self.on_event)

    def lines(self) -> list[str]:
        with self._lock:
            return list(self._chat)

    def on_event(self, kind: str, value) -> None:
        if kind not in KINDS:
            return
        with self._lock:
            if (today := self._today()) != self._day:
                self._day = today
                self._chat.clear()
            self._chat.take(kind, value)
            if self._timer is None:
                self._timer = threading.Timer(self.SAVE_AFTER, self.save)
                self._timer.daemon = True
                self._timer.start()

    def save(self) -> None:
        with self._writing:
            with self._lock:
                timer, self._timer = self._timer, None
                day, lines = self._day, list(self._chat)
            if timer is not None:
                timer.cancel()
            path = path_of(self.cfg)
            try:
                if lines and keeping(self.cfg):
                    kept = {"day": day.isoformat(), "lines": [_to_keep(line) for line in lines]}
                    write_atomic(path, json.dumps(kept, ensure_ascii=False))
                else:
                    path.unlink(missing_ok=True)
            except OSError:
                log.warning("Couldn't keep today's chat", exc_info=True)

    def close(self) -> None:
        self.bus.unlisten(self.on_event)
        self.save()

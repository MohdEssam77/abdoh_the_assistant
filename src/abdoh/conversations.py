"""Your conversations: what you said to Abdoh and what it answered, one file a day
(`conversations/2026-11-25.jsonl` in Abdoh's folder), kept on this computer for
`conversation_days` (7) and then deleted. With memory or the Memory page's "Keep conversations"
switch off, nothing new is kept. Each finished day also gets a summary, written by the AI
(day_summary.py) and kept for `summary_days` (a year): all in one readable file, `diary.md`. (One
file a day took 3 s to read after a year of them: Windows' virus scan looks at each.)

One line per exchange: the time, what you said (or typed), what Abdoh answered, the mode and
the role at the time, and what that answer put on the board. Not what Abdoh says by itself
(timers, reminders). Claude sees a part only when you ask about an earlier conversation.

A new day starts at 4 in the morning (`day_of`): what's said after midnight belongs to the
evening before, so a late talk isn't cut in two.
"""

import json
import logging
import re
import threading
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from abdoh_core.files import read_bytes, read_text, write_atomic, write_bytes
from abdoh_core.text import utf8
from abdoh_core.undo import FileBefore

log = logging.getLogger(__name__)

FOLDER = "conversations"
CHAT = "chat.json"  # today's chat as the window shows it (day_chat.py)
DAYS, SUMMARY_DAYS = 7, 365
WAITING_DAYS = 30  # a day without its summary yet keeps its words this long at most
DIARY = "diary.md"  # the days' summaries
DIARY_HEAD = "# What you talked about with Abdoh, day by day\n\n"
# Longest text kept per exchange: a request, an answer, a board (it may hold a drawing).
MAX_YOU, MAX_ABDOH, MAX_BOARD = 2_000, 8_000, 20_000
DAY_STARTS = 4  # o'clock
_NAME = re.compile(r"^(\d{4}-\d{2}-\d{2})\.jsonl$")
_DAY_LINE = re.compile(r"^## (\d{4}-\d{2}-\d{2})\b[ :]*(.*)$", re.MULTILINE)
_TOPICS = "Topics:"
_DAYS: dict[Path, tuple] = {}  # ... and each day's exchanges, the same way
MOST_DAYS = 64
_READ: dict[Path, tuple] = {}  # each diary as it was read last: ((time, size), its days)
_LOCK = threading.Lock()  # the daemon writes, the window reads and deletes
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December")  # fmt: skip


def day_of(at: datetime) -> date:
    """The day `at` belongs to: 1:30 on Tuesday night is still Monday's conversation."""
    return (at - timedelta(hours=DAY_STARTS)).date()


def today() -> date:
    return day_of(datetime.now())


def keeping(cfg) -> bool:
    """Are conversations kept (memory, and the Memory page's "Keep conversations")?"""
    return bool(cfg.memory and cfg.keep_conversations)


def _around(text: str, words: list[str], long: int = 160) -> str:
    """The part of `text` with the first of `words`, on one line."""
    line = " ".join(text.split())
    at = min((i for w in words if (i := line.lower().find(w)) >= 0), default=0)
    start = 0 if at < long // 2 else line.rfind(" ", 0, at - 30) + 1
    part = line[start : start + long]
    return ("…" if start else "") + part + ("…" if start + long < len(line) else "")


@dataclass
class Exchange:
    """One request and its answer."""

    at: datetime
    you: str
    abdoh: str
    typed: bool = False
    mode: str = ""
    role: str = ""
    board: str = ""

    def as_item(self) -> dict:
        """For the Memory page."""
        item = asdict(self)
        item["at"] = f"{self.at:%H:%M}"
        return item

    def line(self) -> str:
        data = {"at": self.at.isoformat(timespec="seconds"), "you": self.you, "abdoh": self.abdoh}
        more = {"typed": self.typed, "mode": self.mode, "role": self.role, "board": self.board}
        data.update({k: v for k, v in more.items() if v})  # only what there is
        return json.dumps(data, ensure_ascii=False)

    @classmethod
    def read(cls, line: str) -> "Exchange | None":
        try:
            data = json.loads(line)
            return cls(
                at=datetime.fromisoformat(data["at"]),
                you=str(data.get("you", "")),
                abdoh=str(data.get("abdoh", "")),
                typed=bool(data.get("typed", False)),
                mode=str(data.get("mode", "")),
                role=str(data.get("role", "")),
                board=str(data.get("board", "")),
            )
        except (ValueError, KeyError, TypeError):
            return None  # a broken line (cut off when the computer went off): skipped


@dataclass
class Summary:
    """A finished day in short."""

    day: date
    headline: str  # "Fixed the login, planned the Lisbon trip"
    text: str  # its points
    topics: str = ""  # words to find it by

    def as_text(self) -> str:
        text = re.sub(r"(?m)^#+ (.*)$", r"**\1**", self.text)  # only days have a heading
        return f"## {self.day} {self.headline}\n\n{text}\n\n{_TOPICS} {self.topics}\n\n"


def read_diary(text: str) -> dict[date, Summary]:
    """The days of a diary, also when you changed something in it."""
    days: dict[date, Summary] = {}
    found = list(_DAY_LINE.finditer(text))
    for i, head in enumerate(found):
        try:
            day = date.fromisoformat(head[1])
        except ValueError:
            continue
        end = found[i + 1].start() if i + 1 < len(found) else len(text)
        lines = text[head.end() : end].strip().splitlines()
        topics = lines.pop()[len(_TOPICS) :] if lines and lines[-1].startswith(_TOPICS) else ""
        days[day] = Summary(day, head[2].strip(), "\n".join(lines).strip(), topics.strip())
    return days


def day_label(day: date, today: date) -> str:
    """Today, Yesterday, or "Monday 23 November" (in English, whatever Windows' language)."""
    if day == today:
        return "Today"
    if day == today - timedelta(days=1):
        return "Yesterday"
    label = f"{WEEKDAYS[day.weekday()]} {day.day} {MONTHS[day.month - 1]}"
    return label if day.year == today.year else f"{label} {day.year}"


def _cut(text: str, limit: int) -> str:
    text = str(text or "").strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


class Conversations:
    """The conversations folder. `summarize`: finished days get a summary. `now` is for tests."""

    def __init__(self, folder: Path, days: int = DAYS, now=None,
                 summary_days: int = SUMMARY_DAYS, summarize: bool = False):  # fmt: skip
        self.folder = Path(folder)
        self.days = max(1, int(days))
        self.summary_days = max(self.days, int(summary_days))
        self.summarize = summarize
        self._now = now or (lambda: datetime.now())

    @classmethod
    def of(cls, cfg) -> "Conversations":
        """Kept as the settings say."""
        return cls(cfg.app_dir / FOLDER, cfg.conversation_days, summary_days=cfg.summary_days,
                   summarize=cfg.day_summaries)  # fmt: skip

    def _path(self, day: date) -> Path:
        return self.folder / f"{day:%Y-%m-%d}.jsonl"

    def _files(self) -> dict[date, Path]:
        found: dict[date, Path] = {}
        if not self.folder.is_dir():
            return found
        for path in self.folder.iterdir():
            match = _NAME.match(path.name)
            if match and path.is_file():
                try:
                    found[date.fromisoformat(match[1])] = path
                except ValueError:
                    continue
        return found

    def today(self) -> date:
        return day_of(self._now())

    def oldest_kept(self) -> date:
        """The first day still kept: exchanges from before it are deleted."""
        return self.today() - timedelta(days=self.days)

    def oldest_summary(self) -> date:
        return self.today() - timedelta(days=self.summary_days)

    def add(self, you: str, abdoh: str, typed: bool = False, mode: str = "", role: str = "",
            board: str = "") -> Exchange | None:  # fmt: skip
        """Keep one exchange (nothing when both sides are empty)."""
        you, abdoh = _cut(you, MAX_YOU), _cut(abdoh, MAX_ABDOH)
        if not you or not (abdoh or board):
            return None
        now = self._now()
        exchange = Exchange(now.replace(microsecond=0), you, abdoh, bool(typed), mode or "",
                            role or "", _cut(board, MAX_BOARD))  # fmt: skip
        with _LOCK:
            path = self._path(day_of(now))
            first_today = not path.exists()
            self.folder.mkdir(parents=True, exist_ok=True)
            with path.open("ab") as f:
                f.write(utf8(exchange.line() + "\n"))
        if first_today:  # a new day: the oldest one may go
            self.clean()
        return exchange

    def day(self, day: date) -> list[Exchange]:
        """One day's exchanges, oldest first."""
        path = self._path(day)
        with _LOCK:
            try:
                stat = path.stat()
                stamp = (stat.st_mtime_ns, stat.st_size)
                if _DAYS.get(path, (None,))[0] == stamp:
                    return list(_DAYS[path][1])
                lines = read_text(path).split("\n")  # (a line may have U+2028 in it)
            except FileNotFoundError:
                return []
            except OSError:
                log.warning("Couldn't read %s", path, exc_info=True)
                return []
        found = [e for e in (Exchange.read(line) for line in lines if line.strip()) if e]
        if len(_DAYS) > MOST_DAYS:
            _DAYS.clear()
        _DAYS[path] = (stamp, found)
        return list(found)

    def days_kept(self) -> list[tuple[date, int]]:
        """Each day kept, newest first, with how many exchanges it has."""
        oldest = self.oldest_kept()
        days = sorted((d for d in self._files() if d >= oldest), reverse=True)
        return [(d, n) for d in days if (n := len(self.day(d)))]

    def exchanges(self, first: date | None = None, last: date | None = None) -> list[Exchange]:
        """Every exchange kept from `first` to `last` (both included), oldest first; also the
        one from the night before `first` that has its date (said after midnight)."""
        first = max(first or self.oldest_kept(), self.oldest_kept())
        last = last or self.today()
        found: list[Exchange] = []
        for day in sorted(d for d in self._files() if first - timedelta(days=1) <= d <= last):
            found += [e for e in self.day(day) if day >= first or e.at.date() >= first]
        return found

    def search(self, text: str) -> list[date]:
        """The days whose words or summary have every word of `text`, the latest first."""
        wanted, said = text.lower().split(), {}
        for s in self.summaries():
            said[s.day] = f"{day_label(s.day, date.max)} {s.headline}\n{s.text}\n{s.topics}"
        for e in self.exchanges():
            day = day_of(e.at)
            before = said.get(day) or day_label(day, date.max)
            said[day] = f"{before}\n{e.you}\n{e.abdoh}\n{e.board}"
        found = [d for d, t in said.items() if all(w in t.lower() for w in wanted)]
        return sorted(found, reverse=True) if wanted else []

    def lines(self, text: str, day: date, most: int = 3) -> list[dict]:
        """What was said that day with every word of `text`: {"at": which exchange, "time",
        "who", "text": the part around it}. Several words may be apart: then those with one."""
        wanted = text.lower().split()
        said = [(i, e, who, words) for i, e in enumerate(self.day(day))
                for who, words in (("You", e.you), ("Abdoh", e.abdoh)) if words]  # fmt: skip
        for fits in (all, any):
            found = [one for one in said if fits(w in one[3].lower() for w in wanted)]
            if found and wanted:
                return [
                    {"at": i, "time": f"{e.at:%H:%M}", "who": who, "text": _around(words, wanted)}
                    for i, e, who, words in found[:most]
                ]
        return []

    # ----- the summaries of finished days -----

    def _diary(self) -> dict[date, Summary]:
        """Every summary there is (read again only when the file changed)."""
        path = self.folder / DIARY
        try:
            stat = path.stat()
            stamp = (stat.st_mtime_ns, stat.st_size)
            if _READ.get(path, (None,))[0] != stamp:
                _READ[path] = (stamp, read_diary(read_text(path)))
            return dict(_READ[path][1])
        except FileNotFoundError:
            return {}
        except OSError:
            log.warning("Couldn't read the days' summaries", exc_info=True)
            return dict(_READ[path][1]) if path in _READ else {}

    def _write_diary(self, days: dict[date, Summary]) -> None:
        """With the lock held. The latest day first, for whoever opens the file."""
        path = self.folder / DIARY
        if days:
            latest_first = sorted(days.values(), key=lambda s: s.day, reverse=True)
            write_atomic(path, DIARY_HEAD + "".join(s.as_text() for s in latest_first))
        else:
            path.unlink(missing_ok=True)

    def unsummarized(self) -> list[date]:
        """The finished days that still need their summary, the latest first."""
        if not self.summarize:
            return []
        done, today = self._diary(), self.today()
        waiting = sorted((d for d in self._files() if d < today and d not in done), reverse=True)
        return [d for d in waiting if self.day(d)]

    def save_summary(self, summary: Summary) -> bool:
        """False when the day was deleted meanwhile."""
        with _LOCK:
            if not self._path(summary.day).exists():
                return False
            self._write_diary({**self._diary(), summary.day: summary})
        return True

    def reach(self) -> int:
        """How many days back something is kept: the words, or the oldest summary there is."""
        oldest = min(self._diary(), default=self.today())
        return max(self.days, (self.today() - max(oldest, self.oldest_summary())).days)

    def summary(self, day: date) -> Summary | None:
        return self._diary().get(day)

    def summaries(self, first: date | None = None, last: date | None = None) -> list[Summary]:
        """The summaries kept from `first` to `last` (both included), oldest first."""
        first = max(first or self.oldest_summary(), self.oldest_summary())
        last = last or self.today()
        return [s for day, s in sorted(self._diary().items()) if first <= day <= last]

    # ----- deleting -----

    def delete_day(self, day: date) -> Callable[[], None] | None:
        """What was said that day, and its summary. Gives what puts it back (None: nothing
        was kept of that day)."""
        path = self._path(day)
        with _LOCK:
            diary = self._diary()
            if not path.exists() and day not in diary:
                return None
            words = read_bytes(path) if path.exists() else b""
            path.unlink(missing_ok=True)
            file, note = FileBefore(self.folder / DIARY), diary.pop(day, None)
            if note is not None:
                self._write_diary(diary)
                file.changed()
        log.info("Deleted the conversations of %s", day)

        def back() -> None:
            with _LOCK:
                since = read_bytes(path) if path.exists() else b""
                if words:
                    write_bytes(path, words + since)
                if note is not None and not file.put_back():
                    self._write_diary({day: note, **self._diary()})

        return back

    def forget_all(self) -> int:
        """Delete every conversation kept, and every summary. Returns how many days there were."""
        with _LOCK:
            deleted = {*self._diary(), *self._unlink(self._files())}
            for name in (CHAT, DIARY):
                (self.folder / name).unlink(missing_ok=True)
        log.info("Forgot all conversations (%d days)", len(deleted))
        return len(deleted)

    def clean(self) -> int:
        """Delete what's older than it's kept; a day that still waits for its summary stays a
        while longer. Returns how many days' words went."""
        oldest, oldest_summary = self.oldest_kept(), self.oldest_summary()
        waiting = self.today() - timedelta(days=WAITING_DAYS)
        with _LOCK:
            done = self._diary()
            deleted = self._unlink({
                day: path for day, path in self._files().items()
                if day < oldest and (day in done or day < waiting or not self.summarize)
            })  # fmt: skip
            if any(day < oldest_summary for day in done):
                self._write_diary({d: s for d, s in done.items() if d >= oldest_summary})
        if deleted:
            log.info("Deleted conversations older than %d days (%d days)", self.days, len(deleted))
        return len(deleted)

    @staticmethod
    def _unlink(files: dict[date, Path]) -> list[date]:
        """Delete these (with the lock held): the days that went."""
        deleted = []
        for day, path in files.items():
            try:
                path.unlink()
                deleted.append(day)
            except OSError:
                log.warning("Couldn't delete %s", path, exc_info=True)
        return deleted

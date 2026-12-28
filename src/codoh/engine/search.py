"""Search inside every chat, and in a project's files (ABDOH_EPIC_27.md). No index: a chat's file
is read as bytes, and only one that has all the words is looked at closer.

`ChatSearch.find("dark mode")` gives the chats where one message has all the words, the latest
first: [{"chat", "title", "folder", "updated", "hits": [{"item", "kind", "text"}]}].
"""

import json
import logging
import re
import threading
import time
from collections.abc import Callable
from pathlib import Path

from abdoh_core.files import read_bytes
from codoh.engine import git
from codoh.engine.store import CodohStore, project_of

log = logging.getLogger(__name__)

SECONDS = 1.5  # then what's found so far, and `older` to go on from
CHATS = 30
HITS = 3  # of one chat
WORDS = 8
AROUND = 60  # characters before what was found, and twice that after it
KINDS = ("user", "assistant", "plan", "side", "thread")


def words_of(typed: str) -> list[str]:
    """What to look for, in lower case, each once and at most WORDS."""
    return list(dict.fromkeys(str(typed or "").casefold().split()))[:WORDS]


def _missing(word: str, low: bytes) -> bool:
    """The word surely isn't in a chat's file (`low`: its bytes in lower case). Only plain
    letters can be told from the bytes."""
    if not word.isascii():
        return False
    plain = json.dumps(word)[1:-1].lower()  # " and \\ are written differently there
    return not any(way.encode() in low for way in {plain, plain.replace("ss", "ß")})


def around(text: str, words: list[str]) -> str:
    """The words around the first of them, on one line."""
    low = text.casefold()
    if len(low) != len(text):  # "ß" is two letters then: places wouldn't fit
        low = text.lower() if len(text.lower()) == len(text) else text
    at = min((i for i in (low.find(w) for w in words) if i >= 0), default=0)
    start = max(0, at - AROUND)
    if start:
        space = text.find(" ", start, at)
        start = space + 1 if space >= 0 else start
    end = min(len(text), at + 2 * AROUND)
    cut = " ".join(text[start:end].split())
    plain = re.sub(
        r"\*\*|`|(?:^|(?<= ))#{1,6} ", "", cut
    )  # as the message shows, without its marks
    if all(w in plain.casefold() for w in words if w in cut.casefold()):
        cut = plain
    if start:  # not "…. And": the end of the sentence before
        cut = re.sub(r"^[.,;:!?)]+ ", "", cut)
    return f"{'…' if start else ''}{cut}{'…' if end < len(text) else ''}"


def hits_in(items: list, words: list[str]) -> list[dict]:
    """The latest messages with all the words."""
    found = []
    for item in reversed(items):
        if not isinstance(item, dict) or item.get("kind") not in KINDS:
            continue
        text = str(item.get("text") or "")
        if item["kind"] == "thread" and not item.get("gone"):  # a box: what was said in it
            text = "\n".join(str(t.get("text") or "") for t in item.get("talk") or [])
        low = text.casefold()
        if all(word in low for word in words):
            found.append({"item": item.get("id", ""), "kind": item["kind"],
                          "text": around(text, words)})  # fmt: skip
            if len(found) == HITS:
                break
    return found


class ChatSearch:
    def __init__(self, store: CodohStore, live: Callable[[str], list | None],
                 clock=time.monotonic):  # fmt: skip
        """`live(id)`: a copy of an open chat's items, or None when it isn't open."""
        self._store, self._live, self._clock = store, live, clock
        self._lock = threading.Lock()
        self._without: dict[Path, tuple] = {}  # files without the words before -> their stamp
        self._words: list[str] = []

    def _longer(self, words: list[str]) -> dict[Path, tuple]:
        """The files that can be left out: "dar" wasn't in them, so "dark" isn't either."""
        with self._lock:
            if not self._words or not all(any(old in w for w in words) for old in self._words):
                self._without = {}
            self._words = words
            self._without = dict(self._without)  # a search still running has its own
            return self._without

    def _items(self, chat_id: str, words: list[str], without: dict[Path, tuple]) -> list:
        items = self._live(chat_id)
        if items is not None:
            return items
        path = self._store.chat_path(chat_id)
        now = path.stat()
        stamp = (now.st_mtime_ns, now.st_size)
        if without.get(path) == stamp:
            return []
        data = read_bytes(path)
        low = data.lower()
        if any(_missing(word, low) for word in words):
            with self._lock:
                if self._words == words:
                    without[path] = stamp
            return []
        items = json.loads(data).get("items")
        return items if isinstance(items, list) else []

    def find(self, typed: str, before: float = 0.0, seconds: float = SECONDS) -> dict:
        """`before`: only chats changed before then (the `older` of the last answer)."""
        words = words_of(typed)
        if not words:
            return {"ok": True, "chats": [], "older": 0}
        end, last = self._clock() + seconds, 0.0
        without, found = self._longer(words), []
        for row in self._store.chats():
            updated = row.get("updated") or 0
            if row.get("moved") or (before and updated >= before):
                continue
            if last and (len(found) == CHATS or self._clock() > end):
                return {"ok": True, "chats": found, "older": last}
            last = updated
            try:
                hits = hits_in(self._items(row["id"], words, without), words)
            except (OSError, ValueError, AttributeError):  # gone meanwhile, or damaged
                continue
            if hits:
                found.append({"chat": row["id"], "title": row.get("title") or "",
                              "folder": project_of(row), "updated": updated,
                              "agent": row.get("agent") or "", "hits": hits,
                              **({"archived": True} if row.get("archived") else {})})  # fmt: skip
        return {"ok": True, "chats": found, "older": 0}


# ----- in a project's files -----

LINES = 200
GREP_SECONDS = 10
LINE_CHARS = 240
FILE_BYTES = 1_000_000  # a bigger one is hardly text you wrote


def cut_line(text: str, typed: str) -> str:
    """A line to show: without its indentation, a very long one around what was found."""
    text = text.strip()
    if len(text) <= LINE_CHARS:
        return text
    at = max(0, text.lower().find(typed.lower()) - AROUND)
    return f"{'…' if at else ''}{text[at : at + LINE_CHARS]}…"


def git_lines(root: Path, typed: str, stop: Callable[[], bool]) -> list[dict] | None:
    """`git grep` over what git knows and new files, not what it ignores. None: no repository."""
    proc = git.start(root, "grep", "-n", "-z", "-I", "-F", "-i", "--untracked", "-e", typed)
    if proc is None:
        return None
    timer = threading.Timer(GREP_SECONDS, proc.kill)
    timer.start()
    found = []
    try:
        for raw in proc.stdout:  # path NUL line NUL text
            parts = raw.rstrip(b"\r\n").split(b"\0", 2)
            if len(parts) == 3 and parts[1].isdigit():
                path, no, text = (p.decode("utf-8", "replace") for p in parts)
                found.append({"path": path, "line": int(no), "text": cut_line(text, typed)})
            if stop() or len(found) > LINES:
                proc.kill()
                break
        proc.stdout.close()
        code = proc.wait()
    finally:
        timer.cancel()
    return found if found or code == 1 or stop() else None  # 1: it looked, and found nothing


def in_files(root: Path, files: list[str], typed: str, stop: Callable[[], bool]) -> list[dict]:
    """The same without git, over the files Codoh lists."""
    found, look = [], re.compile(re.escape(typed.encode()), re.I)
    for rel in files:
        if stop() or len(found) > LINES:
            break
        try:
            path = root / rel
            if path.stat().st_size > FILE_BYTES:
                continue
            data = read_bytes(path)
        except OSError:
            continue
        if b"\0" in data[:8000] or not look.search(data):
            continue
        for no, line in enumerate(data.splitlines(), 1):
            if look.search(line):
                text = cut_line(line.decode("utf-8", "replace"), typed)
                found.append({"path": rel, "line": no, "text": text})
    return found


class TextSearch:
    """Words in a project's files; a new search of the same folder ends the one before."""

    def __init__(self):
        self._lock = threading.Lock()
        self._now: dict[str, object] = {}

    def find(self, root: Path, typed: str, files: Callable[[], list[str]]) -> dict:
        typed = str(typed or "").strip()
        if not typed:
            return {"ok": True, "lines": []}
        mine, key = object(), str(root)
        with self._lock:
            self._now[key] = mine
        stop = lambda: self._now.get(key) is not mine  # noqa: E731
        lines = git_lines(root, typed, stop)
        if lines is None:
            lines = in_files(root, files(), typed, stop)
        return {"ok": True, "lines": lines[:LINES], "more": len(lines) > LINES}

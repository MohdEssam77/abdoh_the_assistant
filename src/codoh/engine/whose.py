"""Whose change is it? Several chats (and you) can work in one folder at once, but a checkpoint
(checkpoints.py) is the whole folder: this tells what a chat changed itself from the rest.

Codoh sees each chat's steps as they happen: a file edited, a command run. For a file that's
different after a reply: a step that edited it says it's this chat's. Otherwise the time it was
written tells: while a command of this chat ran, and none of another chat's in that project. A
long command (tests, a wait) leaves time for you to save something too: then it has to name the
file. What can't be told is "not sure", and is never put back without asking."""

from __future__ import annotations

import os
import re
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

OWN, OTHER = "own", "other"
SHARED, UNSURE, LATER = "shared", "unsure", "later"  # why a file isn't simply this chat's
BEFORE, AFTER = 1.0, 2.0  # seconds: a step is told a little late, files' times are rounded
LONG = 10.0  # seconds: a longer command doesn't vouch for every file written meanwhile
KEEP_SECONDS = 24 * 3600
READS = frozenset({"read", "search", "list", "web", "todo"})  # kinds of steps that change nothing
WRITES = frozenset({"edit", "write"})


def place_of(folder: str | Path, path: str) -> str:
    """One name for a file, however it was written."""
    return os.path.normcase(os.path.realpath(os.path.join(str(folder), path)))


@dataclass
class Step:
    chat: str
    key: str
    folder: str
    kind: str
    start: float
    end: float = 0.0  # 0: still going
    writes: set[str] = field(default_factory=set)
    text: str = ""  # the command

    @property
    def command(self) -> bool:
        """It can change any file, without saying which. (A subagent's steps are told one by
        one, so its whole length says nothing.)"""
        return self.kind not in WRITES and self.kind != "task"

    @property
    def short(self) -> bool:
        return bool(self.end) and self.end - self.start <= LONG

    def names(self, path: str) -> bool:
        return path.rsplit("/", 1)[-1].lower() in self.text

    def covers(self, when: float) -> bool:
        return self.start - BEFORE <= when and (not self.end or when <= self.end + AFTER)

    def since(self, when: float) -> bool:
        return not self.end or self.end + AFTER >= when


class Steps:
    """What every chat does on this computer, as it happens. Safe from any thread."""

    def __init__(self, now: Callable[[], float] = time.time) -> None:
        self._now = now
        self._lock = threading.Lock()
        self._steps: list[Step] = []

    def began(self, chat: str, key: str, folder: str, card: dict) -> None:
        kind = str(card.get("kind") or "other")
        if kind in READS:
            return
        step = Step(chat, key, folder, kind, self._now())
        if step.command:
            step.text = f"{card.get('title') or ''} {card.get('detail') or ''}".lower()
        if kind in WRITES and card.get("path"):
            step.writes.add(place_of(folder, str(card["path"])))
        with self._lock:
            old = self._now() - KEEP_SECONDS
            self._steps = [s for s in self._steps if not s.end or s.end > old]
            self._steps.append(step)

    def ended(self, chat: str, key: str, ok: bool = True) -> None:
        with self._lock:
            for step in self._steps:
                if step.chat == chat and step.key == key and not step.end:
                    step.end = self._now()
                    if not ok:
                        step.writes.clear()  # it edited nothing

    def over(self, chat: str) -> None:
        """The chat's reply ended: so did all of its steps."""
        with self._lock:
            for step in self._steps:
                if step.chat == chat and not step.end:
                    step.end = self._now()

    def judge(
        self,
        chat: str,
        top: str | Path,
        paths: Iterable[str],
        since: float,
        same_project: Callable[[str], bool] = lambda folder: True,
    ) -> dict[str, str]:
        """For each file (from the project's top folder) that changed since then, during a reply
        of this chat: OWN, OTHER, SHARED or UNSURE. `same_project(folder)`: whether a chat
        there works in this project."""
        with self._lock:
            steps = [s for s in self._steps if s.since(since)]
        mine = [s for s in steps if s.chat == chat]
        others = [s for s in steps if s.chat != chat]
        near = {f: same_project(f) for f in {s.folder for s in others if s.command}}
        runs = [s for s in mine if s.command]
        theirs = [s for s in others if s.command and near[s.folder]]
        found = {}
        for path in paths:
            place = place_of(top, path)
            try:
                when = os.stat(place).st_mtime
            except OSError:  # deleted
                when = 0.0
            found[path] = _verdict(path, place, when, since, mine, others, runs, theirs)
        return found


def _verdict(path, place, when, since, mine, others, runs, theirs) -> str:
    known = when >= since - BEFORE  # else deleted, or moved here with its old time
    edits = [s for s in mine if place in s.writes]
    edited_by_others = any(place in s.writes for s in others)
    if edits:
        after = known and not any(s.covers(when) for s in [*edits, *runs])
        return SHARED if edited_by_others or after else OWN  # after: saved again by someone
    if edited_by_others:
        return OTHER
    if not mine:
        return OTHER  # this reply only talked
    if not known:
        return UNSURE if theirs or not runs else OWN
    runs = [s for s in runs if s.covers(when)]
    theirs = [s for s in theirs if s.covers(when)]
    named = any(s.names(path) for s in runs)
    if named != any(s.names(path) for s in theirs):
        return OWN if named else OTHER
    if runs:
        return OWN if not theirs and any(s.short for s in runs) else UNSURE
    if theirs:
        return OTHER
    # Between its steps: you, or something it left running, or a step that didn't name the file
    return UNSURE


# ----- a reply, after it's over -----


def noted(verdicts: dict[str, str]) -> dict:
    """The verdicts as a checkpoint's record keeps them (what's missing is someone else's)."""
    if all(v == OWN for v in verdicts.values()):
        return {"own": True}
    return {v: [p for p, got in verdicts.items() if got == v] for v in (OWN, SHARED, UNSURE)}


def of_record(record: dict) -> Callable[[str], str] | None:
    """A record's verdicts, or None: it's from before they were kept, or it was cut short."""
    if not record.get("after") or "own" not in record:
        return None
    if record["own"] is True:
        return lambda path: OWN
    known = {p: v for v in (OWN, SHARED, UNSURE) for p in record.get(v) or []}
    return lambda path: known.get(path, OTHER)


def of_items(items: list[dict], folder: str, top: str | Path) -> Callable[[str], str]:
    """The same from the chat's messages alone: what its steps say they edited."""
    steps = [i for i in items if i.get("kind") == "tool"]
    kinds = {i.get("kind_of") or "other" for i in steps}
    wrote = {place_of(folder, i["path"]) for i in steps
             if i.get("kind_of") in WRITES and i.get("path") and i.get("ok", True)}  # fmt: skip
    maybe = UNSURE if kinds - READS - WRITES else OTHER
    return lambda path: OWN if place_of(top, path) in wrote else maybe


def plan(segments: list[tuple[str, str, Callable[[str], str]]], names: list[list[str]]) -> dict:
    """What to put back, from the oldest change on. `segments`: (before, after, verdict of a
    path), one after the other up to now; `names`: the files that differ in each. For each file
    this chat touched: (the checkpoint before it first did, "" or why it isn't only its)."""
    found: dict[str, tuple[str, str]] = {}
    for (before, _, verdict), paths in zip(segments, names, strict=True):
        for path in paths:
            said = verdict(path)
            base, why = found.get(path, ("", ""))
            if said == OTHER:
                if base:
                    found[path] = (base, why or LATER)
            else:
                found[path] = (base or before, why or ("" if said == OWN else said))
    return found


_HASH = re.compile(r"[0-9a-f]{40,64}")


def split_names(out: str, afters: list[str]) -> list[list[str]]:
    """`git diff-tree --stdin`'s answer: each pair's hash, then its files (a pair without any
    says nothing)."""
    found: list[list[str]] = [[] for _ in afters]
    at = -1
    for line in out.splitlines():
        if _HASH.fullmatch(line) and line in afters[at + 1 :]:
            at = afters.index(line, at + 1)
        elif line and at >= 0:
            found[at].append(line)
    return found

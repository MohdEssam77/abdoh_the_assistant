"""What Antigravity wrote down about its answers, for the Spending page (spending.py).

Antigravity keeps a small database per conversation (`~/.gemini/antigravity-cli/conversations`,
the desktop app's in `~/.gemini/antigravity/conversations`). Each answer has a row in
`gen_metadata`, in Protocol Buffers without a published description: the numbers of the fields
below were found by reading real ones (2026-12-26, 3158 answers; thinking and answer add up to
the output in every one). Only the numbers, model, time and folder are read, and nothing is
written. What doesn't look like this is left out, never guessed.
"""

from __future__ import annotations

import re
import sqlite3
from contextlib import closing
from pathlib import Path
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname

from codoh.engine.prices import plain

PLACES = ("antigravity-cli", "antigravity")  # in ~/.gemini: the CLI (Codoh's too), the app
# gen_metadata.data: the answer, and the numbers of the steps it made
ANSWER, STEPS = 1, 2
# in the answer
USAGE, MODEL, SHOWN = 4, 19, 21  # "gemini-4-neon-h", "Gemini 4 Neon (Medium)"
# in its usage; the input is without the cached part, the output with the thinking
INPUT, OUTPUT, WRITTEN, CACHED, NAME = 2, 3, 4, 5, 7


def _number(data: bytes, at: int) -> tuple[int, int]:
    value = shift = 0
    while True:
        byte = data[at]
        at += 1
        value |= (byte & 127) << shift
        shift += 7
        if byte < 128:
            return value, at
        if shift > 63:
            raise ValueError("not a number")


def fields(data: bytes) -> dict:
    """A Protocol Buffers message: {field: number or bytes} (of a repeated one, the last)."""
    found, at = {}, 0
    while at < len(data):
        key, at = _number(data, at)
        kind = key & 7
        if kind == 0:
            value, at = _number(data, at)
        elif kind in (1, 2, 5):
            if kind == 2:
                size, at = _number(data, at)
            else:
                size = 8 if kind == 1 else 4
            value = data[at : at + size]
            at += size
            if at > len(data):
                raise ValueError("cut off")
        else:
            raise ValueError("not a message")
        found[key >> 3] = value
    return found


def _numbers(value) -> list[int]:
    if isinstance(value, int):
        return [value]
    found, at = [], 0
    while at < len(value or b""):
        number, at = _number(value, at)
        found.append(number)
    return found


def _text(value) -> str:
    return value.decode("utf-8", "replace") if isinstance(value, bytes) else ""


def model_name(shown: str, inner: str) -> str:
    """The model as Codoh names it: "Gemini 4 Neon (High)" -> gemini-4-neon-high. Shown without
    its version ("Gemini Neon (High)"), the version comes from its inner name."""
    if not shown:
        return plain(inner)
    name, _, effort = shown.partition("(")
    name = plain(name.strip())
    if not re.search(r"\d", name):
        full = re.match(r"([a-z]+)-(\d+(?:-\d+)*)-([a-z]+)", plain(inner))
        if full and f"{full[1]}-{full[3]}" == name:
            name = full[0]
    return "-".join(p for p in (name, plain(effort.rstrip(") "))) if p)


def stamp(path: Path) -> list:
    """Changes when something was written (new answers are in the -wal file first)."""
    info = path.stat()
    try:
        wal = path.with_name(path.name + "-wal").stat()
        return [info.st_size, info.st_mtime_ns, wal.st_size, wal.st_mtime_ns]
    except OSError:
        return [info.st_size, info.st_mtime_ns, 0, 0]


def _folder(db) -> str:
    try:
        ((data,),) = db.execute("SELECT data FROM trajectory_metadata_blob LIMIT 1").fetchall()
        address = urlparse(_text(fields(fields(data)[1]).get(1)))
    except (sqlite3.Error, ValueError, LookupError, TypeError):
        return ""
    return url2pathname(unquote(address.path)) if address.scheme == "file" else ""


def read(path: Path) -> list[dict]:
    """The answers of one conversation: [{id, at, model, folder, input, cached, written,
    output}]. Raises sqlite3.Error when it can't be read (now)."""
    wal = path.with_name(path.name + "-wal")
    # At rest it's read as it is, so no -wal and -shm files appear next to it
    rest = "" if wal.exists() and wal.stat().st_size else "&immutable=1"
    with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro{rest}", uri=True, timeout=2)) as db:
        rows = db.execute("SELECT data FROM gen_metadata ORDER BY idx").fetchall()
        if not rows:
            return []
        times = {}
        for step, data in db.execute("SELECT idx, metadata FROM steps"):
            try:
                times[step] = fields(fields(data)[1])[1]
            except (ValueError, LookupError, TypeError):
                continue
        folder = _folder(db)
    answers, inner = [], {}
    for (data,) in rows:
        try:
            row = fields(data)
            answer = fields(row[ANSWER])
            used = fields(answer[USAGE])
            at = next((times[s] for s in _numbers(row.get(STEPS)) if s in times), 0)
        except (ValueError, LookupError, TypeError):
            continue  # stopped before it began, or not what this was made for
        name = _text(used.get(NAME))
        counts = {"input": used.get(INPUT, 0), "cached": used.get(CACHED, 0),
                  "written": used.get(WRITTEN, 0), "output": used.get(OUTPUT, 0)}  # fmt: skip
        if not name or not all(isinstance(n, int) for n in (at, *counts.values())) or not at:
            continue
        shown, model = _text(answer.get(SHOWN)), _text(answer.get(MODEL))
        if model:
            inner[shown] = model
        answers.append({"id": name, "at": at, "shown": shown, "inner": model, "folder": folder,
                        **counts})  # fmt: skip
    for one in answers:  # (an answer now and then lacks the inner name: its neighbours have it)
        shown, model = one.pop("shown"), one.pop("inner")
        one["model"] = model_name(shown, model or inner.get(shown, ""))
    return answers

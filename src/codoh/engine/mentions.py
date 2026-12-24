"""`@` mentions of the project's files and folders in a Codoh message (ABDOH_EPIC_17.md, story
236): `@src/app.py`, `@docs/`, `@src/app.py:10-40`. Only what exists inside the project counts;
an email, `@decorator`, `@someone` or a path outside the project stays plain text. The agent
gets a short list of them after the message: paths (it reads them itself) and, for a range of
lines, the lines."""

from __future__ import annotations

import re
from pathlib import Path

from codoh.engine import replies

MAX_LINES = 200  # of a range, in the prompt
MAX_MENTIONS = 20

# "@" at the start or after a space or an opening bracket/quote, then a path (no spaces), with
# ":10" or ":10-40" maybe. A word, an email (a@b.c) or "x@y" doesn't start one.
_TOKEN = re.compile(r"(?:^|(?<=[\s(\[{\"'`]))@([^\s@`\"'<>|]+)")
_RANGE = re.compile(r"^(.*?):(\d+)(?:-(\d+))?$")
_TRAILING = ".,;:!?)]}"


def _clean(token: str) -> str:
    """Without what ends the sentence: "@app.py," is "app.py"."""
    return token.rstrip(_TRAILING)


def _split(token: str) -> tuple[str, int, int]:
    m = _RANGE.match(token)
    if m:
        start = int(m.group(2))
        end = int(m.group(3) or start)
        return m.group(1), max(1, start), max(start, end)
    return token, 0, 0


def _inside(root: Path, rel: str) -> Path | None:
    rel = rel.replace("\\", "/").strip()
    if not rel or rel.startswith("/") or re.match(r"^[A-Za-z]:", rel):
        return None
    try:
        target = (root / rel).resolve()
        target.relative_to(root)
    except (OSError, ValueError):
        return None
    return target if target.exists() else None


def find(folder: str | Path, text: str) -> list[dict]:
    """The mentions in `text` that are files or folders inside `folder`, in order, each once:
    {"path": "src/app.py" (or "docs/"), "kind": "file" | "folder", "start", "end" (lines, 0
    without a range), "at": where "@" is in the text, "length" of the whole mention}."""
    try:
        root = Path(folder).resolve()
    except OSError:
        return []
    if not root.is_dir():
        return []
    found: list[dict] = []
    seen: set[tuple[str, int, int]] = set()
    for m in _TOKEN.finditer(replies.blanked(text)):  # not those in a quoted answer
        raw = _clean(m.group(1))
        path, start, end = _split(raw)
        if not path:
            continue
        target = _inside(root, path)
        if target is None:
            continue
        folder_ = target.is_dir()
        if folder_ and start:
            continue  # a folder has no lines
        rel = target.relative_to(root).as_posix()
        if rel == ".":
            continue
        rel = rel + "/" if folder_ else rel
        key = (rel, start, end)
        if key in seen:
            continue
        seen.add(key)
        found.append({"path": rel, "kind": "folder" if folder_ else "file", "start": start,
                      "end": end, "at": m.start(), "length": len(raw) + 1})  # fmt: skip
        if len(found) >= MAX_MENTIONS:
            break
    return found


def starts_with_one(folder: str | Path, text: str) -> bool:
    """The message begins with a mention of a project path (so it isn't `@model`)."""
    first = find(folder, text.lstrip())
    return bool(first) and first[0]["at"] == 0


def _lines(root: Path, rel: str, start: int, end: int) -> str:
    try:
        with open(root / rel, encoding="utf-8", errors="replace") as f:
            got = []
            for n, line in enumerate(f, 1):
                if n > end or len(got) >= MAX_LINES:
                    break
                if n >= start:
                    got.append(line.rstrip("\n"))
    except OSError:
        return ""
    return "\n".join(got)


def appendix(folder: str | Path, text: str) -> str:
    """What goes after the message for the agent: the paths the user pointed at, and the lines
    of each range. "" without mentions."""
    found = find(folder, text)
    if not found:
        return ""
    root = Path(folder).resolve()
    out = ["", "", "Files the user pointed at (paths are relative to the project folder):"]
    for m in found:
        if m["kind"] == "folder":
            out.append(f"- {m['path']} (a folder)")
        elif not m["start"]:
            out.append(f"- {m['path']}")
        else:
            span = f"{m['start']}-{m['end']}" if m["end"] != m["start"] else str(m["start"])
            body = _lines(root, m["path"], m["start"], m["end"])
            cut = m["end"] - m["start"] + 1 > MAX_LINES
            out.append(f"- {m['path']}, lines {span}{' (the first 200)' if cut else ''}:")
            out.append("```")
            out.append(body)
            out.append("```")
    return "\n".join(out)


def for_item(found: list[dict], text: str) -> list[dict]:
    """What the thread keeps of them (to draw them as file chips), with their places in `text` as
    the page counts them: there, an emoji is two characters."""

    def units(piece: str) -> int:
        return len(piece.encode("utf-16-le", "surrogatepass")) // 2

    return [
        {
            **{k: m[k] for k in ("path", "kind", "start", "end")},
            "at": units(text[: m["at"]]),
            "length": units(text[m["at"] : m["at"] + m["length"]]),
        }
        for m in found
    ]

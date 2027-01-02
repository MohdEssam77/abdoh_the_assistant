"""What a page is, and every way it can change.

A page is a list of blocks, a block may hold items, and each has an id. Whoever changes a page
(you in the window or on the phone, or Abdoh) sends small steps ("ops") that name what they
change, so two changes at once are both kept. Everything that comes in is cleaned here: what
isn't known is left out, and what's too long or too much is refused in words you can read.

    {"op": "page", "set": {"title": "Goals", "colour": "blue"}}
    {"op": "add", "block": {"type": "list", "items": [{"text": "Milk"}]}, "before": "b2"}
    {"op": "set" | "remove" | "move" | "copy", "block": "b1", ...}
    {"op": "item.add" | "item.set" | "item.remove" | "item.move", "block": "b1", "item": "i3", ...}
    {"op": "mark", "block": "b1", "item": "i3", "day": "2027-01-02", "on": true}
    {"op": "column.add" | "column.set" | "column.remove" | "column.move", "block": "b1", ...}
"""

from __future__ import annotations

import copy
import json
import re
import secrets
from collections.abc import Callable
from datetime import date, datetime, timedelta

MAX_BLOCKS = 200
MAX_ITEMS = 1500  # in one block
MAX_COLUMNS = 24
MAX_TEXT = 20_000
MAX_LINE = 1_000
MAX_APP = 200_000  # characters of an app's HTML
MAX_STATE = 200_000  # ... and of what it keeps
MAX_PAGE = 2_000_000  # a whole page, as it's kept
MAX_DAYS = 1_500  # ticked days a habit remembers (four years)

COLOURS = ("green", "teal", "blue", "violet", "pink", "red", "orange", "yellow", "grey")
COVERS = ("glow", "waves", "dots", "grid", "peaks", "rings", "confetti", "none")
WIDTHS = ("full", "half", "third")
REPEATS = ("daily", "weekdays", "weekly", "monthly", "yearly")
KINDS = ("text", "number", "check", "date", "choice", "link")
TOTALS = ("sum", "average", "count", "min", "max")
CHARTS = ("bar", "line", "pie")


class PageError(ValueError):
    """That can't be done to a page; the message is safe to say and show."""


def new_id(prefix: str = "i") -> str:
    return prefix + secrets.token_hex(4)


# ----- cleaning one value: each gives the clean value, or None for "not there" -----


def _line(most: int = MAX_LINE) -> Callable:
    def clean(value):
        text = " ".join(str(value if value is not None else "").split())
        return text[:most] or None

    return clean


def _text(most: int = MAX_TEXT) -> Callable:
    def clean(value):
        text = str(value if value is not None else "").replace("\r\n", "\n").replace("\x00", "")
        if len(text) > most:
            raise PageError(f"That text is too long: {most:,} characters at most.")
        return text if text.strip() else None

    return clean


def number(value) -> float | int | None:
    """12, "12.5", "1,250", "€ 30" -> a number; None when there's none in it."""
    if isinstance(value, bool) or value is None:
        return None
    if not isinstance(value, int | float):
        words = str(value).replace("٫", ".").replace("٬", "")  # as written in Arabic
        found = re.search(r"[-+−]?\d[\d.,'’\u00a0 ]*", words)
        if not found:
            return None
        text = re.sub(r"['’\u00a0 ]", "", found[0]).replace("−", "-").rstrip(".,")
        if "," in text and "." in text:  # the last one is the decimal point
            last = max(text.rfind(","), text.rfind("."))
            text = re.sub(r"[.,]", "", text[:last]) + "." + text[last + 1 :]
        elif "," in text:
            head, _, tail = text.rpartition(",")
            thousands = len(tail) == 3 and head.lstrip("+-") not in ("", "0")
            text = text.replace(",", "") if thousands or "," in head else f"{head}.{tail}"
        elif text.count(".") > 1:
            text = text.replace(".", "")
        try:
            value = float(text)
        except ValueError:
            return None
    if value != value or abs(value) > 1e15:
        return None
    value = round(float(value), 6)
    return int(value) if value == int(value) else value


def day(value) -> str | None:
    """ "2027-01-05" or "2027-01-05T10:00", else None."""
    found = re.match(r"\s*(\d{4}-\d\d-\d\d)(?:[T ]+(\d{1,2}):(\d\d))?", str(value or ""))
    if not found:
        return None
    try:
        date.fromisoformat(found[1])
        if found[2] is None:
            return found[1]
        return datetime.fromisoformat(f"{found[1]}T{int(found[2]):02}:{found[3]}").isoformat()[:16]
    except ValueError:
        return None


def _just_day(value) -> str | None:
    found = day(value)
    return found[:10] if found else None


def _flag(value) -> bool | None:
    if isinstance(value, str):
        value = value.strip().lower() in ("yes", "true", "on", "1", "x", "done")
    return True if value else None


def _one_of(*allowed: str) -> Callable:
    def clean(value):
        value = str(value or "").strip().lower()
        return value if value in allowed else None

    return clean


def colour(value) -> str | None:
    value = str(value or "").strip().lower()
    value = {"gray": "grey", "purple": "violet", "turquoise": "teal", "gold": "yellow"}.get(
        value, value
    )
    return value if value in COLOURS or re.fullmatch(r"#[0-9a-f]{6}", value) else None


def _whole(low: int, high: int) -> Callable:
    def clean(value):
        found = number(value)
        return None if found is None else max(low, min(high, int(found)))

    return clean


def url(value) -> str | None:
    text = str(value or "").strip()
    if re.match(r"(?i)^(https?://|mailto:)\S+$", text):
        return text[:2000]
    if re.match(r"^[\w-]+(\.[\w-]+)+(/\S*)?$", text):  # example.com/page
        return f"https://{text}"[:2000]
    return None


def _days(value) -> list[str] | None:
    """A habit's ticked days, each once, in order."""
    found = {d for d in map(_just_day, value if isinstance(value, list) else []) if d}
    return sorted(found)[-MAX_DAYS:] or None


def _file(value) -> str | None:
    text = str(value or "")
    return text if re.fullmatch(r"[a-z0-9]{6,40}\.(png|jpg|webp|gif)", text) else None


def _numbers(value) -> list | None:
    if not isinstance(value, list):
        return None
    return [number(v) for v in value[:400]] or None


def _series(value) -> list | None:
    rows = [r for r in value if isinstance(r, dict)][:8] if isinstance(value, list) else []
    return [
        {"name": _line(80)(r.get("name")) or "", "values": _numbers(r.get("values")) or []}
        for r in rows
    ] or None


def _lines(most: int, chars: int) -> Callable:
    def clean(value):
        if isinstance(value, str):
            value = re.split(r"[,\n]", value)
        found = [x for x in map(_line(chars), value if isinstance(value, list) else []) if x]
        return list(dict.fromkeys(found))[:most] or None

    return clean


def _labels(value) -> list | None:
    if not isinstance(value, list):
        return None
    return [_line(80)(v) or "" for v in value[:400]] or None


def _state(value):
    """What an app of your own keeps: any JSON."""
    if value is None:
        return None
    try:
        size = len(json.dumps(value, ensure_ascii=False))
    except (TypeError, ValueError) as e:
        raise PageError("That app wants to keep something that can't be kept.") from e
    if size > MAX_STATE:
        raise PageError("That app wants to keep too much.")
    return value


def _sort(value) -> dict | None:
    if not isinstance(value, dict) or not value.get("column"):
        return None
    return {"column": str(value["column"])[:20], "down": bool(value.get("down"))}


# ----- what each kind of block has -----

COMMON = {
    "title": _line(200), "width": _one_of("half", "third"), "colour": colour, "folded": _flag,
    "icon": _line(16),
}  # fmt: skip
BLOCKS: dict[str, dict[str, Callable]] = {
    "heading": {"text": _line(300), "level": _whole(1, 3)},
    "text": {"text": _text()},
    "callout": {"text": _text()},
    "divider": {},
    "list": {"style": _one_of("bullets", "numbers"), "hide_done": _flag,
             "sort": _one_of("date", "priority", "name")},
    "goals": {"style": _one_of("rings")},
    "habits": {"view": _one_of("month", "year")},
    "table": {"sort": _sort},
    "board": {},
    "numbers": {},
    "chart": {"kind": _one_of(*CHARTS), "labels": _labels, "series": _series, "unit": _line(20),
              "from": _line(200), "label": _line(100), "values": _lines(8, 100)},
    "countdown": {},
    "calendar": {"own_only": _flag},
    "links": {},
    "journal": {},
    "picture": {"file": _file, "what": _line(120), "fit": _one_of("whole")},
    "app": {"html": _text(MAX_APP), "state": _state, "height": _whole(80, 1600)},
    "live": {"ask": _text(2000), "text": _text(), "at": _line(40),
             "every": _one_of("open", "hour", "day", "week"), "error": _line(300)},
}  # fmt: skip
ITEMS: dict[str, dict[str, Callable]] = {
    "list": {"text": _line(), "done": _flag, "done_at": _line(30), "due": day,
             "prio": _one_of("high", "medium", "low"), "note": _text(4000),
             "repeat": _one_of(*REPEATS), "indent": _whole(0, 3)},
    "goals": {"text": _line(300), "now": number, "target": number, "start": number,
              "unit": _line(30), "since": _just_day, "by": _just_day, "note": _text(4000),
              "colour": colour},
    "habits": {"text": _line(300), "icon": _line(16), "days": _days, "goal": _whole(1, 7),
               "colour": colour},
    "table": {"cells": lambda v: v if isinstance(v, dict) and v else None},
    "board": {"text": _line(), "column": _line(20), "note": _text(4000), "due": day,
              "colour": colour},
    "numbers": {"text": _line(200), "value": number, "unit": _line(30), "step": number,
                "was": number, "colour": colour},
    "countdown": {"text": _line(300), "day": day, "icon": _line(16), "colour": colour},
    "calendar": {"text": _line(300), "day": day, "end": _just_day, "note": _text(4000),
                 "colour": colour},
    "links": {"text": _line(300), "url": url, "note": _line(500)},
    "journal": {"day": day, "mood": _line(16), "text": _text()},
}  # fmt: skip
COLUMNS: dict[str, dict[str, Callable]] = {
    "table": {"name": _line(100), "kind": _one_of(*KINDS), "choices": _lines(30, 60),
              "total": _one_of(*TOTALS), "unit": _line(12)},
    "board": {"name": _line(100), "colour": colour},
}  # fmt: skip
PAGE: dict[str, Callable] = {
    "title": _line(120), "icon": _line(16), "colour": colour, "cover": _one_of(*COVERS),
    "picture": _file, "about": _text(1000), "tags": _lines(12, 40), "pinned": _flag,
    "private": _flag, "width": _one_of("narrow", "wide"), "font": _one_of("serif", "mono", "hand"),
    "paper": _one_of("dots", "lines", "grid", "tint"), "text": _one_of("small", "big"),
    "size": _one_of("wide", "tall", "big"), "put_away": _flag,
}  # fmt: skip
DATED = {"list": "due", "board": "due", "goals": "by", "countdown": "day", "calendar": "day"}


def _cleaned(fields: dict[str, Callable], raw: dict) -> dict:
    found = {name: clean(raw[name]) for name, clean in fields.items() if name in raw}
    return {name: value for name, value in found.items() if value is not None}


def clean_item(kind: str, raw, columns: list[dict] | None = None, keep_id: bool = False) -> dict:
    """An item of a block of this kind. Raises PageError when there's nothing in it."""
    if kind not in ITEMS:
        raise PageError("Nothing can be added to that part.")
    raw = {"text": raw} if isinstance(raw, str) else raw
    if not isinstance(raw, dict):
        raise PageError("That isn't something a page can hold.")
    item = _cleaned(ITEMS[kind], raw)
    if kind == "table":
        item["cells"] = clean_cells(raw.get("cells") or {}, columns or [])
    if kind == "board":
        names = [c["id"] for c in columns or []]
        if item.get("column") not in names:
            item["column"] = names[0] if names else ""
    given = str(raw.get("id") or "")
    return {"id": given if keep_id and re.fullmatch(r"[a-z0-9]{2,20}", given) else new_id(), **item}


def clean_cells(cells: dict, columns: list[dict]) -> dict:
    """{column id or name: value} -> {column id: what that kind of column holds}."""
    found = {}
    by_name = {c["name"].casefold(): c for c in columns}
    for name, value in cells.items():
        column = next((c for c in columns if c["id"] == name), None)
        column = column or by_name.get(str(name).casefold())
        if column is None:
            continue
        value = clean_cell(column, value)
        if value is not None:
            found[column["id"]] = value
    return found


def clean_cell(column: dict, value):
    kind = column.get("kind", "text")
    if kind == "number":
        return number(value)
    if kind == "check":
        return _flag(value)
    if kind == "date":
        return day(value)
    return _line()(value)


def clean_column(kind: str, raw, keep_id: bool = False) -> dict:
    raw = {"name": raw} if isinstance(raw, str) else raw
    if kind not in COLUMNS or not isinstance(raw, dict):
        raise PageError("That part has no columns.")
    column = _cleaned(COLUMNS[kind], raw)
    column.setdefault("name", "Column")
    if column.get("kind") == "text":
        del column["kind"]
    given = str(raw.get("id") or "")
    found = re.fullmatch(r"[a-z0-9]{2,20}", given)
    return {"id": given if keep_id and found else new_id("c"), **column}


def clean_block(raw, keep_ids: bool = False) -> dict:
    """A block, cleaned. Without `keep_ids` everything in it gets ids of its own."""
    block = _clean_block(raw)
    return block if keep_ids else _again(block)


def _clean_block(raw) -> dict:
    if not isinstance(raw, dict) or raw.get("type") not in BLOCKS:
        raise PageError("A page can't have a part like that.")
    kind = raw["type"]
    given = str(raw.get("id") or "")
    found = re.fullmatch(r"[a-z0-9]{2,20}", given)
    block = {"id": given if found else new_id("b"), "type": kind,
             **_cleaned({**COMMON, **BLOCKS[kind]}, raw)}  # fmt: skip
    if kind in COLUMNS:
        columns = [clean_column(kind, c, True) for c in list(raw.get("columns") or [])]
        if not columns:
            usual = ("To do", "Doing", "Done") if kind == "board" else ("Name", "Notes")
            columns = [clean_column(kind, name) for name in usual]
        ids = [c["id"] for c in columns]
        for at, column in enumerate(columns):
            if column["id"] in ids[:at]:
                column["id"] = new_id("c")
        block["columns"] = columns[:MAX_COLUMNS]
    if kind in ITEMS:
        items = list(raw.get("items") or [])
        if len(items) > MAX_ITEMS:
            raise PageError(f"That's more than one part can hold ({MAX_ITEMS:,}).")
        block["items"] = [clean_item(kind, i, block.get("columns"), True) for i in items]
    return block


def clean_page(raw, keep_ids: bool = False, lenient: bool = False) -> dict:
    """A page's content, cleaned. `lenient` (a file): a part that's broken is left out instead of
    losing the page for it."""
    raw = raw if isinstance(raw, dict) else {}
    page = _cleaned(PAGE, raw)
    page.setdefault("title", "New page")
    blocks = []
    for one in list(raw.get("blocks") or [])[:MAX_BLOCKS]:
        try:
            blocks.append(clean_block(one, keep_ids))
        except PageError:
            if not lenient:
                raise
    seen: set[str] = set()
    for thing in _with_ids(blocks):  # a copied part in a file edited by hand
        if thing["id"] in seen:
            thing["id"] = new_id(thing["id"][0])
        seen.add(thing["id"])
    page["blocks"] = blocks
    return page


def _with_ids(blocks: list[dict]):
    for block in blocks:
        yield block
        yield from block.get("items", ())


def born(page: dict, today: date) -> None:
    """A goal counts from the day it was set, to tell whether it's on track."""
    for block in page["blocks"]:
        for item in block["items"] if block["type"] == "goals" else ():
            item.setdefault("since", today.isoformat())


# ----- finding things -----


def block_of(page: dict, block_id) -> dict:
    found = next((b for b in page["blocks"] if b["id"] == block_id), None)
    if found is None:
        raise PageError("That part isn't on the page any more.")
    return found


def item_of(block: dict, item_id) -> dict:
    found = next((i for i in block.get("items", ()) if i["id"] == item_id), None)
    if found is None:
        raise PageError("That isn't on the page any more.")
    return found


def _place(things: list[dict], before, default: int | None = None) -> int:
    at = next((i for i, t in enumerate(things) if t["id"] == before), None) if before else None
    return at if at is not None else (len(things) if default is None else default)


# ----- changing -----


def _set(thing: dict, fields: dict[str, Callable], changes) -> None:
    """These fields from now on; one that's empty is taken away."""
    for name, value in (changes if isinstance(changes, dict) else {}).items():
        if name not in fields:
            continue
        clean = fields[name](value)
        if clean is None:
            thing.pop(name, None)
        else:
            thing[name] = clean


def tick(item: dict, on: bool, now: datetime) -> None:
    if on:
        item["done"], item["done_at"] = True, now.isoformat(timespec="minutes")
    else:
        item.pop("done", None)
        item.pop("done_at", None)


def _set_item(block: dict, item: dict, changes: dict, now: datetime) -> None:
    kind = block["type"]
    changes = dict(changes if isinstance(changes, dict) else {})
    if kind == "list" and "done" in changes:
        tick(item, bool(_flag(changes.pop("done"))), now)
    if kind == "table":
        cells = changes.pop("cells", None)
        if isinstance(cells, dict):
            clean = clean_cells(cells, block["columns"])
            for name in cells:
                column = _column_named(block, name)
                if column and column["id"] not in clean:
                    item["cells"].pop(column["id"], None)
            item["cells"].update(clean)
        return
    if kind == "numbers" and "value" in changes and "was" not in changes:
        changes["was"] = item.get("value")
    if kind == "board" and "column" in changes:
        column = _column_named(block, changes["column"])
        if column is None:
            raise PageError("There's no column like that.")
        changes["column"] = column["id"]
    _set(item, ITEMS[kind], changes)


def _column_named(block: dict, name) -> dict | None:
    columns = block.get("columns", ())
    found = next((c for c in columns if c["id"] == name), None)
    wanted = str(name).casefold()
    return found or next((c for c in columns if c["name"].casefold() == wanted), None)


def _turned(block: dict, kind: str) -> dict:
    """The same block as another kind: a list as a board, goals as a list... What fits stays."""
    if kind not in BLOCKS:
        raise PageError("A page can't have a part like that.")
    raw = {k: v for k, v in block.items() if k in COMMON or k in ("text", "level")}
    items = block.get("items", [])
    words = [i.get("text") or next((str(v) for v in i.get("cells", {}).values()), "")
             for i in items]  # fmt: skip
    if kind in ITEMS:
        if items:
            raw["items"] = [{**i, "text": w} for i, w in zip(items, words, strict=True)]
        elif block.get("text"):
            lines = [re.sub(r"^\s*(?:[-*•]|\d+\.)\s+(?:\[[ xX]\]\s*)?", "", x)
                     for x in block["text"].splitlines()]  # fmt: skip
            raw["items"] = [{"text": x} for x in lines if x.strip()]
        if kind == "table":
            raw["columns"] = [{"id": "name", "name": "Name"}, {"id": "notes", "name": "Notes"}]
            raw["items"] = [{"cells": {"name": i["text"], "notes": i.get("note", "")}}
                            for i in raw.get("items", [])]  # fmt: skip
        elif kind == "board":
            raw["columns"] = [{"id": "todo", "name": "To do"}, {"id": "doing", "name": "Doing"},
                              {"id": "done", "name": "Done"}]  # fmt: skip
            raw["items"] = [{**i, "column": "done" if i.get("done") else "todo"}
                            for i in raw.get("items", [])]  # fmt: skip
        elif kind == "list" and block["type"] == "board":
            last = block["columns"][-1]["id"]
            raw["items"] = [{**i, "done": i.get("column") == last and len(block["columns"]) > 1}
                            for i in raw.get("items", [])]  # fmt: skip
    elif kind in ("text", "callout", "heading") and items:
        raw["text"] = "\n".join(words if kind == "heading" else [f"- {w}" for w in words])
    keep = block["id"]
    return {**clean_block({**raw, "type": kind}, keep_ids=True), "id": keep}


def _again(block: dict) -> dict:
    """A copy with ids of its own; what belongs to a column goes with it."""
    fresh = copy.deepcopy(block)
    fresh["id"] = new_id("b")
    columns = {}
    for column in fresh.get("columns", ()):
        columns[column["id"]] = column["id"] = new_id("c")
    for item in fresh.get("items", ()):
        item["id"] = new_id()
        if "column" in item:
            item["column"] = columns.get(item["column"], item["column"])
        if "cells" in item:
            item["cells"] = {columns.get(k, k): v for k, v in item["cells"].items()}
    if (sort := fresh.get("sort")) and isinstance(sort, dict):
        sort["column"] = columns.get(sort["column"], sort["column"])
    return fresh


def apply(page: dict, op, now: datetime | None = None) -> dict:
    """One step done to `page` (changed in place; the store gives it a copy). What it made, if
    anything: {"block": ...} and/or {"item": ...}. Raises PageError, with nothing half done."""
    now = now or datetime.now()
    if not isinstance(op, dict):
        raise PageError("That isn't a change Abdoh knows.")
    what = str(op.get("op") or "")
    blocks = page["blocks"]
    if what == "page":
        changes = dict(op["set"]) if isinstance(op.get("set"), dict) else {}
        if "title" in changes and not _line(120)(changes["title"]):
            changes["title"] = "New page"
        _set(page, PAGE, changes)
        return {}
    if what == "add":
        if len(blocks) >= MAX_BLOCKS:
            raise PageError(f"A page holds {MAX_BLOCKS} parts at most.")
        block = clean_block(op.get("block"), keep_ids=True)
        taken = {t["id"] for t in _with_ids(blocks)}
        if any(t["id"] in taken for t in _with_ids([block])):
            block = _again(block)
        at = _place(blocks, op.get("before"))
        if op.get("after"):
            at = _place(blocks, op["after"], -1) + 1 or len(blocks)
        blocks.insert(at, block)
        return {"block": block}
    block = block_of(page, op.get("block"))
    if what == "remove":
        blocks.remove(block)
        return {}
    if what == "move":
        if op.get("before") != block["id"]:
            blocks.remove(block)
            blocks.insert(_place(blocks, op.get("before")), block)
        return {}
    if what == "copy":
        if len(blocks) >= MAX_BLOCKS:
            raise PageError(f"A page holds {MAX_BLOCKS} parts at most.")
        fresh = _again(block)
        blocks.insert(blocks.index(block) + 1, fresh)
        return {"block": fresh}
    if what == "turn":
        blocks[blocks.index(block)] = turned = _turned(block, str(op.get("type")))
        return {"block": turned}
    if what == "set":
        _set(block, {**COMMON, **BLOCKS[block["type"]]}, op.get("set"))
        return {"block": block}
    if what.startswith("column."):
        return _change_column(block, what, op)
    items = block.get("items")
    if items is None:
        raise PageError("That part has nothing like that.")
    if what == "item.add":
        if len(items) >= MAX_ITEMS:
            raise PageError(f"That part is full ({MAX_ITEMS:,}).")
        item = clean_item(block["type"], op.get("item"), block.get("columns"), keep_id=True)
        if any(item["id"] == i["id"] for b in blocks for i in b.get("items", ())):
            item["id"] = new_id()
        if item.get("done"):
            item.setdefault("done_at", now.isoformat(timespec="minutes"))
        if block["type"] == "goals":
            item.setdefault("since", now.date().isoformat())
        at = _place(items, op.get("before"))
        if op.get("after"):
            at = _place(items, op["after"], -1) + 1 or len(items)
        items.insert(at, item)
        return {"block": block, "item": item}
    if what == "clear":  # the ticked ones go
        block["items"] = [i for i in items if not i.get("done")]
        return {"block": block}
    item = item_of(block, op.get("item"))
    if what == "item.set":
        _set_item(block, item, op.get("set"), now)
        return {"block": block, "item": item}
    if what == "item.step":  # +1 from two places at once counts twice
        name = {"goals": "now", "numbers": "value"}.get(block["type"])
        by = number(op.get("by"))
        if name is None or by is None:
            raise PageError("That has no number to change.")
        _set_item(block, item, {name: (item.get(name) or 0) + by}, now)
        return {"block": block, "item": item}
    if what == "item.remove":
        items.remove(item)
        return {"block": block}
    if what == "item.move":
        return _move_item(page, block, item, op, now)
    if what == "mark":
        on = _just_day(op.get("day")) or now.date().isoformat()
        if block["type"] != "habits":
            raise PageError("Only a habit has days to tick.")
        days = {d for d in item.get("days", ()) if d != on} | (
            {on} if op.get("on", True) else set()
        )
        _set(item, ITEMS["habits"], {"days": sorted(days)})
        return {"block": block, "item": item}
    raise PageError("That isn't a change Abdoh knows.")


def _move_item(page: dict, block: dict, item: dict, op: dict, now: datetime) -> dict:
    """To another place, another column of a board, or another block of the same kind."""
    to = block_of(page, op["to"]) if op.get("to") else block
    if to["type"] != block["type"] or (to is not block and to["type"] == "table"):
        raise PageError("It doesn't fit there.")
    if op.get("column") is not None:
        column = _column_named(to, op["column"])
        if column is None:
            raise PageError("There's no column like that.")
        item["column"] = column["id"]
    elif to is not block and to["type"] == "board":
        item["column"] = to["columns"][0]["id"]
    if op.get("before") != item["id"]:
        block["items"].remove(item)
        to["items"].insert(_place(to["items"], op.get("before")), item)
    return {"block": to, "item": item}


def _change_column(block: dict, what: str, op: dict) -> dict:
    kind, columns = block["type"], block.get("columns")
    if kind not in COLUMNS:
        raise PageError("That part has no columns.")
    if what == "column.add":
        if len(columns) >= MAX_COLUMNS:
            raise PageError(f"{MAX_COLUMNS} columns at most.")
        column = clean_column(kind, op.get("column") or {}, keep_id=True)
        if any(c["id"] == column["id"] for c in columns):
            column["id"] = new_id("c")
        columns.insert(_place(columns, op.get("before")), column)
        return {"block": block}
    column = _column_named(block, op.get("column"))
    if column is None:
        raise PageError("That column isn't there any more.")
    if what == "column.set":
        before = column.get("kind", "text")
        changes = op.get("set") if isinstance(op.get("set"), dict) else {}
        _set(column, COLUMNS[kind], {k: v for k, v in changes.items() if k != "name" or v})
        if column.get("kind") == "text":
            del column["kind"]
        if kind == "table" and column.get("kind", "text") != before:
            for item in block["items"]:  # "12 €" becomes 12; what makes no sense there goes
                value = clean_cell(column, item["cells"].pop(column["id"], None))
                if value is not None:
                    item["cells"][column["id"]] = value
    elif what == "column.move":
        if op.get("before") != column["id"]:
            columns.remove(column)
            columns.insert(_place(columns, op.get("before")), column)
    elif what == "column.remove":
        if len(columns) < 2:
            raise PageError("The last column stays: remove the whole part instead.")
        columns.remove(column)
        if kind == "table":
            for item in block["items"]:
                item["cells"].pop(column["id"], None)
        else:  # its cards go to the first one
            for item in block["items"]:
                if item.get("column") == column["id"]:
                    item["column"] = columns[0]["id"]
    else:
        raise PageError("That isn't a change Abdoh knows.")
    return {"block": block}


# ----- what comes again -----


def _next(on: date, repeat: str) -> date:
    if repeat == "daily":
        return on + timedelta(days=1)
    if repeat == "weekdays":
        return on + timedelta(days={4: 3, 5: 2}.get(on.weekday(), 1))
    if repeat == "weekly":
        return on + timedelta(days=7)
    year, month = (on.year + 1, on.month) if repeat == "yearly" else (
        on.year + on.month // 12, on.month % 12 + 1)  # fmt: skip
    for last in (on.day, 30, 29, 28):  # the 31st of a shorter month is its last day
        try:
            return date(year, month, min(on.day, last))
        except ValueError:
            continue
    return on + timedelta(days=28)


def _new_round(done: date, today: date, repeat: str) -> bool:
    """A repeating one without a date: is it time again?"""
    if repeat == "weekly":
        return today.isocalendar()[:2] != done.isocalendar()[:2]
    if repeat == "monthly":
        return (today.year, today.month) != (done.year, done.month)
    if repeat == "yearly":
        return today.year != done.year
    return repeat != "weekdays" or today.weekday() < 5


def fresh(page: dict, today: date) -> bool:
    """Repeating things that were ticked come back when it's their time again, with their next
    date. They stay ticked for the rest of the day they were done. True when something did."""
    changed = False
    for block in page["blocks"]:
        if block["type"] != "list":
            continue
        for item in block["items"]:
            repeat = item.get("repeat")
            if not (repeat and item.get("done")):
                continue
            try:
                done = date.fromisoformat(str(item.get("done_at"))[:10])
            except ValueError:
                done = today - timedelta(days=1)
            if today <= done:
                continue
            due = item.get("due")
            if due:
                on = date.fromisoformat(due[:10])
                if today <= on:
                    continue
                while on < today:
                    on = _next(on, repeat)
                item["due"] = on.isoformat() + due[10:]
            elif not _new_round(done, today, repeat):
                continue
            tick(item, False, datetime.now())
            changed = True
    return changed

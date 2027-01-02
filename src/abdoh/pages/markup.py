"""A page as text, as the AI reads and writes it: Markdown, and a fenced part for what Markdown
doesn't have. `to_text(parse(text))` is the same page again (without the ids), so what Abdoh
reads is what it can write. A page that's still being written parses too: it fills in live.

    icon: 🎯
    colour: blue
    about: what I want to reach this year
    # This year
    - [ ] Call the bank !high @2027-01-05 (every month)
    | Thing | Cost |
    |---|---|
    | Tent | 120 |
    ```goals Reading {half}
    Read 24 books | 3 / 24 books | by 2027-12-31
    ```
"""

from __future__ import annotations

import json
import re

from abdoh.pages import model
from abdoh.pages.model import PageError

HEAD = ("title", "icon", "colour", "color", "cover", "about", "tags", "pinned", "width", "font",
        "paper", "text", "size", "private")  # fmt: skip
_HEAD = re.compile(rf"^({'|'.join(HEAD)})\s*:\s*(.*)$", re.I)
_TODO = re.compile(r"^(\s*)(?:[-*+]|\d+[.)])\s+\[([ xX✓])\]\s*(.*)$")
_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*$")
_FENCE = re.compile(r"^\s*(`{3,}|~{3,})\s*([\w-]*)\s*(.*)$")
_ATTRS = re.compile(r"\s*\{([^{}]*)\}\s*$")
_ROW = re.compile(r"^\s*\|.*\|\s*$")
_RULE = re.compile(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$")
_CALLOUT = re.compile(r"^>\s?(.*)$")
_DAY = r"\d{4}-\d\d-\d\d(?:[T ]\d{1,2}:\d\d)?"
_DUE = re.compile(rf"(?:^|\s)@({_DAY})")
_PRIO = re.compile(r"(?:^|\s)!(high|medium|low)\b", re.I)
_REPEAT = re.compile(
    r"\s*\((?:every )?(day|daily|weekdays?|week|weekly|month|monthly|year|yearly)\)\s*$", re.I
)
REPEAT = {"day": "daily", "weekday": "weekdays", "week": "weekly", "month": "monthly",
          "year": "yearly"}  # fmt: skip
EVERY = {"daily": "every day", "weekdays": "every weekday", "weekly": "every week",
         "monthly": "every month", "yearly": "every year"}  # fmt: skip
ALIASES = {"goal": "goals", "habit": "habits", "kanban": "board", "stats": "numbers",
           "number": "numbers", "dates": "countdown", "events": "calendar", "link": "links",
           "diary": "journal", "log": "journal", "image": "picture", "photo": "picture",
           "html": "app", "tracker": "habits", "todo": "list", "checklist": "list",
           "tip": "callout", "note": "callout"}  # fmt: skip


# ----- writing -----


def to_text(page: dict, ids: bool = False, most: int = 0) -> str:
    """The page for the AI. `most`: about how many characters (long lists are cut, and say so)."""
    lines = [f"{k}: {page[k]}" for k in ("icon", "colour", "cover") if page.get(k)]
    if page.get("about"):
        lines.append("about: " + " ".join(page["about"].split()))
    if page.get("tags"):
        lines.append("tags: " + ", ".join(page["tags"]))
    lines += [f"{k}: {page[k]}" for k in ("width", "font", "paper", "text") if page.get(k)]
    parts = ["\n".join(lines)] if lines else []
    parts += [_block(b) for b in page["blocks"]]
    text = "\n\n".join(p for p in parts if p)
    if most and len(text) > most:
        text = text[:most].rsplit("\n", 1)[0] + "\n(… the page goes on: read it for the rest)"
    return text


def _attrs(block: dict) -> str:
    found = [str(block[k]) for k in ("width", "colour") if block.get(k)]
    found += ["folded"] if block.get("folded") else []
    found += ["rings"] if block.get("style") == "rings" else []
    found += [f"view {block['view']}"] if block.get("view") else []
    found += [f"sort {block['sort']}"] if isinstance(block.get("sort"), str) else []
    found += ["hide done"] if block.get("hide_done") else []
    found += [f"height {block['height']}"] if block.get("height") else []
    found += [f"every {block['every']}"] if block.get("every") else []
    return f" {{{', '.join(found)}}}" if found else ""


def _n(value) -> str:
    return "" if value is None else str(value)


def _bar(*cells) -> str:
    """Parts of a line with | between them; empty ones at the end are left out."""
    cells = [str(c if c is not None else "").replace("|", "/").replace("\n", " ") for c in cells]
    while cells and not cells[-1]:
        cells.pop()
    return " | ".join(cells)


def _todo(item: dict) -> str:
    words = [item.get("text", "")]
    words += [f"!{item['prio']}"] if item.get("prio") else []
    words += [f"@{item['due'].replace('T', ' ')}"] if item.get("due") else []
    words += [f"({EVERY[item['repeat']]})"] if item.get("repeat") else []
    pad = "  " * item.get("indent", 0)
    line = f"{pad}- [{'x' if item.get('done') else ' '}] {' '.join(words)}"
    if item.get("note"):
        line += "".join(f"\n{pad}    > {x}" for x in item["note"].splitlines())
    return line


def _fence(kind: str, block: dict, body: str) -> str:
    title = f" {block['title']}" if block.get("title") else ""
    ticks = "```"
    while ticks in body:
        ticks += "`"
    return f"{ticks}{kind}{title}{_attrs(block)}\n{body}\n{ticks}"


def _block(block: dict) -> str:
    kind, items = block["type"], block.get("items", [])
    if kind == "heading":
        return "#" * block.get("level", 2) + " " + block.get("text", "") + _attrs(block)
    if kind == "text":
        body = block.get("text", "")
        plain = not _attrs(block) and not block.get("title") and parse_blocks(body) == [
            {"type": "text", "text": body.strip("\n")}]  # fmt: skip
        return body if plain or not body else _fence("text", block, body)
    if kind == "divider":
        return "---"
    if kind == "callout":
        return _fence("callout", {**block, "title": f"{block.get('icon') or ''}"},
                      block.get("text", ""))  # fmt: skip
    if kind == "list":
        style = block.get("style")
        if style:
            marks = [f"{i}." if style == "numbers" else "-" for i in range(1, len(items) + 1)]
            return _fence(style, block, "\n".join(
                f"{'  ' * i.get('indent', 0)}{m} {i.get('text', '')}"
                for m, i in zip(marks, items, strict=True)))  # fmt: skip
        body = "\n".join(map(_todo, items))
        fenced = block.get("title") or _attrs(block) or not items
        return _fence("list", block, body) if fenced else body
    if kind == "table":
        return _table(block)
    if kind == "goals":
        rows = [_bar(i.get("text", ""), _progress(i), f"by {i['by']}" if i.get("by") else "",
                     i.get("note")) for i in items]  # fmt: skip
        return _fence("goals", block, "\n".join(rows))
    if kind == "habits":
        rows = [_bar(f"{i.get('icon', '')} {i.get('text', '')}".strip(),
                     f"{i['goal']} a week" if i.get("goal") else "",
                     " ".join(i.get("days", ())[-31:])) for i in items]  # fmt: skip
        return _fence("habits", block, "\n".join(rows))
    if kind == "board":
        rows = []
        for column in block["columns"]:
            rows.append(f"# {column['name']}")
            for i in items:
                if i.get("column") == column["id"]:
                    due = f" @{i['due'].replace('T', ' ')}" if i.get("due") else ""
                    rows.append(_bar(f"- {i.get('text', '')}{due}", i.get("note")))
        return _fence("board", block, "\n".join(rows))
    if kind == "numbers":
        rows = [_bar(i.get("text", ""), f"{_n(i.get('value', 0))} {i.get('unit', '')}".strip(),
                     f"step {i['step']}" if i.get("step") else "") for i in items]  # fmt: skip
        return _fence("numbers", block, "\n".join(rows))
    if kind == "chart":
        names = (("kind", "type"), ("labels", "labels"), ("series", "series"), ("unit", "unit"),
                 ("from", "from"), ("label", "label"), ("values", "values"))  # fmt: skip
        data = {name: block[key] for key, name in names if block.get(key)}
        return _fence("chart", block, json.dumps(data, ensure_ascii=False))
    if kind == "countdown":
        rows = [_bar(f"{i.get('icon', '')} {i.get('text', '')}".strip(),
                     i.get("day", "").replace("T", " ")) for i in items]  # fmt: skip
        return _fence("countdown", block, "\n".join(rows))
    if kind == "calendar":
        rows = [_bar(i.get("day", "").replace("T", " ")
                     + (f" to {i['end']}" if i.get("end") else ""), i.get("text", ""),
                     i.get("note")) for i in items]  # fmt: skip
        return _fence("calendar", block, "\n".join(rows))
    if kind == "links":
        rows = [_bar(i.get("text", ""), i.get("url", ""), i.get("note")) for i in items]
        return _fence("links", block, "\n".join(rows))
    if kind == "journal":
        rows = [f"## {' '.join(x for x in (i.get('day', ''), i.get('mood', '')) if x)}\n"
                f"{i.get('text', '')}" for i in items]  # fmt: skip
        return _fence("journal", block, "\n".join(rows))
    if kind == "picture":
        return _fence("picture", block, block.get("what") or "a picture of the user's own")
    if kind == "app":
        kept = json.dumps(block["state"], ensure_ascii=False) if block.get("state") else "nothing"
        body = f"<!-- it keeps: {kept[:3000]} -->\n{block.get('html', '')}"
        return _fence("app", block, body)
    if kind == "live":
        said = f"\n---\n{block['text']}" if block.get("text") else ""
        return _fence("live", block, block.get("ask", "") + said)
    return ""


def _progress(item: dict) -> str:
    now, unit = _n(item.get("now", 0)), item.get("unit", "")
    start = f"from {item['start']}: " if item.get("start") is not None else ""
    if item.get("target") is None:
        return f"{start}{now} {unit}".strip()
    return f"{start}{now} / {item['target']} {unit}".strip()


def _table(block: dict) -> str:
    columns = block["columns"]
    rows = [[_cell_text(i["cells"].get(c["id"])) for c in columns] for i in block["items"]]
    marks = []
    for c in columns:
        words = [x for x in (c.get("kind"), c.get("total"), c.get("unit")) if x]
        words += ["/".join(c["choices"])] if c.get("choices") else []
        marks.append(" ".join(words))
    lines = ["| " + " | ".join(c["name"].replace("|", "/") for c in columns) + " |",
             "|" + "---|" * len(columns), *("| " + " | ".join(r) + " |" for r in rows)]  # fmt: skip
    body = "\n".join(lines)
    if block.get("title") or _attrs(block) or any(marks):
        kinds = "columns: " + "; ".join(m or "text" for m in marks) + "\n" if any(marks) else ""
        return _fence("table", block, kinds + body)
    return body


def _cell_text(value) -> str:
    if value is True:
        return "x"
    return str(value if value is not None else "").replace("|", "/").replace("\n", " ")


# ----- reading -----


def parse(text: str) -> dict:
    """What the AI wrote -> a page's content, for model.clean_page. Never fails for something
    that's only half there: what makes no sense stays as text."""
    lines = str(text or "").replace("\r\n", "\n").split("\n")
    page: dict = {}
    at = 0
    while at < len(lines):
        found = _HEAD.match(lines[at].strip())
        if found:
            name = {"color": "colour"}.get(found[1].lower(), found[1].lower())
            page[name] = found[2].strip()
        elif lines[at].strip():
            break
        at += 1
    page["blocks"] = parse_blocks("\n".join(lines[at:]))
    return page


def parse_blocks(text: str) -> list[dict]:
    lines = str(text or "").split("\n")
    blocks: list[dict] = []
    words: list[str] = []  # the plain text that's being gathered

    def put_words() -> None:
        body = "\n".join(words).strip("\n")
        if body.strip():
            blocks.append({"type": "text", "text": body})
        words.clear()

    at = 0
    while at < len(lines):
        line = lines[at]
        fence = _FENCE.match(line)
        if fence:
            kind = ALIASES.get(fence[2].lower(), fence[2].lower())
            end = at + 1
            while end < len(lines) and not _closes(lines[end], fence[1]):
                end += 1
            body = lines[at + 1 : end]
            whole = end < len(lines)
            made = _fenced(kind, fence[3], body, whole)
            if made is None:  # code, or a drawing: that's text with a fence in it
                words.extend(lines[at : end + 1])
                if not whole:
                    words.append(fence[1])
            else:
                put_words()
                blocks.append(made)
            at = end + 1
            continue
        if _TODO.match(line):
            put_words()
            end = at
            while end < len(lines) and (_TODO.match(lines[end]) or _is_note(lines, end)):
                end += 1
            blocks.append({"type": "list", "items": _todos(lines[at:end])})
            at = end
            continue
        if _ROW.match(line) and at + 1 < len(lines) and _is_rule(lines[at + 1]):
            put_words()
            end = at
            while end < len(lines) and _ROW.match(lines[end]):
                end += 1
            blocks.append(_read_table(lines[at:end], {}))
            at = end
            continue
        heading = _HEADING.match(line)
        if heading:
            put_words()
            words_of, attrs = _split_attrs(heading[2])
            blocks.append({"type": "heading", "level": min(3, len(heading[1])), "text": words_of,
                           **attrs})  # fmt: skip
        elif _RULE.match(line):
            put_words()
            blocks.append({"type": "divider"})
        elif _CALLOUT.match(line):
            put_words()
            end = at
            while end < len(lines) and _CALLOUT.match(lines[end]):
                end += 1
            body = [_CALLOUT.match(x)[1] for x in lines[at:end]]
            body[0] = re.sub(r"^\[!\w+\]\s*", "", body[0])
            blocks.append({"type": "callout", "text": "\n".join(body).strip("\n")})
            at = end
            continue
        elif not line.strip() and words and not words[-1].strip():
            pass  # one empty line is enough
        else:
            words.append(line)
        at += 1
    put_words()
    return blocks


def _closes(line: str, ticks: str) -> bool:
    bare = line.strip()
    return len(bare) >= len(ticks) and bare == ticks[0] * len(bare)


def _is_note(lines: list[str], at: int) -> bool:
    return bool(re.match(r"^\s+>\s?", lines[at]))


def _is_rule(line: str) -> bool:
    return bool(re.match(r"^\s*\|?(?:\s*:?-{1,}:?\s*\|)+\s*(?::?-+:?\s*)?\|?\s*$", line))


def _split_attrs(words: str) -> tuple[str, dict]:
    """ "Reading {half, blue}" -> ("Reading", {"width": "half", "colour": "blue"})."""
    found = _ATTRS.search(words)
    if not found:
        return words.strip(), {}
    attrs: dict = {}
    for one in re.split(r"[,;]", found[1]):
        one = re.sub(r"\s*[:=]\s*", " ", one.strip().lower())
        name, _, value = one.partition(" ")
        if one in model.WIDTHS:
            attrs["width"] = one
        elif one in ("rings", "bullets", "numbers"):
            attrs["style"] = one
        elif one == "folded":
            attrs["folded"] = True
        elif one == "hide done":
            attrs["hide_done"] = True
        elif name in ("view", "sort", "height", "every", "width", "colour", "color") and value:
            attrs[{"color": "colour"}.get(name, name)] = value
        elif model.colour(one):
            attrs["colour"] = one
    return words[: found.start()].strip(), attrs


def _todos(lines: list[str]) -> list[dict]:
    items: list[dict] = []
    for line in lines:
        found = _TODO.match(line)
        if found is None:
            if items:
                note = re.sub(r"^\s+>\s?", "", line)
                items[-1]["note"] = "\n".join(x for x in (items[-1].get("note"), note) if x)
            continue
        item = read_todo(found[3])
        if found[2] != " ":
            item["done"] = True
        if indent := len(found[1].replace("\t", "  ")) // 2:
            item["indent"] = indent
        items.append(item)
    return items


def read_todo(words: str) -> dict:
    """ "Call Sam !high @2027-01-05 (every week)" -> an item."""
    item: dict = {}
    if found := _REPEAT.search(words):
        name = re.sub(r"^(week|month|year)ly$|^weekdays$", lambda m: m[1] or "weekday",
                      found[1].lower())  # fmt: skip
        item["repeat"] = REPEAT.get(name, "daily")
        words = words[: found.start()]
    if found := _DUE.search(words):
        item["due"] = found[1]
        words = words[: found.start()] + words[found.end() :]
    if found := _PRIO.search(words):
        item["prio"] = found[1].lower()
        words = words[: found.start()] + words[found.end() :]
    return {"text": words.strip(), **item}


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _read_table(lines: list[str], attrs: dict, kinds: str = "") -> dict:
    names = _cells(lines[0]) if lines else ["Name"]
    columns = [{"id": f"c{i}0", "name": n or f"Column {i + 1}"} for i, n in enumerate(names)]
    for column, words in zip(columns, kinds.split(";"), strict=False):
        rest = []
        for word in words.split():
            low = word.lower()
            if low in model.KINDS:
                column["kind"] = low
            elif low in model.TOTALS:
                column["total"] = low
            elif "/" in word and column.get("kind") == "choice":
                rest = [*rest, word]
            elif rest:
                rest.append(word)
            else:
                column["unit"] = word
        if rest:
            column["choices"] = " ".join(rest).split("/")
    rows = [_cells(x) for x in lines[1:] if not _is_rule(x)]
    for i, column in enumerate(columns):  # "sum €" without the word number: still numbers
        held = [r[i] for r in rows if len(r) > i and r[i]]
        counted = column.get("unit") or column.get("total") not in (None, "count")
        if counted and "kind" not in column and all(model.number(v) is not None for v in held):
            column["kind"] = "number"
    items = [{"cells": {c["id"]: v for c, v in zip(columns, r, strict=False) if v}} for r in rows]
    return {"type": "table", "columns": columns, "items": items, **attrs}


def _bits(line: str) -> list[str]:
    return [b.strip() for b in re.sub(r"^\s*[-*]\s+", "", line).split("|")]


def _with_icon(words: str) -> dict:
    """ "🧘 Meditate" -> {"icon": "🧘", "text": "Meditate"}."""
    head, _, rest = words.partition(" ")
    if rest and head and not any(c.isalnum() for c in head) and ord(head[0]) > 0x2000:
        return {"icon": head, "text": rest.strip()}
    return {"text": words}


def _fenced(kind: str, info: str, body: list[str], whole: bool) -> dict | None:
    """A fenced part. None: it isn't one of a page's (code, a drawing)."""
    if kind in ("bullets", "numbers") and body and re.match(r"\s*(?:-|\d+\.)\s", body[0]):
        title, attrs = _split_attrs(info)
        items = []
        for line in body:
            if found := re.match(r"^(\s*)(?:[-*+]|\d+[.)])\s+(.*)$", line):
                items.append({"text": found[2], "indent": len(found[1]) // 2})
        return {"type": "list", "style": kind, "title": title, "items": items, **attrs}
    if kind not in model.BLOCKS or kind in ("heading", "divider"):
        return None
    title, attrs = _split_attrs(info)
    made = {"type": kind, "title": title, **attrs}
    lines = [x for x in body if x.strip()]
    text = "\n".join(body).strip("\n")
    if kind == "list":
        made["items"] = _todos([x if _TODO.match(x) or re.match(r"^\s+>", x)
                                else re.sub(r"^(\s*)(?:[-*+]\s+)?", r"\1- [ ] ", x)
                                for x in lines])  # fmt: skip
    elif kind == "text":
        made["text"] = text
    elif kind == "callout":
        made["icon"], made["title"] = made["title"], ""
        made["text"] = text
    elif kind == "table":
        kinds = ""
        if lines and lines[0].lower().startswith("columns:"):
            kinds, lines = lines[0].split(":", 1)[1], lines[1:]
        return {**_read_table(lines, attrs, kinds), "title": title}
    elif kind == "goals":
        made["items"] = [_goal(x) for x in lines]
    elif kind == "habits":
        made["items"] = [_habit(x) for x in lines]
    elif kind == "board":
        made.update(_board(lines))
    elif kind == "numbers":
        made["items"] = [_number(x) for x in lines]
    elif kind == "chart":
        made.update(_chart(text))
    elif kind == "countdown":
        made["items"] = [_dated(x) for x in lines]
    elif kind == "calendar":
        made["items"] = [_event(x) for x in lines]
    elif kind == "links":
        made["items"] = [_link(x) for x in lines]
    elif kind == "journal":
        made["items"] = _entries(body)
    elif kind == "picture":
        made["what"] = text
    elif kind == "app":
        made["html"] = re.sub(r"^\s*<!-- it keeps: .*? -->\n?", "", text, flags=re.S)
        if not whole:  # half an app would only show errors
            made["html"] = ""
    elif kind == "live":
        made["ask"], _, said = text.partition("\n---\n")
        made["text"] = said
    return made


def _goal(line: str) -> dict:
    bits = _bits(line)
    item = _with_icon(bits[0])
    if item.get("icon"):
        item["text"] = f"{item.pop('icon')} {item['text']}"
    for bit in bits[1:]:
        by = re.match(rf"^(?:by|until)\s+({_DAY})$", bit, re.I)
        found = re.match(
            r"^(?:from\s+(\S+)\s*:\s*)?([-+\d.,]+)\s*([^\d/]*?)\s*(?:/|of)\s*([-+\d.,]+)\s*(.*)$",
            bit,
        )
        if by:
            item["by"] = by[1]
        elif found:
            item.update(start=found[1], now=found[2], target=found[4], unit=found[5] or found[3])
        elif re.match(r"^[-+\d.,]+\s*%$", bit):
            item.update(now=bit, target=100, unit="%")
        elif re.match(r"^[-+\d.,]+(?:\s+\S+)?$", bit) and "now" not in item:
            item["now"], _, item["unit"] = bit.partition(" ")
        elif bit:
            item["note"] = bit
    return item


def _habit(line: str) -> dict:
    bits = _bits(line)
    item = _with_icon(bits[0])
    for bit in bits[1:]:
        if days := re.findall(r"\d{4}-\d\d-\d\d", bit):
            item["days"] = days
        elif found := re.match(r"^(\d)\b", bit):
            item["goal"] = found[1]
    return item


def _board(lines: list[str]) -> dict:
    columns: list[dict] = []
    items: list[dict] = []
    for line in lines:
        heading = re.match(r"^\s*#+\s*(.+)$", line)
        if heading:
            columns.append({"id": f"c{len(columns)}0", "name": heading[1].strip()})
            continue
        if not columns:
            columns.append({"id": "c00", "name": "To do"})
        bits = _bits(re.sub(r"\[[ xX]\]\s*", "", line))
        item = read_todo(bits[0])
        item.pop("repeat", None)
        items.append({**item, "column": columns[-1]["id"], "note": " ".join(bits[1:])})
    return {"columns": columns, "items": items}


def _number(line: str) -> dict:
    bits = _bits(line)
    item: dict = {"text": bits[0]}
    for bit in bits[1:]:
        if found := re.match(r"^step\s+(\S+)$", bit, re.I):
            item["step"] = found[1]
        elif found := re.match(r"^([^\d+-]*)([-+]?[\d.,]+)\s*(.*)$", bit):
            item["value"], item["unit"] = found[2], (found[3] or found[1]).strip()
    return item


def _chart(text: str) -> dict:
    try:
        data = json.loads(text)
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    found = {k: data.get(k) for k in ("labels", "series", "unit", "from", "label", "values")}
    found["kind"] = data.get("type") or data.get("kind")
    if data.get("title"):
        found["title"] = data["title"]
    return {k: v for k, v in found.items() if v}


def _dated(line: str) -> dict:
    bits = _bits(line)
    days = [b for b in bits if model.day(b)]
    words = [b for b in bits if b and not model.day(b)]
    return {**_with_icon(words[0] if words else ""), "day": days[0] if days else None}


def _event(line: str) -> dict:
    bits = _bits(line)
    found = re.match(rf"^({_DAY})(?:\s*(?:to|-|–)\s*(\d{{4}}-\d\d-\d\d))?", bits[0])
    if not found:
        return {"text": bits[0], "day": next((b for b in bits[1:] if model.day(b)), None)}
    return {"day": found[1], "end": found[2], "text": bits[1] if len(bits) > 1 else "",
            "note": " ".join(bits[2:])}  # fmt: skip


def _link(line: str) -> dict:
    if found := re.match(r"^\s*(?:[-*]\s+)?\[([^\]]+)\]\((\S+?)\)\s*[-–|]?\s*(.*)$", line):
        return {"text": found[1], "url": found[2], "note": found[3]}
    bits = _bits(line)
    at = next((i for i, b in enumerate(bits) if model.url(b)), None)
    if at is None:
        return {"text": bits[0], "note": " ".join(bits[1:])}
    words = [b for i, b in enumerate(bits) if i != at]
    return {"text": words[0] if words else "", "url": bits[at], "note": " ".join(words[1:])}


def _entries(body: list[str]) -> list[dict]:
    items: list[dict] = []
    for line in body:
        head = re.match(rf"^\s*#*\s*({_DAY})\s*(.*)$", line)
        if head:
            mood, _, rest = head[2].partition("|")
            if rest or not _is_mood(mood):
                rest, mood = rest or mood, mood if rest and _is_mood(mood) else ""
            items.append({"day": head[1], "mood": mood.strip(), "text": rest.strip()})
        elif items:
            items[-1]["text"] = f"{items[-1]['text']}\n{line}".strip("\n")
    return items


def _is_mood(words: str) -> bool:
    words = words.strip()
    return len(words) <= 4 and not any(c.isalnum() for c in words)


def page_from(text: str, title: str = "") -> dict:
    """A whole page the AI wrote, cleaned. Raises PageError when there's nothing in it."""
    page = parse(text)
    if title:
        page["title"] = title
    page = model.clean_page(page, lenient=True)
    if not page["blocks"]:
        raise PageError("There was nothing on that page.")
    return page

"""Markdown to HTML, for a chat that's saved as a web page (engine/export.py): what agents write,
like abdoh_core/web/markdown.js shows it. Everything they wrote is escaped, and a link only goes to
the web or an address; one to a file of the project is only its words.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from html import escape

_FENCE = re.compile(r"^\s*(`{3,}|~{3,})\s*([\w+#.-]*)")
_ITEM = re.compile(r"^(\s*)([-*+]|\d{1,9}[.)])\s+(.*)$")
_HEAD = re.compile(r"^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
_RULE = re.compile(r"^\s{0,3}([-*_])(?:\s*\1){2,}\s*$")
_TABLE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
_TICK = re.compile(r"^\[([ xX])\]\s+")

_CODE = re.compile(r"(`+)(.+?)(?<!`)\1(?!`)", re.S)
_IMAGE = re.compile(r"!\[([^\]\n]*)\]\((<[^>\n]+>|[^)\s]+)[^)\n]*\)")
_LINK = re.compile(r"\[([^\]\n]+)\]\((<[^>\n]+>|[^)\s]+)[^)\n]*\)")
_ADDRESS = re.compile(r"https?://[^\s<>\"'`]+[^\s<>\"'`.,;:!?)\]]")
_MARKS = (
    (re.compile(r"\*\*(\S(?:.*?\S)?)\*\*"), r"<strong>\1</strong>"),
    (re.compile(r"(?<!\w)__(\S(?:.*?\S)?)__(?!\w)"), r"<strong>\1</strong>"),
    (re.compile(r"(?<![\w*])\*(\S(?:[^*]*?\S)?)\*(?![\w*])"), r"<em>\1</em>"),
    (re.compile(r"(?<!\w)_(\S(?:[^_]*?\S)?)_(?!\w)"), r"<em>\1</em>"),
    (re.compile(r"~~(\S(?:.*?\S)?)~~"), r"<del>\1</del>"),
)
_ANCHOR = re.compile(r"</?a\b[^>]*>")
_KEPT = re.compile("\x00(\\d+)\x00")

Picture = Callable[[str], str]  # its path in the text -> a data URL ("" when it can't be shown)


def _goes(address: str) -> bool:
    return address.lower().startswith(("http://", "https://", "mailto:"))


def inline(text: str, picture: Picture | None = None) -> str:
    """One paragraph's words, with code, links, pictures, bold and italics."""
    kept: list[str] = []

    def keep(html: str) -> str:
        kept.append(html)
        return f"\x00{len(kept) - 1}\x00"

    def code(m) -> str:
        return keep(f"<code>{escape(m[2].strip() or m[2])}</code>")

    def image(m) -> str:
        path = m[2].strip("<>")
        if path.lower().startswith(("http://", "https://")):  # nothing is loaded from the web
            return keep(_a(path, escape(m[1] or path)))
        shown = picture(path) if picture is not None else ""
        if not shown:
            return keep(f"<em>[Picture: {escape(m[1] or path)}]</em>")
        return keep(f'<img src="{escape(shown)}" alt="{escape(m[1])}">')

    def link(m) -> str:
        to = m[2].strip("<>")
        if not _goes(to):
            return m[1]
        inside = _KEPT.sub(lambda k: _ANCHOR.sub("", kept[int(k[1])]), _marked(m[1]))
        return keep(_a(to, inside))  # a linked badge: one link, not two in each other

    text = _CODE.sub(code, text.replace("\x00", ""))
    text = _LINK.sub(link, _IMAGE.sub(image, text))
    text = _ADDRESS.sub(lambda m: keep(_a(m[0], escape(m[0]))), text)
    text = _marked(text)
    while _KEPT.search(text):
        text = _KEPT.sub(lambda m: kept[int(m[1])], text)
    return text


def _marked(text: str) -> str:
    """Escaped, with its bold and italics."""
    text = escape(text, quote=False)
    for pattern, tags in _MARKS:
        text = pattern.sub(tags, text)
    return text


def _a(to: str, words: str) -> str:
    return f'<a href="{escape(to)}" rel="noopener noreferrer">{words}</a>'


def _lines(parts: Iterable[str]) -> str:
    return "\n".join(parts)


def _indent(line: str) -> int:
    line = line.expandtabs(4)
    return len(line) - len(line.lstrip(" "))


def _cells(line: str) -> list[str]:
    line = line.strip().removeprefix("|")
    line = line[:-1] if line.endswith("|") and not line.endswith("\\|") else line
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line)]


def html(text: str, picture: Picture | None = None) -> str:
    return _lines(_blocks(str(text or "").replace("\r\n", "\n").split("\n"), picture))


def _starts(lines: list[str], i: int) -> bool:
    """A line that ends the paragraph before it."""
    line = lines[i]
    return bool(
        not line.strip() or _FENCE.match(line) or _HEAD.match(line) or _RULE.match(line)
        or _ITEM.match(line) or line.lstrip().startswith(">") or _is_table(lines, i)
    )  # fmt: skip


def _is_table(lines: list[str], i: int) -> bool:
    return "|" in lines[i] and i + 1 < len(lines) and "|" in lines[i + 1] and bool(
        _TABLE.match(lines[i + 1])
    )  # fmt: skip


def _blocks(lines: list[str], picture: Picture | None):
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
        elif fence := _FENCE.match(line):
            end, by = i + 1, _indent(line)
            while end < len(lines) and not (
                lines[end].strip().startswith(fence[1]) and not lines[end].strip(" \t`~")
            ):
                end += 1
            code = [x[min(by, _indent(x)) :] for x in lines[i + 1 : end]]
            yield f"<pre><code>{escape(_lines(code), quote=False)}</code></pre>"
            i = end + 1
        elif head := _HEAD.match(line):
            size = min(6, len(head[1]) + 2)  # under the chat's own headings
            yield f"<h{size}>{inline(head[2], picture)}</h{size}>"
            i += 1
        elif _RULE.match(line):
            yield "<hr>"
            i += 1
        elif line.lstrip().startswith(">"):
            end = i
            while end < len(lines) and lines[end].lstrip().startswith(">"):
                end += 1
            inside = [re.sub(r"^\s*> ?", "", x) for x in lines[i:end]]
            yield f"<blockquote>{_lines(_blocks(inside, picture))}</blockquote>"
            i = end
        elif _ITEM.match(line):
            i, made = _list(lines, i, picture)
            yield made
        elif _is_table(lines, i):
            i, made = _table(lines, i, picture)
            yield made
        else:
            end = i + 1
            while end < len(lines) and not _starts(lines, end):
                end += 1
            yield f"<p>{inline(_lines(x.strip() for x in lines[i:end]), picture)}</p>"
            i = end


def _table(lines: list[str], i: int, picture) -> tuple[int, str]:
    def row(line: str, tag: str) -> str:
        cells = "".join(f"<{tag}>{inline(c, picture)}</{tag}>" for c in _cells(line))
        return f"<tr>{cells}</tr>"

    rows, end = [row(lines[i], "th")], i + 2
    while end < len(lines) and "|" in lines[end] and lines[end].strip():
        rows.append(row(lines[end], "td"))
        end += 1
    return end, f"<table>{_lines(rows)}</table>"


def _list(lines: list[str], i: int, picture) -> tuple[int, str]:
    """The list that starts at lines[i], and what's in its items (parsed again)."""
    first = _ITEM.match(lines[i])
    base, ordered = _indent(first[1]), first[2][0].isdigit()
    items = []
    while i < len(lines):
        m = _ITEM.match(lines[i])
        if m is None or m[2][0].isdigit() != ordered or not base <= _indent(lines[i]) <= base + 1:
            break
        inside, room, i = [m[3]], _indent(lines[i]) + 2, i + 1
        while i < len(lines):
            line = lines[i]
            if not line.strip():
                after = next((x for x in lines[i:] if x.strip()), "")
                if _indent(after) < room:
                    break
            elif _indent(line) < room and (_starts(lines, i) or not lines[i - 1].strip()):
                break
            inside.append(line.expandtabs(4)[min(room, _indent(line)) :])
            i += 1
        while i < len(lines) and not lines[i].strip() and any(x.strip() for x in lines[i:]):
            i += 1
        items.append(_item(inside, picture))
    start = f' start="{int(first[2][:-1])}"' if ordered and int(first[2][:-1]) != 1 else ""
    tag = "ol" if ordered else "ul"
    return i, f"<{tag}{start}>{_lines(items)}</{tag}>"


def _item(lines: list[str], picture) -> str:
    box = ""
    if tick := _TICK.match(lines[0]):
        box = "\N{BALLOT BOX} " if tick[1] == " " else "\N{BALLOT BOX WITH CHECK} "
        lines = [lines[0][tick.end() :], *lines[1:]]
    made = list(_blocks(lines, picture))
    if made and made[0].startswith("<p>"):  # its first words stand beside the point
        made[0] = made[0][3:-4]
    return f"<li>{box}{_lines(made)}</li>"

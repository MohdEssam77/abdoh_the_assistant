"""A chat saved as a document (ABDOH_EPIC_27.md, story 369): Markdown, or one web page with its
pictures inside, that opens anywhere and prints well. With or without what the agents did (their
commands, files and what came back).

It's written piece by piece, so a long chat isn't in the memory twice. Nothing in the page is
loaded from the web, and no script runs in it.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from datetime import datetime
from html import escape

from codoh.engine import markdown
from codoh.engine.boxes import names_of

KINDS = {"md": "text/markdown", "html": "text/html"}
SIDE = 1600  # a picture's longest side in the page: sharp on paper, not a camera's 12 megapixels
_CONTROL = re.compile(r"[\x00-\x1f<>:\"/\\|?*]+")

CSS = """
:root { color-scheme: light dark; --text: #1d1b26; --soft: #6a6778; --line: #e2dfec;
  --box: #f5f3fa; --user: #ece8ff; --link: #4b35d6; }
@media screen and (prefers-color-scheme: dark) { :root { --text: #e9e7f1; --soft: #a19eb0;
  --line: #35323f; --box: #211f29; --user: #2c2747; --link: #a99cff; }
  body { background: #17151d; } }
* { box-sizing: border-box; }
body { margin: 0 auto; max-width: 820px; padding: 32px 20px 64px; color: var(--text);
  font: 16px/1.6 system-ui, "Segoe UI", sans-serif; overflow-wrap: break-word; }
h1 { margin: 0; font-size: 26px; line-height: 1.3; }
header { margin-bottom: 28px; padding-bottom: 16px; border-bottom: 1px solid var(--line); }
small, header p, .note { color: var(--soft); font-size: 13.5px; }
header p { margin: 4px 0 0; }
.user { margin: 28px 0 14px; padding: 12px 16px; border-radius: 14px; background: var(--user); }
.user .said { white-space: pre-wrap; }
h2 { margin: 18px 0 2px; font-size: 14px; }
h3, h4, h5, h6 { margin: 18px 0 6px; line-height: 1.35; }
p { margin: 8px 0; }
a { color: var(--link); }
img { display: block; max-width: 100%; margin: 10px 0; border-radius: 8px; }
code { padding: 1px 5px; border-radius: 5px; background: var(--box);
  font: 0.88em Consolas, monospace; }
pre { padding: 12px 14px; border-radius: 10px; background: var(--box); white-space: pre-wrap;
  font: 13px/1.5 Consolas, monospace; }
pre code { padding: 0; background: none; font: inherit; }
blockquote { margin: 8px 0; padding: 0 0 0 14px; border-left: 3px solid var(--line); }
table { border-collapse: collapse; } th, td { padding: 5px 10px; border: 1px solid var(--line);
  text-align: left; }
hr { border: 0; border-top: 1px solid var(--line); }
details { margin: 4px 0; } summary { color: var(--soft); font-size: 13.5px; cursor: pointer; }
.error { padding: 10px 14px; border: 1px solid #c8463c; border-radius: 10px; }
@media print { body { max-width: none; padding: 0; font-size: 11pt; } .user, pre, img, table {
  break-inside: avoid; } pre { max-height: none; } details::details-content { display: block;
  content-visibility: visible; } * { print-color-adjust: exact; } }
"""


def file_name(title: str, kind: str) -> str:
    """The chat's name as a file's: "Fix the login.html"."""
    name = " ".join(_CONTROL.sub(" ", str(title or "")).split()).strip(". ")[:80].strip()
    return f"{name or 'Chat'}.{kind}"


def _when(at) -> str:
    try:
        d = datetime.fromtimestamp(float(at))
    except (TypeError, ValueError, OSError, OverflowError):
        return ""
    return f"{d:%b} {d.day}, {d.year}, {d.hour % 12 or 12}:{d:%M} {'PM' if d.hour >= 12 else 'AM'}"


def _took(seconds) -> str:
    seconds = round(float(seconds or 0))
    return f"{seconds // 60}m {seconds % 60}s" if seconds >= 60 else f"{seconds}s"


def pieces(items: list[dict], steps: bool, who: Callable[[dict], str]) -> Iterator[tuple]:
    """What the document has, one after another: (what, words, the rest as a dict)."""
    last = ""  # who is speaking
    asides: dict[str, list[dict]] = {}  # the boxes below an answer (boxes.py)
    for item in items:
        if item.get("kind") == "thread" and item.get("talk") and not item.get("gone"):
            asides.setdefault(item.get("parent", ""), []).append(item)
    for item in items:
        kind, text = item.get("kind"), str(item.get("text") or "")
        if kind == "user":
            if item.get("state") == "queued":  # its agent never got it
                continue
            files = [str(a.get("name") or "file") for a in item.get("attachments") or []]
            yield "user", text, {"at": item.get("at"), "files": files, "item": item,
                                 "not_sent": item.get("state") == "not_sent"}  # fmt: skip
            last = ""
        elif kind in ("assistant", "plan", "side") and text.strip():
            speaker = who(item.get("by") or {})
            speaker += {"plan": ": the plan", "side": ", on the side"}.get(kind, "")
            if speaker != last:
                yield "who", speaker, {}
                last = speaker
            yield "said", text, {}
            if item.get("react"):
                yield "note", f"You reacted: {item['react']}", {}
            for box in asides.get(item.get("id", ""), []):
                talk = [
                    ("You" if t.get("who") == "user" else "Answer", str(t["text"]) + names_of(t))
                    for t in box["talk"]
                    if t.get("text")
                ]
                yield "aside", str(box.get("quote") or ""), {"talk": talk}
        elif kind == "step":
            yield "note", f"Step {item.get('n')} of {item.get('of')}: {item.get('task') or ''}", {}
            last = ""
        elif kind == "error" and text:
            yield "error", text, {}
        elif kind == "note" and text:
            yield "note", text, {}
        elif kind == "changes" and item.get("files"):
            n = item["files"]
            files = "1 file" if n == 1 else f"{n} files"
            added, removed = item.get("added") or 0, item.get("removed") or 0
            yield "note", f"{files} changed (+{added} \N{MINUS SIGN}{removed})", {}
        elif kind == "done" and item.get("seconds"):
            yield "note", f"Done in {_took(item['seconds'])}", {}
        elif kind == "tool" and steps:
            title = str(item.get("title") or item.get("tool") or "Step")
            if item.get("ok") is False:
                title += " (failed)"
            inside = [str(item.get(k) or "") for k in ("detail", "diff", "output")]
            yield "step", title, {"inside": [x for x in inside if x.strip() and x != title]}


def _fence(text: str) -> str:
    """A code block that ends where it should, whatever is in it."""
    longest = max((len(m) for m in re.findall(r"`{3,}", text)), default=2)
    marks = "`" * (longest + 1)
    return f"{marks}\n{text.rstrip()}\n{marks}"


def as_markdown(chat: dict, items: list[dict], steps: bool, who) -> Iterator[str]:
    yield f"# {chat.get('title') or 'Chat'}\n\n"
    yield f"*{_head(chat)}*\n"
    for what, text, more in pieces(items, steps, who):
        if what == "user":
            late = " (not sent)" if more["not_sent"] else ""
            yield f"\n---\n\n## You{late}\n\n*{_when(more['at'])}*\n\n{text.strip()}\n"
            if more["files"]:
                yield f"\nAttached: {', '.join(more['files'])}\n"
        elif what == "who":
            yield f"\n### {text}\n"
        elif what == "said":
            yield f"\n{text.strip()}\n"
        elif what == "aside":  # a box below it, set in
            about = f"*On “{' '.join(text.split())}”*\n\n" if text else ""
            talk = "\n\n".join(f"**{who_}:** {words.strip()}" for who_, words in more["talk"])
            rows = "\n".join(f"> {row}".rstrip() for row in f"{about}{talk}".splitlines())
            yield f"\n{rows}\n"
        elif what == "error":
            yield f"\n**That didn't work:** {text.strip()}\n"
        elif what == "step":
            yield f"\n- {' '.join(text.split())}\n"
            for inside in more["inside"]:
                yield f"\n{_fence(inside)}\n"
        else:
            yield f"\n*{' '.join(text.split())}*\n"


def as_page(chat: dict, items: list[dict], steps: bool, who, picture, attached) -> Iterator[str]:
    """`picture(path)`: a picture of an answer as a data URL ("" for none); `attached(item)`: the
    pictures attached to a message, each (name, data URL), one at a time."""
    title = escape(str(chat.get("title") or "Chat"))
    yield (
        '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
        "img-src data:; style-src 'unsafe-inline'\">\n"
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{title}</title>\n<style>{CSS}</style>\n</head>\n<body>\n"
        f"<header><h1>{title}</h1><p>{escape(_head(chat))}</p></header>\n"
    )
    for what, text, more in pieces(items, steps, who):
        if what == "user":
            late = " \N{MIDDLE DOT} not sent" if more["not_sent"] else ""
            said_at = f"You \N{MIDDLE DOT} {_when(more['at'])}{late}"
            yield f'<section class="user"><small>{said_at}</small>'
            yield f'<div class="said">{escape(text.strip(), quote=False)}</div>'
            shown = set()
            for name, url in attached(more["item"]):
                shown.add(name)
                yield f'<img src="{url}" alt="{escape(name)}">'
            if rest := [f for f in more["files"] if f not in shown]:
                yield f"<small>Attached: {escape(', '.join(rest))}</small>"
            yield "</section>\n"
        elif what == "who":
            yield f"<h2>{escape(text)}</h2>\n"
        elif what == "said":
            yield f"{markdown.html(text, picture)}\n"
        elif what == "aside":
            about = f"<small>On “{escape(' '.join(text.split()))}”</small>" if text else ""
            talk = "".join(f"<p><b>{who_}</b></p>{markdown.html(words, picture)}"
                           for who_, words in more["talk"])  # fmt: skip
            yield f"<blockquote>{about}{talk}</blockquote>\n"
        elif what == "error":
            yield f'<p class="error">{escape(text)}</p>\n'
        elif what == "step":
            boxes = [escape(x.rstrip(), quote=False) for x in more["inside"]]
            inside = "".join(f"<pre>{box}</pre>" for box in boxes)
            line = escape(" ".join(text.split()))
            yield (
                f"<details><summary>{line}</summary>{inside}</details>\n"
                if inside
                else (f'<p class="note">{line}</p>\n')
            )
        else:
            yield f'<p class="note">{escape(text)}</p>\n'
    yield "</body>\n</html>\n"


def _head(chat: dict) -> str:
    """ "weather-app · Jan 5, 2027, 9:12 AM". The project's name, not where it is."""
    name = re.split(r"[\\/]", str(chat.get("folder") or "").rstrip("\\/"))[-1]
    return " \N{MIDDLE DOT} ".join(x for x in (name, _when(chat.get("created"))) if x)

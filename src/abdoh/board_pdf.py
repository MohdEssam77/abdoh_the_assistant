"""The board as a PDF: what the Act as page shows (text, math, drawings, pictures), printed by
Edge in the background (`msedge --headless --print-to-pdf`, on every Windows 11 PC; checked on
the owner's laptop 2026-11-25) into Documents\\Abdoh\\Boards.

The page sends the board as it shows it (already drawn and cleaned by board.js); Abdoh wraps it
in one printable page with KaTeX's CSS (its fonts load from the app's own folder), takes out
anything that could run (scripts, event attributes) once more, and lets Edge print it. No Edge:
the page opens the print dialog instead ("Microsoft Print to PDF"), and when Edge makes no PDF
(twice: a second try after a moment), too. What Edge said goes to the log.

Edge can return before it has written the PDF: in the owner's running Abdoh it handed the print
to a process of its own and exited at once (2026-11-27), so the PDF came a second later and
Abdoh, cleaning up the page and Edge's profile meanwhile, failed. So Abdoh waits for a finished
PDF (it ends with %%EOF) and keeps Edge's files until then; what Edge can't let go of yet is
left in Temp and tidied the next time.
"""

import html as html_text
import logging
import os
import re
import shutil
import subprocess
import tempfile
import time
from datetime import datetime
from pathlib import Path

from abdoh_core.text import utf8

log = logging.getLogger(__name__)

WEB = Path(__file__).resolve().parent / "ui" / "web"
FOLDER_NAME = ("Abdoh", "Boards")
EDGE_SECONDS = 60
TRIES = 2  # Edge made no PDF: once more (it may have been updating, or busy starting)
RETRY_SECONDS = 1.0
# Edge returned: wait this long for the PDF to be there and finished (it may still be writing).
WAIT_SECONDS = 15.0
FAILED_WAIT_SECONDS = 3.0  # ... and this long when Edge said it failed (an exit code)
POLL_SECONDS = 0.2
TITLE_SECONDS = 15.0  # Abdoh's AI names the PDF in this long, or the board's heading does
TITLE_TEXT = 2500  # characters of the board the AI reads to name it
TEMP_PREFIX = "abdoh-board-"
LEFTOVER_SECONDS = 3600.0  # Edge's files left in Temp are tidied after an hour
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
EDGE_PATHS = (
    r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
    r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
    r"%LocalAppData%\Microsoft\Edge\Application\msedge.exe",
)
PRINT_CSS = """
@page { size: A4; margin: 16mm 14mm; }
* { box-sizing: border-box; }
body { font-family: "Segoe UI", Arial, sans-serif; color: #1a1a1a; background: #fff; margin: 0;
  font-size: 11.5pt; line-height: 1.5; }
header { border-bottom: 2px solid #0d9668; padding-bottom: 6px; margin-bottom: 14px; }
header h1 { font-size: 17pt; margin: 0; }
header small { color: #6b7280; }
.board-item { border: 1px solid #d8dbe0; border-radius: 10px; padding: 10px 14px; margin: 0 0 12px;
  box-decoration-break: clone; }
.board-item.whole { break-inside: avoid; }
.board-item h3, .board-item h4 { break-after: avoid; }
.board-code, .board-paper, .board-picture, .board-item tr, .board-item li,
.board-math.display { break-inside: avoid; }
.board-item p { white-space: pre-wrap; margin: 0 0 6px; }
.board-item h3, .board-item h4 { margin: 2px 0 6px; }
.board-item table { border-collapse: collapse; margin: 4px 0 8px; }
.board-item td, .board-item th { border: 1px solid #d8dbe0; padding: 3px 8px; }
.board-code { border: 1px solid #d8dbe0; border-radius: 8px; overflow: hidden; margin: 0 0 8px; }
.board-code-head { font-size: 9pt; color: #6b7280; padding: 3px 10px;
  border-bottom: 1px solid #d8dbe0; }
.board-code-head button { display: none; }
.board-code pre { margin: 0; padding: 8px 10px; white-space: pre-wrap; font-size: 9.5pt;
  font-family: Consolas, "Cascadia Code", monospace; font-variant-ligatures: none; }
.board-drawing pre[hidden] { display: none; }
.board-paper { display: flex; justify-content: center; padding: 8px; }
.board-paper svg { max-width: 100%; max-height: 120mm; height: auto; }
.board-picture { margin: 0 0 8px; text-align: center; }
.board-picture img { max-width: 100%; max-height: 110mm; border-radius: 8px; }
.board-picture figcaption { font-size: 8.5pt; color: #6b7280; }
.board-note { color: #6b7280; font-size: 9pt; }
.board-math.display { display: block; text-align: center; margin: 4px 0; }
"""


class BoardPdfError(RuntimeError):
    """No PDF: the message is safe to show and say."""


def find_edge(env=os.environ) -> Path | None:
    for pattern in EDGE_PATHS:
        path = Path(re.sub(r"%([^%]+)%", lambda m: env.get(m.group(1), ""), pattern))
        if path.is_file():
            return path
    found = shutil.which("msedge")
    return Path(found) if found else None


def boards_folder(documents: Path | None = None) -> Path:
    """Documents\\Abdoh\\Boards, in the real Documents folder (OneDrive moves it)."""
    if documents is None:
        from abdoh.claude.code import user_folders

        documents = user_folders().get("Documents", Path.home() / "Documents")
    return Path(documents).joinpath(*FOLDER_NAME)


def _safe(html: str) -> str:
    """Once more, nothing that could run: scripts, event attributes, javascript: links."""
    html = re.sub(r"<script\b[^>]*>.*?</script\s*>", "", html, flags=re.I | re.S)
    html = re.sub(r"<(iframe|object|embed|link|meta)\b[^>]*>", "", html, flags=re.I)
    html = re.sub(r"\son[a-z]+\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", "", html, flags=re.I)
    return re.sub(r"javascript:", "", html, flags=re.I)


# A card about this many lines tall (half a page) or less is kept on one page; a taller one may
# break across pages. Keeping a long card whole pushed it past the heading, so the first page of
# the PDF was empty but for the title.
WHOLE_CARD_LINES = 22
LINE_CHARS = 95  # characters on one printed line, about


def card_lines(card: str) -> float:
    """About how many printed lines a card takes."""
    blocks = len(re.findall(r"<(?:p|li|tr|h[1-6]|br)\b", card, flags=re.I))
    pictures = len(re.findall(r"<(?:svg|img)\b", card, flags=re.I))
    text = re.sub(r"<[^>]+>", "", card)
    wrapped = sum(len(line) // LINE_CHARS + 1 for line in text.splitlines() if line.strip())
    return max(blocks, wrapped) + 14 * pictures


def _whole_if_short(card: str) -> str:
    """Mark a short card so the PDF keeps it on one page."""
    if card_lines(card) > WHOLE_CARD_LINES:
        return card
    return re.sub(r'class="board-item\b', 'class="board-item whole', card, count=1)


def board_text(cards: list[str], limit: int = TITLE_TEXT) -> str:
    """The board's words, without markup, drawings or pictures."""
    text = " ".join(str(c) for c in cards)
    text = re.sub(r"<(script|style|svg|math|annotation)\b.*?</\1\s*>", " ", text, flags=re.I | re.S)
    text = re.sub(r"<(?:/?(?:p|li|tr|h[1-6]|div|br)\b)[^>]*>", "\n", text, flags=re.I)
    text = html_text.unescape(re.sub(r"<[^>]+>", " ", text))
    lines = (" ".join(line.split()) for line in text.splitlines())
    return "\n".join(line for line in lines if line)[:limit]


_TITLE_MAX_CHARS = 48
_TITLE_MAX_WORDS = 6
_TITLE_GREETING = re.compile(
    r"^(?:hi|hey|hello|yo|hiya|ok(?:ay)?|so|well|alright|"
    r"good (?:morning|evening|afternoon))\b[\s,!.:-]*",
    re.I,
)
_TITLE_POLITE = re.compile(
    r"^(?:(?:can|could|would|will) you(?: please)?|please|pls|i want you to|i need you to|"
    r"i'?d like you to|help me(?: to)?|let'?s)\b[\s,]*",
    re.I,
)
_TITLE_MENTION = re.compile(r"(?<!\S)@\S+")
_TITLE_PATH = re.compile(r"(?<!\S)(?:[A-Za-z]:)?[\w.~-]*[\\/][\w.\\/~-]+")


def _clean_title(raw: str) -> str:
    lines = [ln.strip() for ln in str(raw or "").splitlines() if ln.strip()]
    if not lines:
        return ""
    line = re.sub(r"^(?:title|name|chat name)\s*[:\-]\s*", "", lines[0], flags=re.I)
    line = re.sub(r"[*_`#>]+", "", line)
    line = re.sub(r"[\U0001F000-\U0001FAFF☀-➿️]", "", line)
    line = line.strip().strip("\"'“”‘’«»").strip().rstrip(".!。").strip()
    words = line.split()
    if not words or not any(ch.isalnum() for ch in line):
        return ""
    line = " ".join(words[:_TITLE_MAX_WORDS])
    if len(line) > _TITLE_MAX_CHARS:
        line = line[:_TITLE_MAX_CHARS].rsplit(" ", 1)[0] or line[:_TITLE_MAX_CHARS]
    line = line.strip(" ,;:-")
    return line[0].upper() + line[1:] if line else ""


def _quick_title(text: str) -> str:
    line = " ".join(str(text or "").split())
    line = _TITLE_MENTION.sub("", line)
    line = _TITLE_PATH.sub(lambda m: re.split(r"[\\/]", m.group(0).rstrip("\\/"))[-1], line)
    for _ in range(3):
        line = _TITLE_POLITE.sub("", _TITLE_GREETING.sub("", line.strip()))
    line = " ".join(line.split()).strip(" ,.;:!?-")
    if not line:
        return " ".join(str(text or "").split())[:_TITLE_MAX_CHARS] or "Board"
    if len(line) > _TITLE_MAX_CHARS:
        cut = line[:_TITLE_MAX_CHARS]
        line = cut.rsplit(" ", 1)[0] if " " in cut[_TITLE_MAX_CHARS // 2 :] else cut
        line = line.rstrip(" ,.;:-") + "…"
    return line[0].upper() + line[1:]


def heading(cards: list[str]) -> str:
    """The board's first heading (or its first words): its name when the AI can't give one."""
    for card in cards:
        found = re.search(r"<h[1-4]\b[^>]*>(.*?)</h[1-4]\s*>", str(card), flags=re.I | re.S)
        if found:
            words = board_text([found.group(1)])
            if words:
                return _clean_title(words)
    first = board_text(cards).split("\n", 1)[0]
    return _quick_title(first) if first else ""


def title_prompt(text: str, role: str = "") -> str:
    """What Abdoh's AI is asked: a name for the board's PDF."""
    parts = [
        "Name this PDF of Abdoh's board, for its file name. Reply with the name only: 2 to 6 "
        f"words, at most {_TITLE_MAX_CHARS} characters, sentence case, in the language the "
        "board is written in. Say what it is about (for example: DFA for strings ending in ab, "
        "Weekly meal plan, Photosynthesis summary). No quotes, no emoji, no final period, no "
        "date, not the word Abdoh.",
    ]
    if role:
        parts.append(f"It was made while Abdoh was acting as: {role}")
    parts.append(f"What the board says:\n{text}")
    return "\n\n".join(parts)


def role_of(title: str) -> str:
    """The page sends "Abdoh" or "Board", or "<role> board" while Abdoh acts as a role."""
    title = " ".join(str(title or "").split())
    if title.lower().endswith(" board"):
        return title[: -len(" board")].strip()
    return ""


def name(cards: list[str], title: str, ask=None) -> str:
    """The PDF's name: Abdoh's AI reads the board (and the role it was made in) and names it;
    else the board's first heading; else what the page sent."""
    role = role_of(title)
    named = ""
    if ask is not None and cards:
        try:
            named = _clean_title(ask(title_prompt(board_text(cards), role), TITLE_SECONDS))
        except Exception:
            log.debug("Naming the board's PDF failed", exc_info=True)
    if named.lower() in ("", "abdoh", "board", "abdoh board"):
        named = heading(cards)
    return named or str(title or "Board").strip() or "Board"


def page(cards: list[str], title: str, when: datetime | None = None, web: Path = WEB,
         kind: str = "Abdoh's board") -> str:  # fmt: skip
    """One printable page: a heading, then each board card as the page showed it."""
    when = when or datetime.now()
    kind = kind.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    katex = (web / "vendor" / "katex" / "katex.min.css").as_uri()
    name = title.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    body = "\n".join(_whole_if_short(_safe(card)) for card in cards)
    return (
        '<!doctype html><html><head><meta charset="utf-8">'
        '<meta http-equiv="Content-Security-Policy" '
        "content=\"default-src 'none'; style-src 'unsafe-inline' file:; "
        'img-src data: file:; font-src file:;">'
        f'<title>{name}</title><link rel="stylesheet" href="{katex}">'
        f"<style>{PRINT_CSS}</style></head><body>"
        f"<header><h1>{name}</h1><small>{kind}, {when:%d %B %Y, %H:%M}</small></header>"
        f"{body}</body></html>"
    )


def file_name(title: str, when: datetime | None = None) -> str:
    when = when or datetime.now()
    clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", title).strip(" .") or "Board"
    return f"{clean[:60].rstrip(' .')} {when:%Y-%m-%d %H-%M}.pdf"


def save(cards: list[str], title: str, folder: Path | None = None, edge: Path | None = None,
         run=None, when: datetime | None = None, kind: str = "Abdoh's board") -> Path:  # fmt: skip
    """Print the board to a PDF and return where it is. Raises BoardPdfError."""
    run = run or subprocess.run
    if not cards:
        raise BoardPdfError("The board is empty.")
    edge = edge or find_edge()
    if edge is None:
        raise BoardPdfError("Edge isn't on this computer, so Abdoh can't make the PDF itself.")
    when = when or datetime.now()
    folder = Path(folder) if folder else boards_folder()
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        log.warning("Couldn't make the folder for the board's PDF (%s): %s", folder, e)
        raise BoardPdfError("The folder for the PDF couldn't be made.") from e
    target = folder / file_name(title, when)
    _tidy_leftovers()
    started = time.monotonic()
    # Edge's helpers may still hold files in its profile for a moment: never fail on cleanup.
    with tempfile.TemporaryDirectory(prefix=TEMP_PREFIX, ignore_cleanup_errors=True) as work:
        html = Path(work) / "board.html"
        html.write_bytes(utf8(page(cards, title, when, kind=kind)))
        for attempt in range(1, TRIES + 1):
            profile = Path(work) / f"edge-profile-{attempt}"  # its own: never the user's Edge
            args = [
                str(edge), "--headless", "--disable-gpu", "--no-pdf-header-footer",
                "--no-first-run", "--disable-extensions", f"--user-data-dir={profile}",
                f"--print-to-pdf={target}", html.as_uri(),
            ]  # fmt: skip
            began = time.monotonic()
            try:
                done = run(args, capture_output=True, timeout=EDGE_SECONDS, creationflags=NO_WINDOW)
            except (OSError, subprocess.SubprocessError) as e:
                log.warning("Edge couldn't print the board (try %d): %s", attempt, e)
                done = None
            code = getattr(done, "returncode", None)
            if not finished(target):
                log.info(
                    "Edge returned after %.1fs (exit code %s) before the PDF was written: "
                    "waiting for it",
                    time.monotonic() - began,
                    code,
                )
            wait = WAIT_SECONDS if done is not None and not code else FAILED_WAIT_SECONDS
            if wait_for(target, wait):
                break
            log.warning(
                "Edge made no PDF of the board (try %d, exit code %s): %s",
                attempt,
                getattr(done, "returncode", "none"),
                _tail(getattr(done, "stderr", b"")) or "it said nothing",
            )
            if attempt < TRIES:
                time.sleep(RETRY_SECONDS)
        else:
            raise BoardPdfError("The PDF couldn't be made.")
    log.info("Saved the board as %s in %.1fs", target, time.monotonic() - started)
    return target


def finished(pdf: Path) -> bool:
    """A whole PDF is there: it ends with %%EOF (Edge writes it last)."""
    try:
        with open(pdf, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - 1024))
            return size > 0 and b"%%EOF" in f.read()
    except OSError:
        return False


def wait_for(pdf: Path, seconds: float, sleep=time.sleep, clock=time.monotonic) -> bool:
    """Wait until the PDF is finished (True), or `seconds` passed (False)."""
    end = clock() + seconds
    while True:
        if finished(pdf):
            return True
        if clock() >= end:
            return False
        sleep(POLL_SECONDS)


def _tidy_leftovers(temp: Path | None = None, now: float | None = None) -> None:
    """Edge's files from earlier PDFs that Edge still held then (Temp\\abdoh-board-*), once
    they're an hour old."""
    temp = Path(temp or tempfile.gettempdir())
    now = time.time() if now is None else now
    try:
        old = [p for p in temp.glob(TEMP_PREFIX + "*") if p.is_dir()
               and now - p.stat().st_mtime > LEFTOVER_SECONDS]  # fmt: skip
    except OSError:
        return
    for path in old:
        shutil.rmtree(path, ignore_errors=True)


def _tail(output, chars: int = 400) -> str:
    """The end of what Edge wrote to stderr, on one line (for the log)."""
    if isinstance(output, bytes):
        output = output.decode("utf-8", "replace")
    return " ".join(str(output or "").split())[-chars:]

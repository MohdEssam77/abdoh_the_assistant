"""Themes the user makes: each is a folder in <app dir>/Themes with theme.json (its colours) and
theme.css (any extra styling). The user's own AI writes them in a chat in that folder, like any
other chat; Codoh watches the files and shows each change at once, in the window and on the phone.

Only how Codoh looks changes: a theme is colours and CSS, never code. themes.js fills in every
colour a theme leaves out from its background and accent.
"""

from __future__ import annotations

import json
import logging
import re
import shutil
from pathlib import Path

from abdoh_core.files import read_text

log = logging.getLogger(__name__)

PREFIX = "custom:"  # a custom theme's id in the settings: custom:<folder name>
FOLDER = "Themes"
CSS_LIMIT = 50_000
_HEX = re.compile(r"#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})")
_SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
# the colours a theme may set (themes.js has what each one is for)
COLOURS = (
    "bg", "panel", "panel2", "border", "strong", "text", "muted", "faint",
    "accent", "accent2", "accentText", "onAccent", "code",
)  # fmt: skip
LISTS = {"brand": 2, "tokens": 3}

GUIDE = """# Codoh themes

Every folder here is one of Codoh's themes. Codoh shows a change to these files at once (in its
window and on the phone), so make a change, then ask the user how it looks.

A theme folder holds two files:

- `theme.json`: its name and colours. Only `name`, `dark`, `bg` and `accent` are needed: Codoh
  works out every colour left out from those. Colours are hex: `#rgb`, `#rrggbb` or `#rrggbbaa`.
- `theme.css`: extra CSS for anything the colours can't do (fonts, corners, shadows, a gradient
  background). Keep it under 50,000 characters. It's optional: leave it empty if the colours do it.

```json
{
  "name": "Midnight Mint",
  "dark": true,
  "bg": "#0d1514",
  "accent": "#3ee6b5",

  "panel": "#13201e", "panel2": "#192a27",
  "border": "#24403a", "strong": "#33584f",
  "text": "#e6f5f1", "muted": "#94b3ab", "faint": "#67857d",
  "accent2": "#4cc9f0", "accentText": "#7af0cd", "onAccent": "#03251b",
  "brand": ["#0f9e76", "#0e7c9a"],
  "code": "#091110",
  "tokens": ["#c3a6ff", "#a5e8a0", "#ffc08a"]
}
```

What each colour is for: `bg` the page, `panel`/`panel2` the side bar, cards and boxes on it,
`border`/`strong` lines (light and strong), `text`/`muted`/`faint` writing (main, second,
hints), `accent`/`accent2` buttons, links and what's chosen, `accentText` accent-coloured writing,
`onAccent` writing on an accent button, `brand` the logo's and the main button's gradient,
`code` code blocks' background, `tokens` the colours of code (keywords, strings, numbers).

Keep writing readable: text on `bg` and on `panel` needs strong contrast (4.5:1 or more).

`theme.css` may use the same colours as CSS variables: `--bg`, `--panel`, `--panel-2`, `--border`,
`--border-strong`, `--text`, `--muted`, `--faint`, `--accent`, `--accent-2`, `--accent-text`,
`--on-accent`. Style what's there (`body`, `.cx-side` the chats list, `.cx-composer` the message
box, `.cx-msg` messages, `.call-logo` the call, `.pc-` the phone app). Never hide or move buttons
away: a theme changes how Codoh looks, never what it does. No scripts, and nothing from the web
except fonts.

Only change the files in this folder's theme folders. Don't touch Codoh's own files.
"""


def root(app_dir: Path) -> Path:
    """The Themes folder, with the guide every AI reads first (each reads its own file name)."""
    folder = Path(app_dir) / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    for name in ("AGENTS.md", "CLAUDE.md", "GEMINI.md"):
        path = folder / name
        try:
            if not path.is_file() or path.read_text(encoding="utf-8") != GUIDE:
                path.write_text(GUIDE, encoding="utf-8")
        except OSError:
            log.debug("Codoh: couldn't write the themes guide", exc_info=True)
    return folder


def _folder(app_dir: Path, theme_id: str) -> Path | None:
    slug = str(theme_id or "").removeprefix(PREFIX)
    if not _SLUG.fullmatch(slug):
        return None
    return Path(app_dir) / FOLDER / slug


def _clean(raw: dict, slug: str, css: str) -> dict | None:
    """The theme as the page uses it, or None when it can't be one (bad JSON, no colours)."""
    if not isinstance(raw, dict):
        return None
    out: dict = {
        "id": PREFIX + slug,
        "name": str(raw.get("name") or slug.replace("-", " ").title())[:40],
        "dark": bool(raw.get("dark", True)),
        "custom": True,
    }
    for key in COLOURS:
        value = raw.get(key)
        if isinstance(value, str) and _HEX.fullmatch(value.strip()):
            out[key] = value.strip()
    for key, size in LISTS.items():
        value = raw.get(key)
        if (
            isinstance(value, list)
            and len(value) == size
            and all(isinstance(v, str) and _HEX.fullmatch(v.strip()) for v in value)
        ):
            out[key] = [v.strip() for v in value]
    if "bg" not in out or "accent" not in out:
        return None
    out["css"] = css[:CSS_LIMIT]  # set as a <style>'s textContent: it can't close it early
    return out


def load(app_dir: Path, theme_id: str) -> dict | None:
    folder = _folder(app_dir, theme_id)
    if folder is None or not folder.is_dir():
        return None
    try:
        raw = json.loads(read_text(folder / "theme.json"))
    except (OSError, ValueError):
        return None
    try:
        css = read_text(folder / "theme.css")
    except OSError:
        css = ""
    return _clean(raw, folder.name, css)


def all_themes(app_dir: Path) -> list[dict]:
    """Every custom theme that can be shown, by name. A broken one is left out until it's fixed."""
    folder = Path(app_dir) / FOLDER
    if not folder.is_dir():
        return []
    found = []
    for sub in sorted(folder.iterdir()):
        if sub.is_dir() and _SLUG.fullmatch(sub.name):
            theme = load(app_dir, sub.name)
            if theme is not None:
                found.append(theme)
    return sorted(found, key=lambda t: t["name"].lower())


def stamp(app_dir: Path) -> tuple:
    """Changes when any theme's files do: cheap enough to ask twice a second."""
    folder = Path(app_dir) / FOLDER
    if not folder.is_dir():
        return ()
    marks = []
    try:
        for sub in folder.iterdir():
            if not sub.is_dir():
                continue
            for name in ("theme.json", "theme.css"):
                try:
                    st = (sub / name).stat()
                    marks.append((sub.name, name, st.st_mtime_ns, st.st_size))
                except OSError:
                    pass
    except OSError:
        return ()
    return tuple(sorted(marks))


def _slug_for(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", str(name or "").lower()).strip("-")[:32].strip("-")
    return slug or "my-theme"


def create(app_dir: Path, name: str, start: dict | None = None) -> dict:
    """A new theme folder, started from `start`'s colours (the theme in use) so it looks right
    before the AI has changed a thing."""
    base = root(app_dir)
    name = str(name or "").strip()[:40] or "My theme"
    slug = _slug_for(name)
    n = 2
    while (base / slug).exists():
        slug = f"{_slug_for(name)[:28]}-{n}"
        n += 1
    folder = base / slug
    folder.mkdir(parents=True)
    colours = {k: v for k, v in (start or {}).items() if k in COLOURS or k in LISTS or k == "dark"}
    raw = {
        "name": name,
        "dark": bool(colours.pop("dark", True)),
        "bg": "#0f1117",
        "accent": "#818cf8",
    }
    raw.update(colours)
    (folder / "theme.json").write_text(json.dumps(raw, indent=2) + "\n", encoding="utf-8")
    (folder / "theme.css").write_text(
        "/* Extra styling for this theme (optional): see ../AGENTS.md */\n", encoding="utf-8"
    )
    theme = load(app_dir, slug)
    if theme is None:  # start had a bad colour: the defaults then
        (folder / "theme.json").write_text(
            json.dumps({"name": name, "dark": True, "bg": "#0f1117", "accent": "#818cf8"}),
            encoding="utf-8",
        )
        theme = load(app_dir, slug)
    return {"ok": True, "theme": theme, "folder": str(folder), "root": str(base)}


def delete(app_dir: Path, theme_id: str) -> dict:
    folder = _folder(app_dir, theme_id)
    if folder is None or not folder.is_dir():
        return {"ok": False, "error": "That theme is gone."}
    shutil.rmtree(folder, ignore_errors=True)
    return {"ok": True}


def is_custom(theme: str) -> bool:
    return str(theme or "").startswith(PREFIX)

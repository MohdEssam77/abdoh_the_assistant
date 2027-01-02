"""Your pages on Home: a page, or one part of it, as a card among the others there.

The cards are a place of your layout ("home.cards", abdoh/self_layout.py). One of a page is called
`page:<page>`, or `page:<page>/<part>`, and `size:<card>` among the options says how tall it is. The
window does the same in ui/web/homepages.js. Here it's done when you ask Abdoh, and a page's cards
get the words the layout finds them by."""

from __future__ import annotations

import logging
import re
from pathlib import Path

from abdoh.pages.model import PageError
from abdoh.pages.store import Pages
from abdoh_core.layout import LayoutStore

log = logging.getLogger(__name__)

PLACE = "home.cards"
SIZES = ("short", "normal", "tall", "all")
# What's said -> how: a size, "on" (as it is) or "off".
HOW = {
    "": "on", "on": "on", "yes": "on", "show": "on", "put": "on", "add": "on",
    "off": "off", "no": "off", "remove": "off", "hide": "off", "away": "off",
    "short": "short", "small": "short", "smaller": "short", "normal": "normal",
    "medium": "normal", "usual": "normal", "tall": "tall", "big": "tall", "bigger": "tall",
    "large": "tall", "all": "all", "full": "all", "whole": "all",
}  # fmt: skip
# What's said for the whole page where a part could be named.
EVERY = frozenset(("all", "everything"))  # ... with "off": its parts, too
WHOLE = EVERY | frozenset(("page", "the page", "whole", "whole page",
                           "the whole page", "entire page"))  # fmt: skip
_NAME = re.compile(r"page:(p[a-z0-9]+)(?:/([a-z0-9]+))?")


def name_of(page_id: str, block_id: str = "") -> str:
    return f"page:{page_id}" + (f"/{block_id}" if block_id else "")


def read(name: str) -> tuple[str, str] | None:
    """(page, part or "") of a card's name; None: one of Abdoh's own cards."""
    found = _NAME.fullmatch(name)
    return (found[1], found[2] or "") if found else None


def put(app_dir: Path, page: dict, block: dict | None, how: str) -> None:
    """A page (or one part of it) on Home, as tall as you like, or off it again. Only parts of it
    are there: taking the page off means those. "all off": the page and its parts."""
    if page.get("put_away") and "off" not in how:
        raise PageError(f"{page['title']} is put away. Take it back in My pages first.")
    card = name_of(page["id"], block["id"] if block else "")

    def change(value: dict) -> dict:
        zones, options = dict(value.get("zones") or {}), dict(value.get("options") or {})
        shown = list(zones.get("shown") or [])
        if "off" in how:
            gone = [n for n in shown if n == card]
            if how == "all off" or (not gone and not block):
                gone += [n for n in shown if n.startswith(f"{card}/")]
            if not gone:
                raise PageError(f"{(block or {}).get('title') or page['title']} isn't on Home.")
            shown = [n for n in shown if n not in gone]
            for name in gone:
                options.pop(f"size:{name}", None)
        elif card not in shown:
            shown.append(card)
        if how == "normal":
            options.pop(f"size:{card}", None)
        elif how in SIZES:
            options[f"size:{card}"] = how
        zones["shown"] = shown
        zones["away"] = [n for n in zones.get("away") or [] if n not in shown]
        return {**value, "zones": zones, "options": options}

    LayoutStore.of(app_dir).change(PLACE, change)


def shown(app_dir: Path) -> dict[str, list[str]]:
    """What's on Home of your pages: {page: [its parts, "" for the whole page]}."""
    found: dict[str, list[str]] = {}
    for name in (LayoutStore.of(app_dir).place(PLACE).get("zones") or {}).get("shown") or []:
        if which := read(name):
            found.setdefault(which[0], []).append(which[1])
    return found


def cards(app_dir: Path, pages: Pages | None) -> list[tuple[str, str]]:
    """(card, what it's called) for each of your pages, and for the parts that are on Home. `pages`:
    None when the AI may not read them. What's on Home is always among them, if only by its card's
    name: the layout forgets what it doesn't know."""
    try:
        there = pages.all() if pages is not None else []
    except OSError:
        log.warning("The pages couldn't be read", exc_info=True)
        there = []
    found = {name_of(p["id"]): p["title"] for p in there if not p.get("put_away")}
    by_id = {p["id"]: p for p in there}
    for name in (LayoutStore.of(app_dir).place(PLACE).get("zones") or {}).get("shown") or []:
        which = read(name)
        if which is None or name in found:
            continue
        page = by_id.get(which[0])
        blocks = page["blocks"] if page else ()
        part = next((b for b in blocks if b["id"] == which[1]), None)
        # of a deleted page too: it's on Home again when the page is brought back
        found[name] = (part or {}).get("title") or (page["title"] if page else name)
    return list(found.items())

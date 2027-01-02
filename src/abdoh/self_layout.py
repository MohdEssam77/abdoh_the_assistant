"""Abdoh's own window arranged by voice (ABDOH_EPIC_26.md, story 341): the places there are and
what's in them. Claude writes `ACTION layout: move | sidebar | Modes | before Browser`;
abdoh_core/layout_words.py does it. A test checks that these are the ones the pages have.
"""

import logging
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from abdoh import looks
from abdoh_core.layout import LayoutStore
from abdoh_core.layout_words import AskFirstError, LayoutError, LayoutWords, Place

log = logging.getLogger(__name__)

PAGES = (
    ("home", "Home"),
    ("pages", "My pages"),
    ("browser", "Browser"),
    ("connectors", "Connectors"),
    ("modes", "Modes"),
    ("lamps", "Lamps"),
    ("roles", "Act as"),
    ("memory", "Memory"),
    ("commands", "Commands"),
    ("permissions", "Permissions"),
    ("settings", "Settings"),
    ("catalog", "Catalog"),
)
CARDS = (
    ("ai", "AI"),
    ("general", "General"),
    ("voice", "Voice"),
    ("mic", "Microphone"),
    ("wake", "Wake word and hotkey"),
    ("conversation", "Conversation"),
    ("speech", "Speech recognition"),
    ("shortcuts", "Shortcuts"),
    ("lamps", "Lamps"),
    ("codoh", "Codoh (Coding App)"),
    ("mail", "Email and calendar"),
    ("phone", "Phone"),
    ("advanced", "Advanced"),
)
HOME_CARDS = (
    ("clock", "Clock"),
    ("timers", "Timers and reminders"),
    ("music", "Music and volume"),
    ("lamps", "Lamps"),
    ("modes", "Modes"),
    ("commands", "Your commands"),
    ("wakeup", "Wake-up call"),
    ("pages", "Your pages"),
    ("note", "Note"),
)
PLACES = (
    Place("sidebar", "the sidebar", PAGES, fixed=frozenset({"home", "settings"}),
          options={"start": (("last", "The last page"), *PAGES)},
          words=("pages", "menu"), renames=True),
    Place("home.top", "Home's top row", (("control", "Control"), ("browser", "Browser"),
          ("wakeup", "Wake-up calls"), ("wake", "Wake word"),
          ("voice", "Voice replies")), words=("home", "top row"),
          renames=("control", "browser", "wake", "voice")),
    Place("home.box", "the message box on Home", (("attach", "Files"),
          ("hint", "The line below")), words=("message box", "box")),
    Place("msg.you", "your messages' buttons", (("copy", "Copy"), ("again", "Ask again"),
          ("edit", "Edit"), ("command", "Make this a command")),
          words=("your messages", "my messages")),
    Place("msg.abdoh", "the buttons on my answers", (("copy", "Copy"), ("say", "Say it again")),
          words=("abdoh's messages", "answers")),
    Place("home.cards", "the cards on Home", HOME_CARDS, menu="away",
          zones={"shown": (), "away": tuple(name for name, _ in HOME_CARDS)},
          options={"side": (("beside", "Beside the conversation"), ("above", "Above it")),
                   "width": (("normal", "Normal"), ("wide", "Wide"))},
          words=("home cards", "cards on home"), renames=True),
    Place("settings", "Settings", CARDS, words=("settings cards", "cards"), renames=True),
    Place("pages", "My pages", (("ask", "What should this page be?"),
          ("today", "Due on your pages"), ("cards", "Your pages")),
          fixed=frozenset({"cards"}), words=("my pages page",), renames=True),
    Place("browser", "the Browser page",
          (("sites", "Your sites"), ("routines", "Routines and deadlines")),
          renames=True),
    Place("connectors", "the Connectors page",
          (("chat", "Chat apps"), ("connected", "Connected"), ("add", "Add a connector"),
           ("builtin", "Built in"), ("claude", "From your Claude account")),
          renames=True),
    Place("permissions", "the Permissions page",
          (("act", "What your AI may do"), ("see", "What your AI may see and use"),
           ("computer", "Your computer"), ("connectors", "Connectors"),
           ("instructions", "Your instructions for Abdoh")), hide=False, renames=True),
    Place("modes", "the Modes page", (("modes", "Your modes"), ("screens", "Your screens")),
          fixed=frozenset({"modes"}), renames=True),
    Place(looks.PLACE, "the look", (), hide=False,
          options={"colours": tuple((name, look[0]) for name, look in looks.LOOKS.items()),
                   "corners": looks.CORNERS, "text": looks.TEXT},
          own_colour="colours", steps=("corners", "text"),
          usual={"corners": "soft", "text": "normal"},
          words=("look", "looks", "colours", "colors", "appearance")),
    Place("memory", "the Memory page",
          (("facts", "What Abdoh remembers"), ("conversations", "Conversations")), hide=False,
          renames=True),
)  # fmt: skip
# Your own lists: which can be hidden depends on the page.
LISTS = {
    "list.modes": ("your modes", False),
    "list.commands": ("your commands", False),
    "list.roles": ("your roles", False),
    "list.lamps": ("your lamps", False),
}
HOME_PAGES = "home.pages"  # your own pages, that can be cards on Home too
RESET_ALL = (
    "That puts every page, card and list back to the usual order, with nothing hidden. Do it?"
)


def places(lists: dict[str, Callable[[], list[tuple[str, str]]]] | None = None) -> list[Place]:

    def listed(name: str, title: str) -> tuple[tuple[str, str], ...]:
        try:
            return tuple((lists or {})[name]()) if name in (lists or {}) else ()
        except Exception:
            log.exception("Couldn't list %s", title)
            return ()

    yours = listed(HOME_PAGES, "your pages")
    found = [_with_yours(p, yours) if p.id == "home.cards" else p for p in PLACES]
    for name, (title, hide) in LISTS.items():
        items = listed(name, title)
        found.append(Place(name, title, tuple(items), hide=hide, new_last=True))
    return found


def _with_yours(place: Place, yours: tuple[tuple[str, str], ...]) -> Place:
    """The cards on Home with your own pages among them: away until you put one there."""
    away = (*place.zones["away"], *(name for name, _ in yours))
    return replace(place, items=(*place.items, *yours), zones={**place.zones, "away": away})


class SelfLayout:
    """`do(line)`: (done, what to say). `ask_first(on_yes)`: Abdoh asks before that."""

    def __init__(
        self,
        app_dir: Path,
        lists: dict[str, Callable[[], list[tuple[str, str]]]] | None = None,
        ask_first: Callable[[Callable[[], str]], None] = lambda on_yes: None,
    ) -> None:
        self.words = LayoutWords(LayoutStore.of(app_dir), lambda: places(lists))
        self.ask_first = ask_first

    def do(self, line: str) -> tuple[bool, str]:
        try:
            said = self.words.do(line)
        except LayoutError as e:
            log.info("Couldn't arrange %r: %s", line, e)
            return False, str(e)
        except AskFirstError:
            self.ask_first(self.words.reset_all)
            return False, RESET_ALL
        log.info("Arranged: %s", line)
        return True, said


def for_claude() -> str:
    """The places, for Claude's instructions."""
    return LayoutWords(LayoutStore(Path()), places).for_ai()

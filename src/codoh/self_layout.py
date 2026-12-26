"""Codoh's window arranged by voice, on a call or through Abdoh, and by a plain wish in Settings ->
Customize (ABDOH_EPIC_26.md, story 344): "hide the Run button". The same places and names as
ui/web/customize.js (scripts/check_arranging.py compares them); abdoh_core/layout_words.py does it.
"""

import re

from abdoh_core.layout import LayoutStore
from abdoh_core.layout_words import AskFirstError, LayoutError, LayoutWords, Place
from abdoh_core.webview_util import ZOOMS

PLACES = (
    Place("head", "the chat header", (("files", "Files"), ("terminal", "Terminal"),
          ("run", "Run"), ("branch", "Branch"), ("changes", "Changed files")),
          words=("header", "top bar", "chips"), renames=("files", "terminal", "run")),
    Place("panel", "the right panel", (("files", "Files"), ("preview", "Preview"),
          ("changes", "Changes"), ("history", "History")), least=1, words=("panel", "tabs"),
          renames=True),
    Place("box", "the message box", (("model", "Model"), ("access", "Access"),
          ("where", "Where it runs"), ("effort", "Effort"), ("attach", "Attach files"),
          ("context", "Context"), ("call", "Voice call"), ("mic", "Voice input"),
          ("usage", "Usage"), ("spending", "Spending"), ("compact", "Compact now"),
          ("skills", "Skills"), ("commands", "Commands"), ("afresh", "Start afresh")),
          zones={"left": ("model", "access", "where", "effort", "attach"),
                 "right": ("context", "call", "mic"),
                 "menu": ("usage", "spending", "compact", "skills", "commands", "afresh")},
          menu="menu", words=("bar", "message bar", "this bar")),
    Place("app", "the Codoh menu", (("phone", "Phone app"), ("abdoh", "Abdoh"),
          ("alerts", "Spoken alerts"), ("spending", "Spending"), ("themes", "Themes"),
          ("customize", "Customize the window"), ("settings", "Settings")),
          fixed=frozenset({"customize", "settings"}), words=("menu", "app menu"),
          renames=("phone", "abdoh", "spending", "themes", "customize", "settings")),
    Place("settings", "the Settings tabs", (("ai", "AI & Orchestrator"),
          ("voice", "Voice & Dictation"), ("phone", "Phone App"), ("computers", "Computers"),
          ("themes", "Themes"), ("customize", "Customize"),
          ("shortcuts", "Shortcuts"), ("general", "General"),
          ("abdoh", "Abdoh")), hide=False, renames=True),
    Place("look", "the look", (), hide=False,
          options={"text": tuple((str(z), f"{z} %") for z in ZOOMS)}, steps=("text",),
          usual={"text": "100"}, words=("window", "text", "text size", "font", "zoom")),
)  # fmt: skip
ASK = "That puts the whole window back to the usual. Ask the user, then: layout | reset | everything | yes"  # noqa: E501
# "Hide the Run chip" needs no AI: what the button is called says where it is.
WISH = re.compile(
    r"(?:please |can you |could you )*(?P<how>hide|remove|show|bring back)(?: me)?(?: the| my)? "
    r"(?P<what>[\w &]+?)(?: (?P<kind>chip|button|tab|pill|icon))?(?: again)?(?: please)?[.!?]?",
    re.I,
)
KINDS = {"chip": ("head",), "tab": ("panel",), "pill": ("box",), "button": ("head", "box"),
         "icon": ("head", "box")}  # fmt: skip


def words(layout: LayoutStore) -> LayoutWords:
    return LayoutWords(layout, lambda: list(PLACES))


def for_ai() -> str:
    """The places in one line each, for a call's and Abdoh's AI."""
    return LayoutWords(LayoutStore(""), lambda: list(PLACES)).for_ai()


def do(layout: LayoutStore, line: str) -> tuple[bool, str]:
    """`move | head | Run | first`: (done, what to say)."""
    parts = [p.strip().lower() for p in line.split("|")]
    if parts[0] == "reset" and parts[-1] == "yes":
        return True, words(layout).reset_all()
    try:
        return True, words(layout).do(line)
    except LayoutError as e:
        return False, str(e)
    except AskFirstError:
        return False, ASK


def wish(layout: LayoutStore, text: str) -> str:
    """A plain wish done at once ("Hide the Run chip"): what was done, or "" when it's for the
    user's AI (more than hiding one known button)."""
    found = WISH.fullmatch(" ".join(str(text or "").split()))
    if found is None:
        return ""
    how = "hide" if found["how"].lower() in ("hide", "remove") else "show"
    kinds = KINDS.get((found["kind"] or "").lower(), ("head", "box", "panel"))
    named = found["what"].strip().casefold()
    for place in PLACES:
        if place.id not in kinds:
            continue
        name = next((n for n, label in place.items if named in (n, label.casefold())), None)
        if name is None:
            continue
        done, said = do(layout, f"{how} | {place.id} | {name}")
        if not done:
            return said
        what = place.label(name)
        return f"{what} is {'hidden' if how == 'hide' else 'back'} in {place.title}."
    return ""

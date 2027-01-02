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
          ("changes", "Changes"), ("history", "History"), ("side", "Side")), least=1,
          words=("panel", "tabs"), renames=True),
    Place("box", "the message box", (("model", "Model"), ("access", "Access"),
          ("where", "Where it runs"), ("effort", "Effort"), ("attach", "Attach files"),
          ("route", "Where a message goes while it works"), ("agents", "Agent map"),
          ("context", "Context"), ("improve", "Improve the prompt"),
          ("call", "Voice call"), ("mic", "Voice input"),
          ("usage", "Usage"), ("spending", "Spending"), ("compact", "Compact now"),
          ("skills", "Skills"), ("commands", "Commands"), ("afresh", "Start afresh")),
          zones={"left": ("model", "access", "where", "effort", "attach"),
                 "right": ("route", "agents", "context", "improve", "call", "mic"),
                 "menu": ("usage", "spending", "compact", "skills", "commands", "afresh")},
          menu="menu", words=("bar", "message bar", "this bar")),
    Place("mine", "your messages' buttons", (("edit", "Edit from here"),
          ("fork", "Fork from here"), ("prompt", "Save as a prompt"), ("copy", "Copy")),
          words=("your messages", "my messages", "my message", "messages")),
    Place("answer", "the answers' buttons", (("reply", "Reply"),
          ("here", "Reply here"), ("react", "React"), ("fork", "Fork from here"),
          ("copy", "Copy")), words=("answers", "an answer", "the agent's messages")),
    Place("reply_box", "the Reply here box", (("do", "Do this"),
          ("move", "Move to the chat"), ("copy", "Copy"), ("delete", "Delete")),
          words=("reply here", "side box", "reply box")),
    Place("done", "the end of a reply", (("time", "How long it took"),
          ("files", "Changed files"), ("fork", "Fork from here")),
          words=("reply end", "end of a reply")),
    Place("said", "an answer's top", (("picture", "Picture"), ("name", "Name")),
          words=("answer", "agent's name", "agent's picture")),
    Place("chats", "the chat list", (("logo", "Logo"), ("time", "Time"), ("draft", "Draft"),
          ("new", "New chat in a project"), ("needs", "What needs you"),
          ("arrange", "Pin and reorder projects"), ("line", "Your coding assistant"),
          ("search", "Search chats"), ("stored", "Archived"), ("open", "Open a folder")),
          words=("list", "a chat in the list")),
    Place("top", "the chat's top bar", (("folder", "Folder"), ("find", "Find in this chat"),
          ("ideas", "Ideas in a new chat"))),
    Place("scm", "the Changes tab", (("repos", "Repositories"), ("fetch", "Fetch"),
          ("ai", "Write the message with AI")), words=("changes tab", "git")),
    Place("app", "the Codoh menu", (("phone", "Phone app"), ("abdoh", "Abdoh"),
          ("alerts", "Spoken alerts"), ("tools", "Tools"), ("spending", "Spending"),
          ("themes", "Themes"), ("customize", "Customize the window"), ("settings", "Settings")),
          fixed=frozenset({"customize", "settings"}), words=("menu", "app menu"),
          renames=("phone", "abdoh", "tools", "spending", "themes", "customize", "settings")),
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
KINDS = {"chip": ("head", "top"), "tab": ("panel",), "pill": ("box",),
         "button": ("head", "box", "top"), "icon": ("head", "box")}  # fmt: skip
ON_MESSAGES = ("mine", "answer", "done")  # "the fork button" is the one on all of them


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
    return _on_messages(layout, how, named) if "head" in kinds else ""


def _on_messages(layout: LayoutStore, how: str, named: str) -> str:
    """`wish` for a button on the messages, which may be called by its first word."""
    there = [(p, n, label) for p in PLACES if p.id in ON_MESSAGES for n, label in p.items
             if named == label.casefold() or named == n
             or label.casefold().startswith(f"{named} ")]  # fmt: skip
    if len({name for _, name, _ in there}) != 1:
        return ""
    tried = [(do(layout, f"{how} | {p.id} | {name}"), p) for p, name, _ in there]
    where = [p.title.removesuffix("' buttons") for (done, _), p in tried if done]
    if not where:
        return tried[0][0][1]
    what = there[0][2]
    where = " and ".join(", ".join(where).rsplit(", ", 1))
    return f"{what} is {'hidden' if how == 'hide' else 'back'} on {where}."

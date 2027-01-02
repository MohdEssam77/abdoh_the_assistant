"""Turn Claude's streamed text into sentences to speak, running ACTION lines as they arrive.

Claude writes actions on their own lines before its spoken answer, e.g.

    ACTION open_url: https://www.python.org
    Opening the Python website.

Action lines run as soon as they are complete; everything else is cleaned of markdown and
yielded sentence by sentence, so Abdoh can start talking before the reply is finished.
"""

import logging
import re
from collections.abc import Callable, Iterable, Iterator

from abdoh import lights as _lights

log = logging.getLogger(__name__)

# The WiZ scenes, by name (abdoh/lights.py), for the lamp action's help.
_SCENES = ", ".join(n for n in _lights.SCENES if n not in _lights.WHITE_FIRST)
# What Claude is allowed to do, with the help text shown to it in the system prompt.
ACTION_HELP: dict[str, str] = {
    "open_url": "ACTION open_url: <url>   (in the user's own browser: a website, or a "
    "search such as https://www.google.com/search?q=weather+tomorrow)",
    "play_youtube": "ACTION play_youtube: <what to play>   (starts the top YouTube video for "
    "that search, e.g. lofi hip hop radio)",
    "open_app": "ACTION open_app: <app name>   (an installed program, e.g. Spotify; if it's "
    "already open, Abdoh asks the user what to do with it. When they clearly want another "
    "window of it: ACTION open_app: <app name> | new)",
    "media": "ACTION media: <play_pause, next, previous, volume_up, volume_down or mute>",
    "timer": "ACTION timer: <duration>   (e.g. 10 minutes; Abdoh announces when it's done), or "
    "ACTION timer: add <duration>   (the running one goes on for longer; of several, the one "
    "that ends first, or say which: add 5 minutes to 1 hour), or "
    "ACTION timer: cancel <its duration, or all>   (when the user talks about timers or "
    "reminders, their message says which are set and how long each has left)",
    "volume": "ACTION volume: <0 to 100>   (sets the speakers to exactly that volume)",
    "brightness": "ACTION brightness: <0 to 100>   (the laptop screen's brightness)",
    "app_volume": "ACTION app_volume: <app> | <0 to 100>   (one app's volume in the Windows "
    "volume mixer, e.g. browser | 30 or Spotify | 0; browser means every web browser. Use it "
    "when they want one app quieter or louder rather than everything)",
    "remind": "ACTION remind: <when> | <what>   (when: a length from now (20 minutes, 2 hours) "
    "or a day and time as YYYY-MM-DD HH:MM in 24 hours, e.g. 2026-12-17 10:00, any day ahead; "
    "what: the reminder in a few words, e.g. call your mother. Abdoh says it aloud then, and "
    "the user's phone gets it as a notification too when it's paired), or "
    "ACTION remind: cancel | <its words, or all>",
    "note": "ACTION note: <text>   (adds a line to the user's notes)",
    "mode": "ACTION mode: <one of the user's modes, or normal>   (switches that mode on; normal "
    "puts back everything a mode changed)",
    "displays": "ACTION displays: <all | only 2 | 1 off | 3 on>   (turns the user's screens on "
    "and off, by number or name; at least one stays on)",
    "audio_output": "ACTION audio_output: <speakers>   (sends the sound to other speakers: "
    "headphones, speakers, or a name)",
    "dark_mode": "ACTION dark_mode: <on | off>   (Windows' dark theme)",
    "lamp": "ACTION lamp: <a lamp's name, or all> | <how>   (the user's smart lamps. How: on, "
    "off, a brightness (40%), a white (warm white, cool white, 3000k), a colour (red, amber, "
    "sky blue, lavender, hot pink... or #rrggbb), or a WiZ scene: " + _SCENES + "; slow or "
    "fast for the moving ones. Combine them: party fast 80%. One line per lamp gives each its "
    "own, like a two-tone look; a white-only lamp turns a colour into the nearest white. When "
    "the user asks about the lamps, their message says how each one is right now)",
    "window": "ACTION window: <app> to <screen> [maximized, left, right or keep]   (moves an "
    "open app's window to one of the user's screens, by number or name, e.g. WhatsApp to 1 "
    "maximized or Chrome to the laptop left; this to <screen> moves the window in front; "
    "<app> to current keeps it on its screen; Abdoh's own window, the one with the board, is "
    "Abdoh: Abdoh to current maximized), or "
    "ACTION window: <minimize, maximize, restore, desktop or switch>   (the window in front, "
    "usually the app the user is working in, not Abdoh's), or "
    "ACTION window: <minimize, maximize, restore, hide or close> <app>   (an open app's window "
    "by name; Abdoh is your own window: close Abdoh or hide Abdoh puts it in the tray, and "
    "open_app: Abdoh brings it back. close <app> asks that app to close, the way its X "
    "does, so it still offers to save. If the window is still there afterwards, say so and "
    "click its X in the top right corner with the computer-control actions)",
    "power": "ACTION power: <lock or screens_off>   (locks the computer, or turns the screens "
    "off until the mouse moves. Sleep, shut down and restart aren't actions: Abdoh does them "
    "when the user says so to it directly, e.g. shut down the computer, and asks first)",
}

# Not one of the user's switchable actions: Claude asks to see the screen (claude.allow_screen).
LOOK = "look"
# Claude asks what was said in an earlier conversation (abdoh/recall.py), while they're kept.
RECALL = "recall"
# Claude watches the screen while the user does something (abdoh/watch.py), or stops (off).
WATCH = "watch"
# Drawing on the user's screen after seeing it (abdoh/overlay, ABDOH_EPIC_20.md story 267).
DRAW = "draw"
# Using the mouse and keyboard on the screen it saw (abdoh/control, ABDOH_EPIC_21.md).
CONTROL = "do"
# Turning live hands-free Control Mode on or off (ACTION control: on | off).
CONTROL_MODE = "control"
# Claude reads Abdoh's own log to explain what happened (abdoh/logs.py; claude.allow_logs).
LOGS = "logs"
# Said after a reply, but meant for someone else in the room: Claude stays quiet.
IGNORE = "ignore"
# The board only grows: an empty one before writing about something else (router.BOARD_NOTE).
BOARD = "board"
# Yes or no to the question Abdoh just asked (a mode that needs screens that aren't there).
ANSWER = "answer"
# Your answer to a question Abdoh asked first (deleting an event, sending mail) wasn't a plain
# yes or no: the AI can have it asked once more, never answer it itself (story 211).
ASK_AGAIN = "ask_again"
# Start a role ("act as my German teacher"), or end it (off). Not one of the switchable actions.
ROLE = "role"
# While a role is on: save the board as a PDF ("save the board").
BOARD_PDF = "board_pdf"
# Codoh, the coding page, by voice: a chat in a folder, a message for it, an answer
# (abdoh/codoh/voice.py).
CODOH = "codoh"
# Claude asks what Codoh is doing (its recent chats: state, to-do list, conversation), whatever
# the window shows (abdoh/codoh/report.py).
CODOH_STATE = "codoh_state"
# An AI without tools has its account's agent do a task (abdoh/claude/work.py), and answers
# with what it found.
WORK = "work"
# Long work goes on in the background while Abdoh listens (abdoh/jobs.py, story 187): the AI
# asks for it (ACTION background: <the work>), or stops it (ACTION background: stop | <which>).
BACKGROUND = "background"
# Things Abdoh keeps an eye on (abdoh/watching.py, story 191): checked every so often, and the
# user is told once when the answer turns to yes (ACTION watch_for: <what> | <how often>).
WATCH_FOR = "watch_for"
# Abdoh's own private browser (abdoh/browser/, Epic 16): open interactively or run a task.
BROWSER = "browser"
# Stateful recurring routines (abdoh/routines.py, Epic 16): add, list, pause, resume, stop, run.
ROUTINE = "routine"
# An app Abdoh was asked to open was already open, so it asked first (story 193): the AI says
# what to do with it, only in the reply to that question.
ALREADY_OPEN = "already_open"
# Gmail and Google Calendar (abdoh/google): look things up (the AI is asked again with what
# was found, up to 3 times), or change them (sending, trashing, invitations ask first).
MAIL, CALENDAR = "mail", "calendar"
# Google Contacts: a name's email address, for any AI (also one with its own mail connector).
CONTACTS = "contacts"
# Abdoh's connectors (abdoh/connectors.py, story 297): a tool of a connected service, for any
# AI (a read is a look-up; a change follows the connector's permission), and managing them.
CONNECTOR, CONNECTORS = "connector", "connectors"
# WhatsApp and Telegram (abdoh/chat_apps, ABDOH_EPIC_25.md stories 319-324): list and read are
# look-ups; send follows the app's permission; away replies ask first.
CHAT = "chat"
# Find my phone (abdoh/phone/find.py): ring it, or where it was last.
FIND_PHONE = "phone"
# While a role is on: keep listening without the wake word (on), or only after it (off).
LISTEN = "listen"
# Memory (abdoh/memory.py), while it's on: a fact about the user, a lesson (what works on this
# computer), or forgetting one.
REMEMBER, LESSON, FORGET = "remember", "lesson", "forget"
MEMORY_ACTIONS = (REMEMBER, LESSON, FORGET)
# Abdoh changes its own commands, modes and roles (abdoh/self_edit.py, claude.allow_self_edit).
SAVE_ITEM, DELETE_ITEM, UNDO_CHANGE = "save_item", "delete_item", "undo_change"
# ... and its own settings (abdoh/self_settings.py): more trust only after your yes.
SETTING = "setting"
# ... and how its window is arranged (abdoh/self_layout.py).
LAYOUT = "layout"
# ... and its keyboard shortcuts (abdoh/shortcuts.py).
SHORTCUT = "shortcut"
# ... and what starts by itself (abdoh/starts.py).
START = "start"
# A wake-up call: Abdoh calls again and again until the user answers (abdoh/wakeup_calls.py).
WAKE_UP = "wake_up"
# ... and your pages (abdoh/pages): a line for each change, and a whole one between [page: title]
# and [/page]. PAGE_LOOK: the AI asks to be told what's on one, or how one is written.
PAGE, PAGE_LOOK = "page", "page_look"
SELF_EDIT_ACTIONS = (SAVE_ITEM, DELETE_ITEM, UNDO_CHANGE)
# "Remember that" after Claude did something: those steps become one of the user's commands.
SAVE_STEPS = "save_steps"
# Only for requests from the phone (ABDOH_EPIC_11.md): a picture of the screen goes to it.
SHOW_SCREEN = "show_screen"
# ... and a file from the computer goes to it (abdoh/phone/files.py checks it).
SEND_FILE = "send_file"
# The latest picture made by AI, copied to the desktop, Downloads or Pictures (any AI: the ones
# without file tools too).
SAVE_PICTURE = "save_picture"

_ACTION = re.compile(r"^ACTION\s+([A-Za-z_]+)\s*:\s*(.+)$")
# What a role shows instead of saying (code, equations, steps): between these, never spoken.
BOARD_START, BOARD_END = "[board]", "[/board]"
# A page of yours the AI writes: shown while it comes, never spoken.
_PAGE_START = re.compile(r"^\s*[`*]*\[page:\s*([^\]]+?)\s*\][`*]*\s*$", re.I)
_PAGE_END = re.compile(r"^\s*[`*]*\[/page\][`*]*\s*", re.I)
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_URL = re.compile(r"https?://\S+")


def clean_for_speech(text: str) -> str:
    """Remove markdown (and links) that would sound odd when read aloud."""
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"^\s*(#+|[-*•]|\d+\.)\s+", "", text, flags=re.M)
    text = _URL.sub("the link", text)
    text = re.sub(r"[*_`#]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _maybe_action(buffer: str) -> bool:
    """Could this unfinished line still turn out to be an ACTION line?"""
    start = buffer.lstrip()
    return start.startswith("ACTION") or "ACTION".startswith(start)


def speakable(
    chunks: Iterable[str],
    on_action: Callable[[str, str], None],
    allowed: Iterable[str] = tuple(ACTION_HELP),
    on_board: Callable[[str], None] | None = None,
    on_refused: Callable[[str, str], None] | None = None,
    on_page: Callable[[str, str, bool], None] | None = None,
) -> Iterator[str]:
    """Yield sentences to speak from streamed text; call on_action(kind, arg) for action lines.

    What's between [board] and [/board] is shown, never spoken: on_board(text) gets this reply's
    board so far each time a line is added, so it fills in live. The text is read only as fast
    as the sentences before it are spoken, so a part written just before Claude talks about it
    shows up just as Abdoh starts saying it. All the parts of one reply make one board.

    A page the AI writes ([page: title] ... [/page]) goes to on_page(title, text so far, whole)."""
    allowed = set(allowed)
    board: list[str] | None = None  # the open part's lines, while on the board
    parts: list[str] = []  # this reply's finished parts
    shown = ""  # what on_board was last given
    page: list[str] | None = None  # the lines of the page that's being written
    title = ""
    buffer = ""

    def end_page() -> None:
        nonlocal page
        text, page = "\n".join(page or []), None
        if on_page is not None:
            on_page(title, text, True)
        else:
            log.info("The AI wrote a page, but there are none here: not kept")

    def show() -> None:
        nonlocal shown
        current = "\n".join(board or []).strip("\n")
        text = "\n".join(p for p in (*parts, current) if p.strip())  # one board, written on
        if text == shown:
            return
        if on_board is None:
            if not shown:
                log.info("Claude wrote for the board, but there's no board here: not spoken")
        else:
            on_board(text)
        shown = text

    def close() -> None:
        nonlocal board
        part = "\n".join(board or []).strip("\n")
        board = None
        if part.strip():
            parts.append(part)
            log.info("On the board: %d lines", part.count("\n") + 1)
        show()

    def out(line: str) -> Iterator[str]:
        nonlocal board, page, title
        if page is not None:
            over = _PAGE_END.match(line)
            if over:
                end_page()
                yield from out(line[over.end() :])
                return
            page.append(line)
            if on_page is not None:
                on_page(title, "\n".join(page), False)
            return
        if board is None and (begins := _PAGE_START.match(line)):
            title, page = begins[1], []
            return
        if board is None:
            at = line.lower().find(BOARD_START)
            if at < 0:
                yield from _line(line, on_action, allowed, on_refused)
                return
            yield from _line(line[:at], on_action, allowed, on_refused)  # words first
            board, line = [], line[at + len(BOARD_START) :]
        end = line.lower().find(BOARD_END)
        if end < 0:
            board.append(line)
            show()
            return
        board.append(line[:end])
        close()
        yield from out(line[end + len(BOARD_END) :])  # words after it are spoken

    for chunk in chunks:
        buffer += chunk
        while "\n" in buffer:
            line, buffer = buffer.split("\n", 1)
            yield from out(line)
        # Speak finished sentences of an unfinished line, unless it may still become an action
        # line or a board marker ("[" is rare in speech: wait for the whole line).
        if (
            buffer
            and board is None
            and page is None
            and "[" not in buffer
            and not _maybe_action(buffer)
        ):
            *done, buffer = _SENTENCE_END.split(buffer)
            for sentence in done:
                yield from _speech(sentence)
    if buffer.strip():
        yield from out(buffer)
    if page is not None:
        end_page()  # never closed: still a page
    if board is not None:
        close()  # never closed: still shown, never spoken


def _line(line: str, on_action, allowed: set[str], on_refused=None) -> Iterator[str]:
    line = _unwrapped(line)
    match = _ACTION.match(line.strip())
    if match:
        kind, arg = match.group(1).lower(), match.group(2).strip()
        if kind in allowed:
            log.info("Claude action %s: %s", kind, arg)
            on_action(kind, arg)
        else:
            log.warning("Ignoring action Claude isn't allowed to use: %s: %s", kind, arg)
            if on_refused is not None:
                on_refused(kind, arg)  # never a silent nothing: the router can say so
        return
    if line.strip().startswith("ACTION "):  # cut off or malformed: never read out
        log.warning("An ACTION line that isn't whole, not said: %s", line.strip()[:120])
        return
    for sentence in _SENTENCE_END.split(line):
        yield from _speech(sentence)


def _unwrapped(line: str) -> str:
    """An ACTION line some models wrap in markdown (`ACTION …`, **ACTION mail**: …, - ACTION …)."""
    bare = re.sub(r"^\s*(?:[-*•>]\s+)?[`*]*", "", line)
    if not bare.startswith("ACTION "):
        return line
    return re.sub(r"[`*]+(\s*:)", r"\1", bare).rstrip("`* ")


def _speech(text: str) -> Iterator[str]:
    cleaned = clean_for_speech(text)
    if cleaned:
        yield cleaned

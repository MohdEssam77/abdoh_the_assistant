"""Codoh's shortcuts by name (ABDOH_EPIC_27.md): what they do is in the page's table (Keys.add).
scripts/check_easier.py compares the two."""

from pathlib import Path

from abdoh_core.shortcuts import Shortcut, ShortcutBook

CHAT, FILES = "The open chat", "Files"
SHORTCUTS = (
    Shortcut("palette", "Codoh", "Search everything", ("ctrl+k",), words=("search", "palette")),
    Shortcut("new", "Codoh", "New chat in this project", ("ctrl+n",)),
    Shortcut("next", "Codoh", "The next chat that needs you", ("ctrl+j",), words=("waits",)),
    Shortcut("beside", "Codoh", "Close the chat beside, or open it again", ("ctrl+\\",)),
    Shortcut("side", "Codoh", "Show or hide the chats", ("ctrl+b",), words=("sidebar", "chats")),
    Shortcut("panel", "Codoh", "Show or hide the side panel", ("ctrl+alt+b",)),
    Shortcut("terminal", "Codoh", "Show or hide the terminal", ("ctrl+`",)),
    Shortcut("settings", "Codoh", "Settings", ("ctrl+,",)),
    Shortcut("shortcuts", "Codoh", "All shortcuts", ("ctrl+/",)),
    Shortcut("text.bigger", "Codoh", "Bigger text", ("ctrl++", "ctrl+=")),
    Shortcut("text.smaller", "Codoh", "Smaller text", ("ctrl+-",)),
    Shortcut("text.usual", "Codoh", "The usual text size", ("ctrl+0",)),
    Shortcut("quote", CHAT, "Add what's selected to your message", ("ctrl+l",)),
    Shortcut("find", CHAT, "Find in the chat, the open file or the terminal", ("ctrl+f",)),
    Shortcut("find.next", CHAT, "Next match", ("f3",)),
    Shortcut("find.back", CHAT, "Match before", ("shift+f3",)),
    Shortcut("tab.next", FILES, "Next open file", ("ctrl+tab",)),
    Shortcut("tab.back", FILES, "Open file before", ("ctrl+shift+tab",)),
    Shortcut("tab.close", FILES, "Close the open file", ("ctrl+w",)),
    Shortcut("refresh", FILES, "Read the side panel again", ("f5", "ctrl+r")),
    Shortcut("shrink", FILES, "Leave the whole-page panel", ("esc",), fixed=True),
    Shortcut("settings.find", "Settings", "Search the settings", ("ctrl+f",)),
)  # fmt: skip


def book(app_dir: Path) -> ShortcutBook:
    return ShortcutBook(app_dir, lambda: list(SHORTCUTS))


def for_ai() -> str:
    """What there is to change, for a call's AI."""
    return book(Path()).for_ai()

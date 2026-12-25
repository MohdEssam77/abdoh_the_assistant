"""Abdoh's shortcuts by name (ABDOH_EPIC_27.md): what they do is in the page's table (Keys.add),
or in the daemon for the ones that work in every app. scripts/check_easier.py compares the two."""

from collections.abc import Callable

from abdoh.config import Config
from abdoh_core.shortcuts import Shortcut, ShortcutBook

ANYWHERE = "In every app"
SHORTCUTS = (
    Shortcut("talk", ANYWHERE, "Talk to Abdoh, or stop it", ("ctrl+alt+space",), everywhere=True,
             words=("hotkey", "the hotkey", "talk", "push to talk")),
    Shortcut("quick", ANYWHERE, "Type to Abdoh, over any app", (), everywhere=True,
             suggest="ctrl+shift+space",
             words=("quick box", "the quick box", "type to abdoh", "type to you", "typing box")),
    Shortcut("palette", "Abdoh", "Search everything, or ask Abdoh", ("ctrl+k",),
             words=("search", "the search", "search everything")),
    Shortcut("customize", "Abdoh", "Make Abdoh yours: pages, cards and looks", ("ctrl+shift+e",)),
    Shortcut("text.bigger", "Abdoh", "Bigger text", ("ctrl++", "ctrl+=")),
    Shortcut("text.smaller", "Abdoh", "Smaller text", ("ctrl+-",)),
    Shortcut("text.usual", "Abdoh", "The usual text size", ("ctrl+0",)),
    Shortcut("shortcuts", "Abdoh", "All shortcuts", ("ctrl+/",)),
    Shortcut("stop", "Abdoh", "Stop Abdoh talking or thinking", ("esc",), fixed=True),
    Shortcut("settings.find", "Settings", "Search the settings", ("ctrl+f",)),
)  # fmt: skip


def book(
    cfg: Config,
    listen: Callable[[dict[str, str]], dict[str, str]] = lambda changed: {},
    changed: Callable[[dict], None] = lambda view: None,
) -> ShortcutBook:
    """`listen`, `changed`: see ShortcutBook. The hotkey to talk stays in config.yaml."""

    def keep_talk(keys: str) -> None:
        from abdoh.settings import save_settings

        save_settings(cfg.app_dir, {"hotkey": keys})
        cfg.hotkey = keys

    kept = {"talk": (lambda: cfg.hotkey, keep_talk)}
    return ShortcutBook(cfg.app_dir, lambda: list(SHORTCUTS), listen, kept, changed)

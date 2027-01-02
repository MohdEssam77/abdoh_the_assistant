"""Abdoh's shortcuts by name (ABDOH_EPIC_27.md): what they do is in the page's table (Keys.add),
or in the daemon for the ones that work in every app. scripts/check_easier.py compares the two."""

import logging
from collections.abc import Callable
from pathlib import Path

from abdoh.config import Config
from abdoh_core.shortcuts import Shortcut, ShortcutBook

log = logging.getLogger(__name__)

ANYWHERE = "In every app"
COMMAND, MODE = "command:", "mode:"  # yours: with its name behind it (story 360)
SHORTCUTS = (
    Shortcut("talk", ANYWHERE, "Talk to Abdoh, or stop it", ("ctrl+alt+space",), everywhere=True,
             words=("hotkey", "the hotkey", "talk", "push to talk")),
    Shortcut("quick", ANYWHERE, "Type to Abdoh, over any app", (), everywhere=True,
             suggest="ctrl+shift+space",
             words=("quick box", "the quick box", "type to abdoh", "type to you", "typing box")),
    Shortcut("palette", "Abdoh", "Search everything, or ask Abdoh", ("ctrl+k",),
             words=("search", "the search", "search everything")),
    Shortcut("home.find", "Abdoh", "Search today's conversation", ("ctrl+f",)),
    Shortcut("customize", "Abdoh", "Make Abdoh yours: pages, cards and looks", ("ctrl+shift+e",)),
    Shortcut("text.bigger", "Abdoh", "Bigger text", ("ctrl++", "ctrl+=")),
    Shortcut("text.smaller", "Abdoh", "Smaller text", ("ctrl+-",)),
    Shortcut("text.usual", "Abdoh", "The usual text size", ("ctrl+0",)),
    Shortcut("shortcuts", "Abdoh", "All shortcuts", ("ctrl+/",)),
    Shortcut("stop", "Abdoh", "Stop Abdoh talking or thinking", ("esc",), fixed=True),
    Shortcut("settings.find", "Settings", "Search the settings", ("ctrl+f",)),
    Shortcut("pages.close", "My pages", "Back to My pages", ("esc",), fixed=True),
    Shortcut("pages.ask", "My pages", "Ask Abdoh about the page that's open", ("ctrl+j",)),
    Shortcut("pages.find", "My pages", "Search your pages", ("ctrl+f",)),
)  # fmt: skip


def command(name: str) -> Shortcut:
    return Shortcut(COMMAND + name, "Your commands", name, (), everywhere=True, yours=True)


def mode(name: str) -> Shortcut:
    return Shortcut(MODE + name, "Your modes", f"{name} mode", (), everywhere=True, yours=True)


class Yours:
    """The commands and modes that can have keys, read again only when their file changed."""

    def __init__(self, path: Path, read: Callable[[], list[Shortcut]]) -> None:
        self.path, self.read = path, read
        self._seen: object = ()
        self._found: list[Shortcut] = []

    def __call__(self) -> list[Shortcut]:
        try:
            stat = self.path.stat()
            seen = (stat.st_mtime_ns, stat.st_size)
        except OSError:
            seen = None
        if seen != self._seen:
            try:
                self._found = self.read() if seen else []
            except Exception as e:  # a mistake in the file: as they were
                log.info("Couldn't read %s for its keys: %s", self.path.name, e)
            self._seen = seen
        return self._found


def _commands(path: Path) -> list[Shortcut]:
    """Not one that needs words of yours ("search youtube for {query}")."""
    from abdoh.commands.store import CommandsStore

    return [command(c["name"]) for c in CommandsStore(path).load()
            if any("{" not in t for t in c["triggers"])]  # fmt: skip


def _modes(path: Path) -> list[Shortcut]:
    from abdoh.modes.store import ModesStore

    return [mode(m.name) for m in ModesStore(path).load()]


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
    modes_path = cfg.app_dir / "modes.yaml"
    commands = Yours(cfg.commands_path, lambda: _commands(cfg.commands_path))
    modes = Yours(modes_path, lambda: _modes(modes_path))
    return ShortcutBook(
        cfg.app_dir, lambda: [*SHORTCUTS, *commands(), *modes()], listen, kept, changed
    )

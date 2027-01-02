"""What the app page can ask Abdoh for, and what it shows.

AppApi's public methods are called from JavaScript (window.pywebview.api.<name>). pywebview also
exposes public attributes, so everything else is kept in _underscore names. Methods return plain
data (dicts, lists, strings) and never raise to the page for expected problems.
"""

import copy
import functools
import logging
import os
import sys
import threading
import time
import webbrowser
from collections import deque
from collections.abc import Callable
from datetime import date
from pathlib import Path

from abdoh import __version__, conversations, looks
from abdoh.commands.registry import CommandsFileError
from abdoh.commands.store import TEMPLATES, CommandsStore
from abdoh.config import Config, load_config
from abdoh.day_chat import KINDS as CHAT_KINDS
from abdoh.day_chat import ChatLines, mail_card
from abdoh.events import Bus
from abdoh.settings import RESTART_KEYS, SettingsError, settings_view
from abdoh.settings import save_settings as _save_settings
from abdoh_core.layout import LayoutStore
from abdoh_core.page_feed import PageFeed
from abdoh_core.undo import FileBefore, Undos

log = logging.getLogger(__name__)

MIC_VOLUME = 90  # what "turn my microphone up" sets it to
DANGEROUS_ATTACHMENT_EXTENSIONS = frozenset(
    {
        ".exe",
        ".bat",
        ".cmd",
        ".com",
        ".ps1",
        ".psm1",
        ".psd1",
        ".vbs",
        ".vbe",
        ".js",
        ".jse",
        ".wsf",
        ".wsh",
        ".hta",
        ".lnk",
        ".scr",
        ".msi",
        ".msp",
        ".pif",
        ".reg",
        ".cpl",
        ".dll",
        ".jar",
        ".msc",
        ".vb",
        ".sct",
        ".inf",
        ".url",
        ".application",
        ".appref-ms",
    }
)


def _mark_from_internet(path: Path) -> None:
    """Attach Windows Mark-of-the-Web (ZoneId=3) so SmartScreen and Protected View apply."""
    if sys.platform != "win32":
        return
    try:
        Path(f"{path}:Zone.Identifier").write_text(
            "[ZoneTransfer]\r\nZoneId=3\r\n", encoding="ascii"
        )
    except OSError:
        pass


class UiState(PageFeed):
    """What the page shows, kept in Python: a page that (re)loads late still shows it all.

    The conversation is today's only: at the first sign of a new day (at 4 in the morning) it is
    emptied, and the page is told to clear the chat (("clear", None)).
    """

    BOARD = 30  # board items kept for the Act as page
    MAILS = 20  # emails kept to show again (story 189)

    def __init__(self, today=conversations.today, lines=()):
        super().__init__()
        self._today = today
        self._day = today()
        self._status = "Starting..."
        self._claude = ""
        self._wake = ""
        self._hearing = ""
        self._mode = ""
        self._role = ""
        self._watch = None  # watching the screen: {goal}, or None
        # Abdoh listens without the wake word in lessons (on), and right now (now)
        self._listening = {"on": False, "now": False}
        self._board: deque[dict] = deque(maxlen=self.BOARD)  # cards {id, text}, oldest first
        self._pictures: dict[str, dict] = {}  # the board's pictures: what -> {ok, src, credit...}
        self._voice = True
        self._gpu = ""  # how speech recognition on the graphics card is going (Settings)
        self._voice_download = None  # a natural voice downloading: {voice, language, percent}
        self._remote = None  # the phone using the mouse and keyboard: {on, phone}, or None
        self._ai_control = False  # the AI using the mouse and keyboard (ABDOH_EPIC_21.md)
        self._control_mode = False  # live hands-free Control Mode (ABDOH_EPIC_21.md)
        self._chat = ChatLines(lines)  # today's, also from before a restart (day_chat.py)
        self._jobs: list[dict] = []  # work going on in the background (story 187)
        self._mails: dict[str, dict] = {}  # emails shown in the chat, by key (story 189)
        self._watching: list[dict] = []  # things Abdoh keeps an eye on (story 191)
        self._away: dict | None = None  # an away period (story 323)
        self._wake_call: dict | None = None  # the wake-up call that's ringing (story 344B)

    def _new_day(self) -> None:
        """Called with the lock held: a new day starts with an empty conversation."""
        today = self._today()
        if today != self._day:
            self._day = today
            self._chat.clear()
            self._push("clear")

    def _look(self) -> None:
        self._new_day()  # the page asks all the time: a chat left open clears by itself

    def feed(self, kind: str, value) -> None:
        """An event from the daemon (or the app): remember it and queue it for the page."""
        with self._lock:
            self._new_day()
            if kind in CHAT_KINDS:
                self._chat.take(kind, value)
            if kind == "status":
                self._status = value
            elif kind == "claude":
                self._claude = value
            elif kind == "wake":
                self._wake = value
            elif kind == "hearing":
                self._hearing = value
            elif kind == "mode":
                self._mode = value or ""
            elif kind == "role":
                self._role = value or ""
            elif kind == "watch":
                self._watch = dict(value) if value else None
            elif kind == "listening":
                self._listening = {"on": bool(value["on"]), "now": bool(value["now"])}
            elif kind == "board":  # a card (new, or grown), or None: clear it
                if value is None:
                    self._board.clear()
                    self._pictures.clear()
                elif self._board and self._board[-1]["id"] == value["id"]:
                    self._board[-1] = dict(value)
                else:
                    self._board.append(dict(value))
            elif kind == "board_picture":  # a picture the board asked for, found or not
                self._pictures[str(value["what"])] = dict(value)
            elif kind == "voice":
                self._voice = bool(value)
            elif kind == "gpu":
                self._gpu = str(value or "")
            elif kind == "voice_download":
                self._voice_download = value or None
            elif kind == "mail_view":  # an email in the chat (story 189): the page gets
                # its card; its HTML is asked for (mail_page) when it's drawn
                key = str(value["key"])
                self._mails[key] = dict(value)
                while len(self._mails) > self.MAILS:
                    self._mails.pop(next(iter(self._mails)))
                value = mail_card(value)
            elif kind == "chat_clear":  # today's conversation was deleted (the Memory page)
                kind = "clear"
            elif kind == "chat_back":  # ... and that was undone: the whole chat again
                value = list(self._chat)
            elif kind == "watching":
                self._watching = [dict(w) for w in value or []]
            elif kind == "wake_call":  # a wake-up call that's ringing, or None
                self._wake_call = dict(value) if value else None
            elif kind == "away":
                self._away = dict(value) if value else None
            elif kind == "jobs":
                self._jobs = [dict(j) for j in value or []]
            elif kind == "remote_control":  # the phone uses the mouse and keyboard, or stopped
                self._remote = dict(value) if value and value.get("on") else None
            elif kind == "ai_control":  # the AI uses the mouse and keyboard, or stopped
                self._ai_control = bool(value)
            elif kind == "control_mode":  # live hands-free Control Mode on or off
                self._control_mode = bool(value)
            self._push(kind, value)

    def mail(self, key: str) -> dict | None:
        """An email shown in the chat, whole (with its HTML), or None."""
        with self._lock:
            shown = self._mails.get(key)
            return dict(shown) if shown else None

    def chat_lines(self) -> list[str]:
        with self._lock:
            return list(self._chat)

    def snapshot_mode(self) -> str:
        with self._lock:
            return self._mode

    def snapshot(self) -> dict:
        """Everything so far. Queued events are dropped: the snapshot already has them."""
        with self._lock:
            self._new_day()
            self._pending.clear()
            return {
                "status": self._status,
                "claude": self._claude,
                "wake": self._wake,
                "hearing": self._hearing,
                "mode": self._mode,
                "role": self._role,
                "watch": dict(self._watch) if self._watch else None,
                "listening": dict(self._listening),
                "board": [dict(card) for card in self._board],
                "pictures": {what: dict(p) for what, p in self._pictures.items()},
                "voice": self._voice,
                "gpu": self._gpu,
                "voice_download": self._voice_download,
                "history": list(self._chat),
                "jobs": [dict(j) for j in self._jobs],
                "watching": [dict(w) for w in self._watching],
                "away": dict(self._away) if self._away else None,
                "wake_call": dict(self._wake_call) if self._wake_call else None,
                "remote": dict(self._remote) if self._remote else None,
                "ai_control": self._ai_control,
                "control_mode": self._control_mode,
            }


def _connected_mics() -> list[dict]:
    """The microphones as Windows has them now (full names); elsewhere sounddevice's list."""
    from abdoh import winaudio

    found = winaudio.microphones()
    if found:
        return [{"name": m.name, "default": m.default} for m in found]
    from abdoh.audio.mic import input_devices

    return input_devices()


def _open_path(target) -> None:
    """Open a folder, a file or a Windows settings page (e.g. "ms-settings:sound")."""
    if sys.platform == "win32":
        os.startfile(str(target))  # type: ignore[attr-defined]
    else:
        webbrowser.open(Path(target).resolve().as_uri())


# Installing an update: the window says so for this long, then Abdoh closes for the installer.
UPDATE_CLOSE_SECONDS = 2.0
MAIL_GONE = "That email isn't kept any more: ask me to show it again."
PHONE_FILE_GONE = "That file isn't in Downloads › From your phone any more."
SENT_FILE_GONE = "That file isn't there any more."
AI_PICTURE_GONE = "That picture isn't in Pictures › Abdoh any more."
# Edge made no PDF: the page opens the print dialog instead.
PRINT_INSTEAD = " I opened the print dialog instead: pick Microsoft Print to PDF."


STARTING_SECONDS = 30.0  # what a page asks while Abdoh starts waits this long for it


class AppApi:
    def __init__(
        self,
        bus: Bus,
        state: UiState,
        cfg: Config,
        window=None,
        open_url: Callable[[str], object] = webbrowser.open,
        open_path: Callable[[object], None] = _open_path,
        autostart=None,
        list_mics=None,
        list_voices=None,
        claude_setup=None,
        check_for_update=None,
        audio=None,
        displays=None,
        lamps=None,
        codoh_bridge=None,
    ):
        self._bus = bus
        self._state = state
        self._cfg = cfg
        self._undos = Undos()  # what was deleted on the pages, to put back
        self._sent: dict[str, Path] = {}  # files sent from the window, by the name shown
        self._window = window  # WebWindow: hide, pick a folder, restart
        self._daemon = None  # set once the daemon is running (for the mic level)
        self._desk = None  # your pages, made when they're first asked for
        self._attached = threading.Event()
        self._open_url = open_url
        self._open_path = open_path
        self._autostart = autostart
        self._list_mics = list_mics
        self._list_voices = list_voices
        self._claude_setup = claude_setup  # abdoh.claude.setup (a fake in tests)
        self._check_for_update = check_for_update
        self._audio = audio  # abdoh.winaudio (a fake in tests)
        self._displays = displays  # abdoh.displays.Displays (a fake backend in tests)
        self._lamps = lamps  # abdoh.lights.Lamps (a fake network in tests)
        self._codoh_bridge_client = codoh_bridge  # abdoh.codoh_bridge.CodohBridge (optional fake)
        self._installing = False  # Chromium for Abdoh's browser is being downloaded
        # What Abdoh started with, to tell which saved changes still need a restart. (The
        # daemon updates the shared Config in place when settings change.)
        self._started = {key: copy.deepcopy(getattr(cfg, key)) for key in RESTART_KEYS}

    def _attach(self, daemon) -> None:
        self._daemon = daemon
        self._attached.set()

    def _running(self, seconds: float = STARTING_SECONDS):
        """Abdoh itself. The window is there before it's ready (it loads its models first): what
        the pages ask meanwhile waits for it."""
        if self._daemon is None and not self._attached.wait(seconds):
            raise RuntimeError("Abdoh is still starting.")
        return self._daemon

    def _config(self) -> Config:
        """The settings as saved now (the file may have changed since Abdoh started)."""
        return load_config(self._cfg.app_dir)

    def _restart_needed(self, cfg: Config) -> list[str]:
        return [key for key in RESTART_KEYS if getattr(cfg, key) != self._started[key]]

    # ----- starting up and staying up to date -----

    def boot(self) -> dict:
        """Everything the page needs to draw itself."""
        cfg = self._config()
        log.info("App window loaded (Abdoh %s)", __version__)
        return {
            "version": __version__,
            "platform": sys.platform,
            "settings": settings_view(cfg),
            "restart": self._restart_needed(cfg),
            "state": self._state.snapshot(),
            "layout": self._layout().view(),
            "shortcuts": self._shortcuts().view(),
        }

    # ----- your layout: the order of pages, cards and lists (ABDOH_EPIC_26.md) -----

    def _layout(self) -> LayoutStore:
        store = LayoutStore.of(self._cfg.app_dir)
        if store.changed is None:
            store.changed = lambda view: self._bus.emit("layout", view)
        return store

    def layout_save(self, place, value=None) -> dict:
        """A place as it was arranged; None: as usual again. Gives the whole layout."""
        store = self._layout()
        store.save(str(place or ""), value)
        return store.view()

    # ----- every shortcut, and yours (ABDOH_EPIC_27.md) -----

    def _shortcuts(self):
        """The running Abdoh's; while it still starts, just what's kept."""
        if self._daemon is not None and hasattr(self._daemon, "shortcuts"):
            return self._daemon.shortcuts
        from abdoh.shortcuts import book

        return book(self._config())

    def shortcut_set(self, name, keys=None, sure=False, new=False) -> dict:
        """New keys for one ("": none, None: the usual). See ShortcutBook.set. `new`: only
        whether a command or mode that's still being written can have them."""
        from abdoh import shortcuts

        name, keys = str(name or ""), None if keys is None else str(keys)
        what, _, called = name.partition(":")
        one = {"command": shortcuts.command, "mode": shortcuts.mode}.get(what) if new else None
        return self._shortcuts().set(name, keys, bool(sure), one(called) if one else None)

    def shortcuts_rest(self, on) -> None:
        """The page waits for new keys: Abdoh's hotkeys rest until it has them (15 s at most)."""
        hotkeys = getattr(self._daemon, "hotkeys", None)
        if hotkeys is not None:
            (hotkeys.rest if on else hotkeys.back)()

    # ----- a backup (ABDOH_EPIC_27.md; abdoh_core/backup.py) -----

    @functools.cached_property
    def _backup(self):
        from abdoh import backup
        from abdoh_core.backup import BackupDesk

        def parts():
            routines = self._routines if self._daemon is not None else None
            return backup.parts(self._cfg.app_dir, self._shortcuts(), routines)

        def changed() -> None:
            self._bus.request("settings_changed")
            self._bus.request("commands_changed")
            if self._window is not None and hasattr(self._window, "set_theme"):
                self._window.set_theme(self._config().theme)
            self._bus.emit("setting_changed", {})  # the page reads them again

        return BackupDesk("Abdoh", __version__, self._cfg.app_dir, parts, self._undos, changed)

    def backup_offer(self) -> list[dict]:
        """What there is to save, for the ticks."""
        return self._backup.offer()

    def backup_save(self, picked=(), secrets=()) -> dict:
        """The picked parts into a file you choose. {"ok": False} without an error: closed."""
        path = self._pick_backup(self._backup.file_name())
        if not path:
            return {"ok": False}
        return self._backup.save(Path(path), list(picked or ()), list(secrets or ()))

    def backup_look(self) -> dict:
        """You choose a backup: what's in it."""
        path = self._pick_backup()
        return self._backup.look(Path(path)) if path else {"ok": False}

    def backup_load(self, picked=(), replace=False) -> dict:
        """The picked parts of the backup that was looked at."""
        return self._backup.load(list(picked or ()), bool(replace))

    def _pick_backup(self, save_as: str = "") -> str:
        if self._window is None or not hasattr(self._window, "pick_backup"):
            return ""
        return self._window.pick_backup(save_as)

    def frame_colour(self, colour) -> bool:
        """The page wears another look: the title bar gets its frame's colour."""
        if not looks.COLOUR.fullmatch(str(colour or "")) or not hasattr(self._window, "set_frame"):
            return False
        self._window.set_frame(str(colour))
        return True

    def layout_reset(self, place="") -> dict:
        """One place as usual again, or everything."""
        store = self._layout()
        store.reset(str(place or ""))
        return store.view()

    def _renamed(self, place: str, old, new: str) -> None:
        """A command, mode or role was saved, maybe under a new name: its place, its keys and
        when it starts by itself go along."""
        if old:
            self._layout().rename(place, str(old), new)
            if place in ("list.commands", "list.modes"):
                from abdoh.starts import COMMAND, MODE, StartStore

                kind = COMMAND if place == "list.commands" else MODE
                StartStore.of(self._cfg.app_dir).rename(kind, str(old), new)
        self._keys_of(place, str(old or new), new)

    def _keys_of(self, place: str, old: str = "", new: str = "") -> None:
        """What has keys changed: only what's there now has its keys in Windows."""
        kind = {"list.commands": "command:", "list.modes": "mode:"}.get(place)
        if kind:
            book = self._shortcuts()
            book.store.rename(kind + old, kind + new)
            book.refresh()
            self._starts_changed()

    def events(self, wait: float = 0) -> list:
        """What happened since the last call, as [kind, value] pairs. When nothing did, it
        waits for it, `wait` seconds at most."""
        found = self._state.wait(wait)
        if found is None:
            raise SystemExit  # ends this call's thread: its page is gone, nobody hears it
        return [[kind, value] for kind, value in found]

    # ----- talking to Abdoh -----

    def meant_you(self, text) -> bool:
        """ "It was for you": something Abdoh heard and left alone is answered after all."""
        text = str(text or "").strip()
        if text:
            self._bus.request("meant_you", text)
        return bool(text)

    def send(self, text, files=None) -> bool | dict:
        """A typed request, with files (their full paths) or without. A file that can't come
        along: {"ok": False, "error"}, and nothing is asked."""
        text = str(text or "").strip()
        if not text:
            return False
        if not files:
            self._bus.request("text", text)
            return True
        from abdoh.attach import MOST, FileProblem, give

        try:
            given = [give(path, self._config()) for path in list(files)[:MOST]]
        except FileProblem as e:
            return {"ok": False, "error": str(e)}
        shown = f"[sent {', '.join(self._sent_name(path) for path in given)}]"
        self._bus.request("text", {"text": f"{text} {shown}", "files": [str(p) for p in given]})
        return True

    def attach_pick(self) -> dict:
        """The clip: files chosen in Windows' picker, for the message box. Only their paths."""
        from abdoh.attach import MOST, FileProblem, give, view

        chosen = self._window.pick_files() if self._window is not None else []
        files, problems = [], []
        for path in chosen[:MOST]:
            try:
                files.append(view(give(path, self._config())))
            except (FileProblem, OSError) as e:
                problems.append(str(e))
        return {"ok": not problems, "files": files, "error": " ".join(problems)}

    def attach_data(self, name, data) -> dict:
        """A file dropped or pasted into the page (`data`: a data: URL)."""
        from abdoh.attach import FileProblem, save, view

        try:
            return {"ok": True, "files": [view(save(str(name or ""), data, self._config()))]}
        except (FileProblem, OSError) as e:
            return {"ok": False, "files": [], "error": str(e)}

    def _sent_name(self, path: Path) -> str:
        """How the conversation names a file you sent; `open_sent` finds it by that. Another
        one with the same name gets its folder before it."""
        for name in (path.name, f"{path.parent.name}\\{path.name}", str(path)):
            name = name.replace(", ", ",")
            if self._sent.setdefault(name, path) == path:
                break
        return name

    def talk(self) -> None:
        """Listen for one request now (like the hotkey)."""
        self._bus.request("listen")

    def stop_speaking(self) -> None:
        self._bus.request("stop_speaking")

    # ----- an email in the chat (story 189) -----

    def mail_page(self, key, pictures=False) -> str:
        """The iframe's document for an email shown in the chat ("" when it's gone)."""
        from abdoh.google.mailview import page

        shown = self._state.mail(str(key or ""))
        if not shown or not shown.get("html"):
            return ""
        return page(shown["html"], bool(pictures))

    def mail_attachment(self, key, index, how="open") -> dict:
        """An email's attachment, saved in Downloads (a free name); then opened ("open") or
        shown in its folder ("save")."""
        from abdoh.claude.code import user_folders
        from abdoh.google.auth import GoogleError
        from abdoh.google.mailbox import NOT_CONNECTED, connected_mailbox
        from abdoh.phone.files import free_path

        shown = self._state.mail(str(key or ""))
        if not shown:
            return {"ok": False, "error": MAIL_GONE}
        mailbox = connected_mailbox(self._config())
        if mailbox is None:
            return {"ok": False, "error": NOT_CONNECTED}
        try:
            name, data = mailbox.attachment(shown["id"], int(index))
            path = free_path(user_folders()["Downloads"], name)
            path.write_bytes(data)
            _mark_from_internet(path)
        except GoogleError as e:
            return {"ok": False, "error": str(e)}
        except (OSError, ValueError) as e:
            log.warning("Couldn't save an attachment: %s", e)
            return {"ok": False, "error": f"I couldn't save it in Downloads: {e}"}
        if how == "open" and path.suffix.lower() not in DANGEROUS_ATTACHMENT_EXTENSIONS:
            self._open_path(str(path))
        else:
            self._reveal_path(path)
        return {"ok": True, "name": path.name}

    def _reveal_path(self, path: Path) -> None:
        """Show `path` selected in Explorer on Windows, or open its parent folder elsewhere."""
        if sys.platform == "win32":
            import subprocess

            subprocess.Popen(["explorer", f"/select,{path}"])  # noqa: S603, S607
        else:
            self._open_path(str(path.parent))

    # ----- chat apps and away replies (ABDOH_EPIC_25.md, stories 319 to 324) -----

    def _chat_apps(self):
        return getattr(self._daemon, "chat_apps", None)

    def chat_apps_state(self) -> dict:
        """The Connectors page's "Chat apps" group: each app, its state, its QR while linking."""
        hub = self._chat_apps()
        if hub is None:
            return {"apps": [], "loading": True}
        away = getattr(self._daemon, "away", None)
        return {"apps": hub.view(), "away": away.view() if away is not None else None}

    def chat_app_understood(self, app_id) -> dict:
        hub = self._chat_apps()
        if hub is None:
            return {"ok": False, "error": "Abdoh is still starting."}
        hub.understood(str(app_id or ""))
        return {"ok": True}

    def chat_app_link(self, app_id) -> dict:
        hub = self._chat_apps()
        if hub is None:
            return {"ok": False, "error": "Abdoh is still starting."}
        return hub.link(str(app_id or ""))

    def chat_app_unlink(self, app_id) -> dict:
        hub = self._chat_apps()
        if hub is None:
            return {"ok": False, "error": "Abdoh is still starting."}
        return hub.unlink(str(app_id or ""))

    def chat_app_permission(self, app_id, permission) -> dict:
        """From the page (the user's own choice): any permission."""
        hub = self._chat_apps()
        if hub is None:
            return {"ok": False, "error": "Abdoh is still starting."}
        return hub.set_permission(str(app_id or ""), str(permission or ""))

    def away_start(self, form=None) -> dict:
        """The away form: {text, until ("YYYY-MM-DD HH:MM" or ""), audience, apps}."""
        from abdoh.chat_apps.away import CONTACTS, EVERYONE, until_of

        away = getattr(self._daemon, "away", None)
        hub = self._chat_apps()
        if away is None or hub is None:
            return {"ok": False, "error": "Abdoh is still starting."}
        form = form if isinstance(form, dict) else {}
        apps = [a for a in form.get("apps") or [] if a in hub.linked()] or hub.linked()
        if not hub.linked():
            return {"ok": False, "error": "Link WhatsApp or Telegram first."}
        audience = EVERYONE if form.get("audience") == EVERYONE else CONTACTS
        until = until_of(str(form.get("until") or ""), time.time())
        said = away.start(str(form.get("text") or ""), until, audience, apps)
        return {
            "ok": said.startswith("Done"),
            "said": said,
            "error": "" if said.startswith("Done") else said,
        }

    def away_audience(self, audience) -> dict:
        away = getattr(self._daemon, "away", None)
        if away is None:
            return {"ok": False}
        said = away.set_audience(str(audience or ""))
        return {"ok": said.startswith("Okay"), "said": said}

    def away_back(self) -> dict:
        away = getattr(self._daemon, "away", None)
        if away is None:
            return {"ok": False}
        return {"ok": True, "said": away.back()}

    def stop_watch_for(self, watch_id: str) -> None:
        """Stop keeping an eye on something (story 191)."""
        self._bus.request("stop_watch_for", str(watch_id or ""))

    def stop_job(self, job_id: str) -> None:
        """Stop on work going on in the background (story 187)."""
        self._bus.request("stop_job", str(job_id or ""))

    def dismiss_job(self, job_id: str) -> None:
        """Remove background work that ended (done, failed or stopped) from the list."""
        self._bus.request("dismiss_job", str(job_id or ""))

    def stop_phone_remote(self) -> None:
        """The banner's Stop: the phone no longer uses the mouse and keyboard."""
        self._bus.request("stop_phone_remote")

    def set_paused(self, paused) -> None:
        """Stop or start listening for the wake word."""
        self._bus.request("pause" if paused else "resume")

    def set_voice(self, on) -> None:
        self._bus.request("voice", bool(on))

    # ----- your commands -----

    def _store(self) -> CommandsStore:
        return CommandsStore(self._cfg.commands_path)

    def commands(self) -> dict:
        """Your commands and the templates. If the file has an error, says what it is."""
        try:
            items = self._store().load()
        except CommandsFileError as e:
            return {"ok": False, "error": str(e), "commands": [], "templates": TEMPLATES}
        return {
            "ok": True,
            "commands": items,
            "templates": TEMPLATES,
            "starts": self._starts("command"),
            "left_out": self._store().left_out(),
        }

    def save_command(self, command, old_name=None) -> dict:
        """Add a command, or change the one called old_name."""
        try:
            saved = self._store().save(command, old_name or None)
        except CommandsFileError as e:
            return {"ok": False, "error": str(e)}
        self._renamed("list.commands", old_name, saved["name"])
        self._bus.request("commands_changed")
        return {"ok": True, "command": saved}

    def delete_command(self, name) -> dict:
        try:
            undo = self._delete_from(self._store(), str(name), self._commands_back)
        except CommandsFileError as e:
            return {"ok": False, "error": str(e)}
        self._keys_of("list.commands")
        self._bus.request("commands_changed")
        return {"ok": True, "undo": undo}

    def _commands_back(self) -> None:
        self._keys_of("list.commands")
        self._bus.request("commands_changed")

    # ----- what starts by itself (abdoh/starts.py) -----

    def _start_store(self):
        from abdoh.starts import StartStore

        return StartStore.of(self._cfg.app_dir)

    def _starts(self, kind: str) -> list[dict]:
        return [s.view() for s in self._start_store().all() if s.kind == kind]

    def _starts_changed(self) -> None:
        """What Windows is asked for follows (on a thread: a first look at the speakers takes a
        moment)."""
        use = getattr(self._daemon, "use_starts", None)
        if use is not None:
            use(later=True)

    def start_choices(self) -> dict:
        """The apps, screens and speakers a start can wait for."""
        from abdoh.starts_windows import WindowsNews

        apps = getattr(
            getattr(getattr(self._daemon, "router", None), "computer", None), "apps", None
        )
        if apps is not None and not apps.names():
            apps.load()
        news = WindowsNews(self._cfg.app_dir, lambda app: None, lambda: None)
        found = {"apps": sorted(set(apps.names()), key=str.casefold) if apps is not None else []}
        for what, read in (("screens", news.screens), ("sounds", news.sounds)):
            try:
                found[what] = [{"id": i, "name": n} for i, n in read().items()]
            except Exception:
                log.exception("Couldn't list the %s", what)
                found[what] = []
        return found

    def start_check(self, kind, when) -> dict:
        """One that's being added in the editor: how it's written, or why it can't be."""
        from abdoh.starts import MODE, StartError, checked, in_words

        try:
            when = checked("mode" if kind == MODE else "command", when)
        except StartError as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True, "start": {"id": "", "when": when, "on": True, "text": in_words(when)}}

    def save_starts(self, kind, name, starts) -> dict:
        """When a command or a mode starts by itself, from now on."""
        from abdoh.starts import MODE, StartError

        try:
            self._start_store().set("mode" if kind == MODE else "command", str(name), starts)
        except StartError as e:
            return {"ok": False, "error": str(e)}
        self._starts_changed()
        return {"ok": True}

    def start_try(self, start_id) -> dict:
        """Try it: as if its moment came now."""
        start = self._start_store().get(str(start_id))
        if start is None:
            return {"ok": False, "error": "Save it first."}
        if start.kind == "mode" and self._state.snapshot_mode() == start.name:
            return {"ok": False, "error": f"{start.what} is on already."}
        self._bus.request("start", start.id)
        return {"ok": True}

    def start_stop(self, start_id, for_good=False) -> dict:
        """The note's buttons: not today, or never again. A mode it switched on goes off."""
        from datetime import datetime

        start = self._start_store().get(str(start_id))
        if start is None:
            return {"ok": False, "error": "It's gone already."}
        change = {"on": False} if for_good else {"skip": datetime.now().strftime("%Y-%m-%d")}
        self._start_store().change(start.id, **change)
        self._starts_changed()
        self._bus.request("start_over", start.id)
        self._bus.emit(f"{start.kind}s", None)
        return {"ok": True}

    # ----- undo after deleting (ABDOH_EPIC_27.md) -----

    def _delete_from(self, store, name: str, then: Callable[[], object] = lambda: None) -> str:
        """Delete a command, mode or role, and keep how to put it back: the id for `undelete`.
        Its place in your layout stays kept by itself (a name that isn't there now)."""
        file = FileBefore(store.path)
        gone = store.delete(name)
        file.changed()
        if gone is None:
            return ""

        def restore() -> None:
            if not file.put_back():  # changed since: only this one goes back in
                store.restore(*gone)
            then()

        return self._undos.keep(restore)

    def undelete(self, undo_id) -> dict:
        """The Undo button after deleting something."""
        return self._undos.undo(str(undo_id or ""))

    def open_commands_file(self) -> None:
        """Open commands.yaml in a text editor (e.g. to fix an error made by hand)."""
        self._bus.request("edit_commands")

    # ----- memory (the Memory page) -----

    def _memory(self):
        from abdoh.memory import Memory

        return Memory(self._cfg.app_dir / "memory.yaml")

    def memory(self) -> dict:
        """What Abdoh remembers about you, oldest first, and how full it is."""
        from abdoh.memory import MAX_CHARS, MAX_ENTRIES, MemoryFileError, size

        result = {"ok": True, "entries": [], "max_entries": MAX_ENTRIES, "max_chars": MAX_CHARS}
        try:
            entries = self._memory().load()
        except MemoryFileError as e:
            return {**result, "ok": False, "error": str(e), "chars": 0}
        from abdoh.ahead import Notes

        return {**result, "entries": [e.as_item() for e in entries], "chars": size(entries),
                "ahead": Notes(self._cfg.app_dir).all()}  # fmt: skip

    def _memory_change(self, change) -> dict:
        from abdoh.memory import MemoryChangeError

        try:
            entry = change(self._memory())
        except MemoryChangeError as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True, "entry": entry.as_item()}

    def add_memory(self, text, kind="fact") -> dict:
        return self._memory_change(lambda memory: memory.add(str(text or ""), str(kind)))

    def change_memory(self, old_text, text, kind) -> dict:
        return self._memory_change(
            lambda memory: memory.change(str(old_text or ""), str(text or ""), str(kind))
        )

    def forget_ahead(self, text) -> dict:
        """Something on one day (ahead.py) needn't be remembered."""
        from abdoh.ahead import Notes

        notes = Notes(self._cfg.app_dir)
        gone = notes.forget(str(text or ""))
        if gone is None:
            return {"ok": False, "error": "That isn't there any more."}
        self._bus.request("memory_changed")

        def restore() -> None:
            notes.add(date.fromisoformat(gone["date"]), gone["text"])
            self._bus.request("memory_changed")

        return {"ok": True, "undo": self._undos.keep(restore)}

    def forget_memory(self, text) -> dict:
        undo = ""

        def forget(memory):
            nonlocal undo
            found = memory.find(str(text or ""))
            at = memory.place(found) if found else 0
            file = FileBefore(memory.path)
            entry = memory.forget(str(text or ""))
            file.changed()
            undo = self._undos.keep(lambda: file.put_back() or memory.restore(entry, at))
            return entry

        return {**self._memory_change(forget), "undo": undo}

    # ----- the week's conversations (the Memory page) -----

    def _conversations(self):
        return conversations.Conversations.of(self._config())

    def conversations(self) -> dict:
        """The days kept, newest first: how many exchanges there still are word for word, and
        its summary's headline (days without their words have only that)."""
        from abdoh.conversations import MONTHS, day_label

        kept = self._conversations()
        today, words = kept.today(), dict(kept.days_kept())
        notes = {s.day: s.headline for s in kept.summaries()}
        days = [
            {"date": d.isoformat(), "label": day_label(d, today), "count": words.get(d, 0),
             "month": f"{MONTHS[d.month - 1]} {d.year}", "summary": d in notes,
             "headline": notes.get(d, "")}
            for d in sorted({*words, *notes}, reverse=True)
        ]  # fmt: skip
        since = days[-1] if days else None
        return {
            "days": days,
            "keep_days": kept.days,
            "since": since["label"] if since else "",
            "since_date": since["date"] if since else "",
        }

    def conversation_day(self, day) -> dict:
        from abdoh.conversations import day_label

        try:
            when = date.fromisoformat(str(day))
        except ValueError:
            return {"ok": False, "error": "That day isn't kept."}
        kept = self._conversations()
        exchanges, notes = kept.day(when), kept.summary(when)
        if not exchanges and notes is None:
            return {"ok": False, "error": "That day isn't kept anymore."}
        return {
            "ok": True,
            "label": day_label(when, kept.today()),
            "exchanges": [e.as_item() for e in exchanges],
            "summary": {"headline": notes.headline, "text": notes.text} if notes else None,
        }

    def search_conversations(self, text) -> dict:
        """The days (their dates) with these words, said or in the summary, and what was said."""
        kept, text = self._conversations(), str(text or "")[:200]
        found = kept.search(text)
        lines = {d.isoformat(): kept.lines(text, d) for d in found[:60]}
        return {"ok": True, "dates": [d.isoformat() for d in found], "lines": lines}

    def delete_conversation_day(self, day) -> dict:
        try:
            when = date.fromisoformat(str(day))
        except ValueError:
            return {"ok": False, "error": "That day isn't kept."}
        kept = self._conversations()
        today, lines = when == kept.today(), self._state.chat_lines()
        back = kept.delete_day(when)
        if today:  # also from the chat, and the AI doesn't know it any more
            self._bus.request("forget_today")

        def restore() -> None:
            back()
            if today and kept.today() == when:
                self._bus.request("today_back", lines)

        return {"ok": True, "undo": self._undos.keep(restore) if back else ""}

    def forget_conversations(self) -> dict:
        days = self._conversations().forget_all()
        self._bus.request("forget_today")
        return {"ok": True, "days": days}

    def _roles_store(self):
        from abdoh.roles.store import RoleStore

        return RoleStore(self._cfg.app_dir / "roles.yaml")

    def _role_names(self) -> list[str]:
        from abdoh.roles.model import RolesFileError

        try:
            return [r.name for r in self._roles_store().load()]
        except RolesFileError:
            return []

    def roles(self) -> dict:
        """Your roles, the suggestions, and the role that's on (also one made up on the spot)."""
        from abdoh.roles.model import RolesFileError, as_form
        from abdoh.roles.store import SUGGESTIONS

        result = {"ok": True, "roles": [], "suggestions": SUGGESTIONS, "current": None}
        try:
            result["roles"] = self._roles_store().forms()
        except RolesFileError as e:
            result.update(ok=False, error=str(e))
        acting = getattr(self._daemon, "acting", None)
        if acting is not None and acting.current is not None:
            result["current"] = as_form(acting.current)
        return result

    def save_role(self, role, old_name=None) -> dict:
        from abdoh.roles.model import RolesFileError, as_form

        try:
            saved = self._roles_store().save(role, old_name or None)
        except RolesFileError as e:
            return {"ok": False, "error": str(e)}
        self._renamed("list.roles", old_name, saved.name)
        acting = getattr(self._daemon, "acting", None)
        current = acting.current if acting is not None else None
        if current is not None and current.name.lower() in (
            saved.name.lower(),
            str(old_name or "").lower(),
        ):
            acting.start(saved.name)  # the role that's on, as you just saved it (its speed too)
        return {"ok": True, "role": as_form(saved)}

    def delete_role(self, name) -> dict:
        from abdoh.roles.model import RolesFileError

        try:
            undo = self._delete_from(self._roles_store(), str(name))
        except RolesFileError as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True, "undo": undo}

    def start_role(self, name) -> None:
        self._bus.request("role", str(name))

    def stop_role(self) -> None:
        self._bus.request("role", "")

    def stop_watching(self) -> None:
        """Stop watching the screen (the chip's stop button)."""
        self._bus.request("stop_watching")

    def toggle_control_mode(self) -> None:
        """Turn live hands-free Control Mode on or off (header button)."""
        self._bus.request("toggle_control_mode")

    def stop_control_mode(self) -> None:
        """Turn live hands-free Control Mode off (the chip's stop button)."""
        self._bus.request("stop_control_mode")

    def keep_listening(self, on) -> None:
        """While a role is on: listen without the wake word (True), or only after it."""
        self._bus.request("keep_listening", bool(on))

    def board_pdf(self, cards, title, spoken=False, phone=False) -> dict:
        """Save the board (the page's cards, as it shows them) as a PDF in
        Documents\\Abdoh\\Boards and open it. `spoken`: Claude was asked ("save the board"):
        Abdoh says where it is, or why not. `phone`: for the phone (ABDOH_EPIC_11.md, story
        154): it's sent there, not opened or talked about here."""
        from abdoh.board_pdf import BoardPdfError, name, role_of, save

        cards = [str(c) for c in cards or []]
        log.info("Saving the board as a PDF (%d cards%s)", len(cards), ", asked" if spoken else "")
        try:
            # named by Abdoh's AI from what the board says, as Codoh's chats are
            title = str(title or "Board")
            ask = getattr(self._daemon, "ask_quick", None) if self._daemon is not None else None
            named = name(cards, title, ask) if cards else title
            role = role_of(title)
            log.info("The board's PDF is named %r", named)
            path = save(cards, named, kind=f"{role} board, Abdoh" if role else "Abdoh's board")
        except Exception as e:  # BoardPdfError, or anything else: said and in the log
            message = str(e) if isinstance(e, BoardPdfError) else "The PDF couldn't be made."
            if not isinstance(e, BoardPdfError):
                log.exception("Saving the board as a PDF failed")
            # Edge missing or failing: the page opens the print dialog (Microsoft Print to PDF)
            printing = bool(cards) and "folder" not in message
            log.warning("The board wasn't saved as a PDF: %s", message)
            if spoken:
                self._bus.request("say", message + (PRINT_INSTEAD if printing else ""))
            self._bus.request("board_pdf_done", {"ok": False, "error": message} if phone else False)
            return {"ok": False, "error": message, "print": printing and not phone}
        self._bus.request("board_pdf_done", {"ok": True, "path": str(path)} if phone else True)
        if phone:
            return {"ok": True, "path": str(path), "folder": str(path.parent)}
        if spoken:
            self._bus.request(
                "say", "The board is saved as a PDF in your Documents, Abdoh, Boards."
            )
        try:
            self._open_path(str(path))
        except OSError:
            log.debug("Couldn't open the PDF", exc_info=True)
        return {"ok": True, "path": str(path), "folder": str(path.parent)}

    def board_pdf_failed(self, reason, spoken=False, phone=False) -> None:
        """The page couldn't even get the board ready (an error drawing it): in the log, said."""
        log.warning("The window couldn't get the board ready for the PDF: %s", str(reason)[:300])
        failed = "The board couldn't be saved: drawing it for the PDF failed."
        if spoken:
            self._bus.request("say", failed)
        self._bus.request("board_pdf_done", {"ok": False, "error": failed} if phone else False)

    def clear_board(self) -> None:
        self._state.feed("board", None)
        self._bus.request("board_cleared")  # nothing on it: no lesson going on

    def _modes_store(self):
        from abdoh.modes.store import ModesStore

        return ModesStore(self._cfg.app_dir / "modes.yaml")

    def _screens(self):
        if self._displays is None:
            from abdoh.displays import Displays

            self._displays = Displays(self._cfg.app_dir / "displays.json")
        return self._displays

    def modes(self) -> dict:
        """Your modes, the templates, which one is on, and what the editor offers: your
        screens, your speakers and the icons."""
        from abdoh.modes.model import ICONS, ModesFileError
        from abdoh.modes.store import TEMPLATES

        result = {
            "ok": True,
            "modes": [],
            "templates": TEMPLATES,
            "current": self._state.snapshot_mode(),
            "displays": self._display_list(),
            "outputs": self._output_names(),
            "icons": list(ICONS),
            "roles": self._role_names(),
            "starts": self._starts("mode"),
        }
        try:
            result["modes"] = self._modes_store().forms()
        except ModesFileError as e:
            result.update(ok=False, error=str(e))
        return result

    def save_mode(self, mode, old_name=None) -> dict:
        from abdoh.modes.model import ModesFileError

        try:
            saved = self._modes_store().save(mode, old_name or None)
        except ModesFileError as e:
            return {"ok": False, "error": str(e)}
        from abdoh.modes.model import as_form

        self._renamed("list.modes", old_name, saved.name)
        return {"ok": True, "mode": as_form(saved)}

    def delete_mode(self, name) -> dict:
        from abdoh.modes.model import ModesFileError

        try:
            undo = self._delete_from(
                self._modes_store(), str(name), lambda: self._keys_of("list.modes")
            )
        except ModesFileError as e:
            return {"ok": False, "error": str(e)}
        self._keys_of("list.modes")
        return {"ok": True, "undo": undo}

    def activate_mode(self, name) -> None:
        """Switch a mode on (on Abdoh's own thread: screens can take a second)."""
        self._bus.request("mode", str(name))

    def end_mode(self) -> None:
        """Back to normal."""
        self._bus.request("mode", "")

    def _display_list(self) -> list[dict]:
        try:
            found = self._screens().all()
        except Exception:
            log.exception("Couldn't list the screens")
            return []
        return [
            {
                "id": d.id, "number": d.number, "label": d.label, "name": d.name,
                "nickname": d.nickname, "active": d.active, "internal": d.internal,
                "primary": d.primary, "rect": list(d.rect) if d.rect else None,
            }
            for d in found
        ]  # fmt: skip

    def _output_names(self) -> list[str]:
        from abdoh.computer import short_output_name

        audio = self._audio
        if audio is None:
            from abdoh import winaudio as audio
        try:
            return [short_output_name(o.name) for o in audio.outputs()]
        except Exception:
            return []

    def displays(self) -> dict:
        return {"displays": self._display_list()}

    def rename_display(self, display_id, nickname) -> dict:
        self._screens().rename(str(display_id), str(nickname or ""))
        return self.displays()

    def reorder_displays(self, ids) -> dict:
        self._screens().renumber([str(i) for i in ids or []])
        return self.displays()

    def identify_displays(self) -> None:
        """Show each screen's number on it for a few seconds."""
        if self._window is not None and hasattr(self._window, "identify"):
            self._window.identify(self._display_list())

    # ----- settings and permissions -----

    def settings(self) -> dict:
        cfg = self._config()
        return {"settings": settings_view(cfg), "restart": self._restart_needed(cfg)}

    def save_settings(self, changes) -> dict:
        """Save changed settings (shaped like config.yaml) and use them right away."""
        try:
            cfg = _save_settings(self._cfg.app_dir, changes)
        except SettingsError as e:
            return {"ok": False, "error": str(e)}
        if (
            self._window is not None
            and hasattr(self._window, "set_theme")
            and "theme" in (changes or {})
        ):
            self._window.set_theme(cfg.theme)
        self._bus.request("settings_changed")
        for key in changes or {}:  # the phone's Settings follow; this page has it already
            told = {"key": key, "from": "window"}
            if key == "theme":
                told["value"] = cfg.theme
            self._bus.emit("setting_changed", told)
        return {"ok": True, "settings": settings_view(cfg), "restart": self._restart_needed(cfg)}

    def set_munsit_key(self, key) -> dict:
        """Save the Munsit key (Arabic speech in CNTXT AI's cloud) in .env ("" removes it)."""
        from abdoh.config import MUNSIT_KEY, save_api_key

        key = str(key or "").strip()
        if key and (len(key) < 8 or any(c.isspace() for c in key)):
            return {"ok": False, "error": "That doesn't look like a Munsit key."}
        try:
            save_api_key(self._cfg.env_path, key, MUNSIT_KEY)
        except OSError as e:
            log.warning("Couldn't save the Munsit key: %s", e)
            return {"ok": False, "error": f"Couldn't save the key: {e.strerror or e}."}
        cfg = self._config()
        return {"ok": True, "settings": settings_view(cfg), "restart": self._restart_needed(cfg)}

    def models(self) -> dict:
        """Settings → Advanced: the speech models for your languages, the one in use, and how a
        switch is going."""
        from abdoh.models import listing

        daemon = self._daemon
        switch = getattr(daemon, "model_switch", None)
        return listing(
            self._config(),
            getattr(daemon, "transcriber", None),
            switch.status if switch is not None else None,
        )

    def microphones(self) -> dict:
        """The microphones connected right now, and the chosen one ("" = the default). When the
        chosen one isn't connected, `using` names the one Abdoh listens with instead."""
        from abdoh.audio.mic import same_name

        try:
            if self._list_mics is None:
                self._list_mics = _connected_mics
            devices = self._list_mics()
        except Exception:
            log.warning("Couldn't list the microphones", exc_info=True)
            devices = []
        current = self._config().mic_device
        result = {"devices": devices, "current": current}
        if current:
            match = next((d for d in devices if same_name(d["name"], current)), None)
            if match is not None:
                result["current"] = match["name"]  # a name saved cut short: the full one
            elif devices:
                default = next((d for d in devices if d["default"]), None)
                result["using"] = default["name"] if default else ""
        return result

    def mic_level(self):
        """How loud the microphone is right now (0 to 32768), or None if it isn't open."""
        return self._daemon.mic_level() if self._daemon is not None else None

    def _mic_endpoint(self):
        if self._audio is None:
            from abdoh import winaudio

            self._audio = winaudio
        return self._audio.microphone(self._config().mic_device)

    def mic_volume(self) -> dict:
        """The microphone's volume in Windows (0 to 100) and whether it's muted there."""
        try:
            mic = self._mic_endpoint()
            return {"ok": True, "name": mic.name, "volume": mic.volume(), "muted": mic.muted()}
        except Exception as e:
            log.debug("Couldn't read the microphone's volume: %s", e)
            return {"ok": False}

    def fix_mic_volume(self) -> dict:
        """Unmute the microphone in Windows and turn it up, so Abdoh hears you clearly."""
        try:
            mic = self._mic_endpoint()
            mic.set_muted(False)
            mic.set_volume(MIC_VOLUME)
        except Exception as e:
            log.warning("Couldn't change the microphone's volume: %s", e)
            return {"ok": False, "error": "Couldn't change it. Try Windows' sound settings."}
        return self.mic_volume()

    def voices(self) -> dict:
        """The installed voices to choose from, and the chosen one ("" = the default)."""
        if self._list_voices is None:
            from abdoh.speech.tts import windows_voices

            self._list_voices = windows_voices
        return {"voices": self._list_voices(), "current": self._config().tts_voice}

    def test_voice(self, language="") -> bool:
        """Say a short sample in a language's voice ("en", "de", "ar"; "" for English). Returns
        once it has been said (the page's Test buttons wait); False if one was already
        playing."""
        from abdoh.daemon import SAMPLES

        language = str(language or "")
        daemon = self._daemon
        if daemon is None:
            self._bus.request("say_sample", SAMPLES.get(language))
            return True
        return daemon.speak_sample(language=language if language in SAMPLES else "")

    def say_again(self, text: str) -> bool:
        """A reply's "Say it again" button. False while Abdoh is busy with something else."""
        daemon, text = self._daemon, str(text or "").strip()
        return bool(text and daemon is not None and daemon.say_again(text))

    def show_drawing(self) -> bool:
        """Settings -> Show me: Abdoh draws a few marks on the screen you're using (story 271)."""
        daemon = self._daemon
        if daemon is None:
            self._bus.request("show_drawing", None)
            return True
        return daemon.show_drawing()

    def munsit_voices(self) -> dict:
        """Munsit's Arabic voices, for Settings → Voice (asked once, then kept)."""
        from abdoh.speech.munsit_voice import MunsitVoiceError, list_voices

        key = self._config().munsit_api_key
        if not key:
            return {"ok": False, "error": "Save your Munsit key first.", "voices": []}
        if getattr(self, "_munsit_voices", None) is None:
            try:
                self._munsit_voices = list_voices(key)
            except MunsitVoiceError as e:
                log.warning("Couldn't list Munsit's voices: %s", e)
                return {"ok": False, "error": "Couldn't reach Munsit.", "voices": []}
        return {"ok": True, "voices": self._munsit_voices}

    # ----- your voice check: the wake word only counts in your voice -----

    def voice_check(self) -> dict:
        if self._daemon is None:  # still loading its models: ask again in a moment
            return {"starting": True, "possible": False, "active": False, "recorded": 0}
        return self._daemon.voice_status()

    def record_voice(self, kind, number=1) -> dict:
        """Record once for the voice check: "phrase" (the wake word) or "talk" (20 s)."""
        if self._daemon is None:
            return {"ok": False, "error": "Abdoh is still starting."}
        return self._daemon.record_voice(str(kind), int(number or 1))

    def train_voice(self) -> dict:
        if self._daemon is None:
            return {"ok": False, "error": "Abdoh is still starting."}
        return self._daemon.train_voice()

    def forget_voice(self) -> dict:
        if self._daemon is not None:
            self._daemon.forget_voice()
        return self.voice_check()

    def _login(self):
        if self._autostart is None:
            from abdoh import autostart

            self._autostart = autostart
        return self._autostart

    def login_item(self) -> dict:
        """Does Abdoh start when you sign in to your computer?"""
        try:
            return {"ok": True, "on": bool(self._login().is_installed())}
        except Exception as e:
            log.warning("Couldn't check start at login", exc_info=True)
            return {"ok": False, "on": False, "error": str(e)}

    def set_login_item(self, on) -> dict:
        try:
            message = self._login().install() if on else self._login().uninstall()
        except Exception as e:
            log.exception("Couldn't change start at login")
            return {"ok": False, "error": f"Couldn't change it: {e}"}
        return {"ok": True, "on": bool(on), "message": message}

    def pick_folder(self):
        """Let you choose a folder (for the folders Claude may use). None if cancelled."""
        if self._window is None:
            return None
        return self._window.pick_folder()

    def open_sent(self, name, folder=False) -> dict:
        """Open a file you sent from the window (its name in the conversation), or show it in
        its folder."""
        path = self._sent.get(str(name or ""))
        if path is None or not path.is_file():
            return {"ok": False, "error": SENT_FILE_GONE}
        if folder:
            self._reveal_path(path)
        else:
            self._open_path(str(path))
        return {"ok": True}

    def _phone_file(self, name) -> Path | None:
        """A file the phone sent (in Downloads › From your phone), by its name, or None."""
        from abdoh.phone.files import clean_name, upload_folder

        name = str(name or "")
        if not name or clean_name(name) != name:
            return None
        path = upload_folder(self._config()) / name
        return path if path.is_file() else None

    def open_phone_file(self, name) -> dict:
        """Open a file the phone sent (the conversation's file chip)."""
        path = self._phone_file(name)
        if path is None:
            return {"ok": False, "error": PHONE_FILE_GONE}
        self._open_path(str(path))
        return {"ok": True}

    def show_phone_file(self, name) -> dict:
        """Show a file the phone sent in its folder, selected."""
        path = self._phone_file(name)
        if path is None:
            return {"ok": False, "error": PHONE_FILE_GONE}
        self._reveal_path(path)
        return {"ok": True}

    def _ai_picture(self, path) -> Path | None:
        """A picture made by AI, only from where they're kept (Pictures, Abdoh)."""
        from abdoh.claude.code import user_folders
        from abdoh.pictures import AI_FOLDER

        folder = (user_folders()["Pictures"] / AI_FOLDER).resolve()
        try:
            found = Path(str(path or "")).resolve()
        except (OSError, ValueError):
            return None
        return found if found.parent == folder and found.is_file() else None

    def open_ai_picture(self, path) -> dict:
        """The board's Open: a picture made by AI, in the Photos app (or what opens pictures)."""
        found = self._ai_picture(path)
        if found is None:
            return {"ok": False, "error": AI_PICTURE_GONE}
        self._open_path(str(found))
        return {"ok": True}

    def show_ai_picture(self, path) -> dict:
        """The board's Show in folder: Pictures, Abdoh, with the picture selected."""
        found = self._ai_picture(path)
        if found is None:
            return {"ok": False, "error": AI_PICTURE_GONE}
        self._reveal_path(found)
        return {"ok": True}

    def open_folder(self, which) -> bool:
        """Open Abdoh's data folder ("data": settings and commands) or its log folder."""
        cfg = self._config()
        folders = {"data": cfg.app_dir, "logs": cfg.resolve(cfg.log_file).parent}
        if which not in folders:
            return False
        self._open_path(folders[which])
        return True

    # ----- the Catalog: everything Abdoh can do (abdoh/catalog.py) -----

    def catalog(self) -> dict:
        from abdoh import catalog

        return catalog.catalog(self._config())

    # ----- Codoh: optional connector to the standalone Codoh app -----

    def _codoh_bridge(self):
        if self._codoh_bridge_client is not None:
            return self._codoh_bridge_client
        daemon_bridge = getattr(self._daemon, "codoh_bridge", None)
        if daemon_bridge is not None:
            return daemon_bridge
        from abdoh.codoh_bridge import CodohBridge

        self._codoh_bridge_client = CodohBridge()
        return self._codoh_bridge_client

    def codoh_link_state(self) -> dict:
        """Connection status for the standalone Codoh coding app (Settings → Codoh)."""
        return self._codoh_bridge().status()

    def open_codoh(self, chat="") -> dict:
        """Focus standalone Codoh (or launch it if installed)."""
        ok = bool(self._codoh_bridge().open_app(str(chat or "")))
        if ok:
            return {"ok": True}
        return {"ok": False, "error": "Codoh isn't installed on this computer."}

    # Codex, which runs coding and file tasks on the ChatGPT plan (codex_setup.py)

    def _codex(self):
        from abdoh_core.ai.agents import codex_setup

        return codex_setup.shared(self._cfg.app_dir)

    def codex_status(self) -> dict:
        """{state: checking, missing, downloading, signed_out, signing_in, ready or failed,
        progress, error, url, plan, email, version}"""
        return self._codex().status()

    def codex_setup(self) -> dict:
        """Download Codex if it isn't there, then sign it in to ChatGPT if it isn't."""
        return self._codex().setup()

    def codex_sign_in(self) -> dict:
        return self._codex().sign_in()

    def codex_cancel(self) -> dict:
        return self._codex().cancel()

    def codex_sign_out(self) -> dict:
        return self._codex().sign_out()

    # ----- your Gemini plan, through Antigravity -----

    def _agy(self):
        from abdoh_core.ai.agents import agy_setup

        return agy_setup.shared(self._cfg.app_dir)

    def gemini_status(self) -> dict:
        """{state: checking, missing, installing, signed_out, signing_in, ready or failed,
        error, version, note}. Signed in (or out) since the last time: Abdoh reconnects."""
        status = self._agy().status()
        ready = status["state"] == "ready"
        before, self._gemini_ready = getattr(self, "_gemini_ready", None), ready
        if before is not None and before != ready and status["state"] != "checking":
            self.refresh_claude()
        return status

    def gemini_setup(self) -> dict:
        """Install Antigravity if it isn't there, then sign in to Google if it isn't."""
        return self._agy().setup()

    def gemini_sign_in(self) -> dict:
        return self._agy().sign_in()

    def gemini_cancel(self) -> dict:
        return self._agy().cancel()

    def gemini_sign_out(self) -> dict:
        return self._agy().sign_out()

    def window_focused(self, focused) -> None:
        """Whether Abdoh's window currently has focus."""
        self._bus.request("window_focused", bool(focused))

    # ----- Abdoh's own browser and the routines (ABDOH_EPIC_16.md) -----

    # ----- your pages (ABDOH_EPIC_29.md) -----

    def _pages_desk(self):
        """The same ones Abdoh has, also while it's still starting."""
        if self._desk is None:
            from abdoh.pages.desk import PagesDesk
            from abdoh.pages.live import LivePages

            live = LivePages.of(self._cfg.app_dir)
            if not live.connected:  # Abdoh is still starting; it connects it again, with its AI
                live.connect(self._bus.emit)
            self._desk = PagesDesk(
                live,
                send=lambda text: self._bus.request("text", text),
                allowed=lambda: self._config().claude.allow_pages,
            )
        return self._desk

    def pages(self, what, *args) -> dict:
        """One of pages/desk.PagesDesk's calls: pages("get", id), pages("change", id, ops)..."""
        return self._pages_desk().run(what, args)

    def pages_pick_picture(self) -> dict:
        """A picture of yours for a page, from Windows' file picker. {"ok": False}: closed."""
        chosen = self._window.pick_files("", False) if self._window is not None else []
        if not chosen:
            return {"ok": False}
        return self._pages_desk().add_file(chosen[0])

    def pages_save(self, page_id, cards=None) -> dict:
        """A page as a file in Documents\\Abdoh\\Pages, and opened: a PDF of `cards` (the page as
        it's shown), or Markdown."""
        from abdoh.board_pdf import BoardPdfError, boards_folder, file_name, save

        told = self._pages_desk().text(page_id)
        if not told["ok"]:
            return told
        folder = boards_folder().parent / "Pages"
        try:
            if cards:
                path = save([str(c) for c in cards], told["title"], folder=folder, kind="Abdoh")
            else:
                folder.mkdir(parents=True, exist_ok=True)
                path = folder / (file_name(told["title"]).removesuffix(".pdf") + ".md")
                path.write_text(f"# {told['title']}\n\n{told['text']}\n", encoding="utf-8")
        except BoardPdfError as e:
            return {"ok": False, "error": str(e), "print": "folder" not in str(e)}
        except OSError:
            log.exception("A page couldn't be saved as a file")
            return {"ok": False, "error": "The file couldn't be saved in Documents."}
        self._open_path(str(path))
        return {"ok": True, "path": str(path)}

    def _browser(self):
        return self._running().browser_manager()

    def _routines(self):
        return self._running().routines_store()

    def browser_status(self) -> dict:
        st = self._browser().status()
        st["enabled"] = bool(self._config().claude.allow_browser)
        st["installing"] = self._installing
        return st

    def browser_open(self, url="") -> dict:
        """Open Abdoh's window (at `url`); the first time also turns the browser on."""
        res = self._running().open_browser(str(url or "").strip())
        out = {k: v for k, v in res.items() if k in ("ok", "error", "needs_download", "site")}
        out["status"] = self.browser_status()
        return out

    def browser_install(self) -> dict:
        """Download Chromium (only needed without Edge or Chrome); progress comes as
        browser_install events."""
        if self._installing:
            return {"ok": True, "started": False}
        self._installing = True

        def run() -> None:
            try:
                res = self._browser().backend.install_chromium(
                    lambda line: self._bus.emit("browser_install", {"line": line[-160:]})
                )
            except Exception as e:
                res = {"ok": False, "error": str(e)}
            self._installing = False
            self._bus.emit("browser_install", {"done": True, **res})
            self._bus.emit("browser_status", self.browser_status())

        threading.Thread(target=run, daemon=True, name="abdoh-browser-install").start()
        return {"ok": True, "started": True}

    def browser_sites(self) -> list[dict]:
        return [s.to_dict() for s in self._browser().vault.list_sites()]

    def browser_set_trust(self, site_id, trust) -> dict:
        try:
            site = self._browser().vault.set_trust(str(site_id or ""), str(trust or ""))
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        return (
            {"ok": True, "site": site.to_dict()}
            if site
            else {"ok": False, "error": "No such site."}
        )

    def browser_rename_site(self, site_id, name) -> dict:
        return self._running().rename_site(str(site_id or ""), str(name or ""))

    def browser_clear_session(self, site_id) -> dict:
        return {"ok": self._browser().clear_session(str(site_id or ""))}

    def browser_remove_site(self, site_id) -> dict:
        return {"ok": self._running().remove_site(str(site_id or ""))}

    def routines_list(self) -> list[dict]:
        from abdoh.routines import describe_schedule

        out = []
        for r in self._routines().list_routines():
            row = {**r.to_dict(), "schedule_label": describe_schedule(r.schedule)}
            if r.kind == "task":  # its last report, and what waits for the user (story 331)
                reports = self._routines().load_state(r.id).reports
                row["last_report"] = reports[-1] if reports else None
                row["held"] = self._running().held_for(r.id)
            out.append(row)
        return out

    def routine_decide(self, routine_id, approve=True, which=None) -> dict:
        """Do (`approve`) or drop what a task routine holds for the user's OK: all, or
        `which` (numbers from 1)."""
        rid = str(routine_id or "")
        if self._routines().get(rid) is None:
            return {"ok": False, "said": "No such routine."}
        numbers = [int(n) for n in which or [] if str(n).isdigit()]
        return {"ok": True, "said": self._running().decide_held(rid, bool(approve), numbers)}

    def routine_open_report(self, routine_id) -> dict:
        """Open a task routine's last report (a Markdown file)."""
        rid = str(routine_id or "")
        if self._routines().get(rid) is None:
            return {"ok": False, "error": "No such routine."}
        reports = self._routines().load_state(rid).reports
        path = Path(reports[-1]["file"]) if reports and reports[-1].get("file") else None
        if path is None or not path.is_file():
            return {"ok": False, "error": "Its report isn't there any more."}
        _open_path(path)
        return {"ok": True}

    def routine_schedules(self, connector=False) -> list[dict]:
        """The edit dialog's "How often" list (story 251); a connector check's starts at every
        5 minutes (story 298)."""
        from abdoh.routines import CONNECTOR_SCHEDULE_CHOICES, SCHEDULE_CHOICES

        choices = CONNECTOR_SCHEDULE_CHOICES if connector else SCHEDULE_CHOICES
        return [{"value": v, "label": label} for v, label in choices]

    def wakeup(self, what, wakeup_id="", fields=None) -> dict:
        """Wake-up calls: the list, a new or changed one, "I'm up", ... (WakeCalls.do)."""
        wake = getattr(self._daemon, "wake", None)
        if wake is None:
            return {"ok": False, "error": "Wake-up calls aren't available right now."}
        return wake.do(str(what or ""), str(wakeup_id or ""), dict(fields or {}))

    def routine_edit(self, routine_id, changes=None) -> dict:
        """Change a routine's name, what it watches, schedule, notes or downloads folder."""
        return self._running().edit_routine(str(routine_id or ""), dict(changes or {}))

    def routine_pick_folder(self) -> str:
        return self.pick_folder() or ""

    def routine_add(self, what, sources=None, fields=None) -> dict:
        """A new routine; `fields`: name, schedule, notes, save_to, as in routine_edit."""
        what = " ".join(str(what or "").split())
        if not what:
            return {"ok": False, "error": "Say what the routine should keep track of."}
        sources = [str(s).strip() for s in sources or [] if str(s).strip()]
        vault = self._browser().vault
        if any(s.startswith("browser:") and vault.get(s[8:]) is None for s in sources):
            return {"ok": False, "error": "That site isn't in Abdoh's browser any more."}
        return self._running().add_routine(what, sources, dict(fields or {}))

    def routine_run(self, routine_id) -> dict:
        rid = str(routine_id or "")
        if self._routines().get(rid) is None:
            return {"ok": False, "error": "No such routine."}
        self._running().run_routine_now(rid)
        return {"ok": True}

    def _routine_status(self, routine_id, status: str) -> dict:
        r = self._routines().set_status(str(routine_id or ""), status)
        if r is None:
            return {"ok": False, "error": "No such routine."}
        self._running()._routines_changed()
        return {"ok": True, "routine": r.to_dict()}

    def routine_pause(self, routine_id) -> dict:
        return self._routine_status(routine_id, "paused")

    def routine_resume(self, routine_id) -> dict:
        return self._routine_status(routine_id, "active")

    def routine_delete(self, routine_id) -> dict:
        ok = self._running().delete_routine(str(routine_id or ""))
        self._running()._routines_changed()
        return {"ok": ok}

    def browser_deadlines(self, days=14) -> list[dict]:
        return self._routines().all_upcoming_deadlines(days=int(days or 14))

    def browser_pending_approval(self) -> dict | None:
        return self._running().browser_waiting()

    def browser_approve(self, approve=True) -> dict:
        return self._running().approve_browser_action(bool(approve))

    # ----- Abdoh's log (Settings → Advanced → Log) -----

    def logs(self, problems=False, search="", limit=400) -> dict:
        """The log's latest entries, newest first: today's and yesterday's."""
        from abdoh import logs

        path = logs.log_path(self._cfg)  # the file Abdoh writes now (changing it needs a restart)
        try:
            entries = logs.read_entries(path)
        except Exception as e:
            log.exception("Couldn't read the log")
            return {"ok": False, "error": f"Couldn't read the log: {e}", "entries": []}
        found = logs.pick(entries, problems=bool(problems), search=str(search or ""))
        found = found[-max(1, min(int(limit or 400), 2000)) :]
        return {
            "ok": True,
            "entries": [logs.for_page(e) for e in reversed(found)],
            "total": len(entries),
            "problems": sum(1 for e in entries if e.problem),
            "path": str(path),
        }

    def open_log(self) -> bool:
        """Open today's log file in the editor Windows picks for it."""
        from abdoh import logs

        path = logs.log_path(self._cfg)
        if not path.exists():
            return False
        self._open_path(path)
        return True

    # ----- Abdoh from your phone (abdoh/phone, ABDOH_EPIC_10.md) -----

    def _tailscale(self):
        if getattr(self, "_tailscale_cli", None) is None:
            from abdoh_core.phone.tailscale import Tailscale

            self._tailscale_cli = Tailscale(https_port=443)
        return self._tailscale_cli

    def _phones(self):
        """The paired phones: the running page's (it holds the pairing code), or the file."""
        service = getattr(self._daemon, "phone", None)
        if service is not None:
            return service.phones
        from abdoh.phone.devices import FILE, Phones

        return Phones(self._cfg.app_dir / FILE)

    def phone_state(self) -> dict:
        """Settings → Phone: the switch, Tailscale's state, the paired phones."""
        from abdoh_core.phone.tailscale import DOWNLOAD

        cfg = self._config()
        service = getattr(self._daemon, "phone", None)
        return {
            "on": cfg.phone,
            "running": service is not None,
            "port": cfg.phone_port,
            "error": getattr(self._daemon, "phone_error", "") if cfg.phone else "",
            "tailscale": self._tailscale().state(cfg.phone_port),
            "phones": self._phones().list(),
            "download": DOWNLOAD,
        }

    def phone_share(self) -> dict:
        """Share the phone page in your Tailscale network (tailscale serve)."""
        result = self._tailscale().share(self._config().phone_port)
        return {**result, "state": self.phone_state()}

    def phone_unshare(self) -> dict:
        return {"ok": self._tailscale().unshare()}

    def phone_pair(self) -> dict:
        """A one-time pairing link for a new phone, and its QR code (SVG)."""
        from abdoh_core.phone.devices import CODE_SECONDS
        from abdoh_core.phone.http_base import qr_svg

        service = getattr(self._daemon, "phone", None)
        if service is None:
            return {"ok": False, "error": "Turn on “Use Abdoh from your phone” first."}
        tailscale = self._tailscale().state(self._config().phone_port)
        if not tailscale["address"] or not tailscale["shared"]:
            return {"ok": False, "error": "Finish the Tailscale steps above first."}
        code = service.phones.new_code()
        url = f"{tailscale['address']}/#pair={code}"
        qr = qr_svg(url)
        return {"ok": True, "url": url, "code": code, "qr": qr, "minutes": CODE_SECONDS // 60}

    def phone_remove(self, phone_id) -> dict:
        phones = self._phones()
        return {"ok": phones.remove(str(phone_id)), "phones": phones.list()}

    def phone_forget_where(self, phone_id) -> dict:
        """Settings, Phone: "Forget where it was" (find my phone, story 176)."""
        phones = self._phones()
        return {"ok": phones.set_where(str(phone_id), None), "phones": phones.list()}

    def open_power_settings(self) -> None:
        """Windows' power and sleep settings: a laptop that sleeps can't answer the phone."""
        self._open_path("ms-settings:powersleep")

    def open_sound_settings(self) -> None:
        """Windows' sound settings, where a muted microphone can be turned on."""
        self._open_path("ms-settings:sound")

    def open_mic_privacy(self) -> None:
        """Windows' microphone privacy page: with "Let desktop apps access your microphone"
        off, Abdoh gets only silence."""
        self._open_path("ms-settings:privacy-microphone")

    # ----- Claude: your own account or API key -----

    def _claude(self):
        if self._claude_setup is None:
            from abdoh.claude import setup

            self._claude_setup = setup
        return self._claude_setup

    def claude_status(self) -> dict:
        """Is Claude Code installed and signed in (and with which plan), or is there a key?"""
        return self._claude().claude_state(self._config())

    def _claude_action(self, action, *args, refresh: bool = False) -> dict:
        try:
            note = action(*args)
        except self._claude().SetupError as e:
            return {"ok": False, "error": str(e)}
        except OSError as e:
            log.warning("An AI setting couldn't be changed: %s", e)
            return {"ok": False, "error": f"That didn't work: {e.strerror or e}."}
        if refresh:
            self.refresh_claude()
        return {"ok": True, "note": note} if isinstance(note, str) and note else {"ok": True}

    # ----- smart lamps -----

    def _lamp_list(self):
        if self._lamps is None:
            from abdoh.lights import Lamps

            self._lamps = Lamps(self._cfg.app_dir / "lamps.json")
        return self._lamps

    def lamps(self) -> dict:
        """Your lamps (with what each can do), and the colours, whites and scenes there are
        (the lamp pickers in commands and modes)."""
        from abdoh.lights import options

        return {"lamps": [vars(lamp) for lamp in self._lamp_list().all()], "options": options()}

    def lamp_states(self) -> dict:
        """The Lamps page: each lamp and how it is right now."""
        from abdoh.lights import options

        return {"lamps": self._lamp_list().states(), "options": options()}

    # ----- described in your own words (commands/describe.py) -----

    def describe(self, kind, text, now=None) -> dict:
        """A command or a mode from your own words, to look at in its editor. Nothing is saved."""
        from abdoh.commands.describe import NO_AI, describe

        brain = getattr(getattr(self._daemon, "router", None), "brain", None)
        ask = getattr(self._daemon, "ask_quick", None)
        if ask is None or brain is None:
            return {"ok": False, "error": NO_AI}
        kind = "mode" if kind == "mode" else "command"
        return describe(kind, text, ask, self._what_you_have(), now, self._config().allow_run)

    def when_words(self, text, about=None) -> dict:
        """The day meant by words the date field (when.js) can't read."""
        from abdoh_core import when_words

        a = about if isinstance(about, dict) else {}
        ask = getattr(self._daemon, "ask_quick", None) if self._config().dates_with_ai else None
        return when_words.ask(text, a.get("now") or "", bool(a.get("day")), bool(a.get("past")),
                              ask)  # fmt: skip

    def _what_you_have(self) -> dict[str, list[str]]:
        """Names the AI can use in a draft."""
        have = self.everything()
        screens = [f"{d['number']} ({d.get('nickname') or d['label']})"
                   for d in self._display_list()]  # fmt: skip
        apps = getattr(getattr(self._running().router, "computer", None), "apps", None)
        return {
            "lamps": have["lamps"], "modes": have["modes"], "roles": have["roles"],
            "screens": screens, "speakers": self._output_names(),
            "apps": (apps.names() if apps is not None else [])[:200],
        }  # fmt: skip

    # ----- Ctrl+K (web/everything.js) -----

    def everything(self) -> dict:
        """What Ctrl+K finds besides the pages. Nothing here waits for the network."""
        from abdoh.commands.store import CommandsFileError
        from abdoh.modes.model import ModesFileError
        from abdoh.self_settings import KNOBS

        try:
            commands = [{"name": c["name"], "trigger": c["triggers"][0]}
                        for c in self._store().load()]  # fmt: skip
        except CommandsFileError:
            commands = []
        try:
            modes = [m["name"] for m in self._modes_store().forms()]
        except ModesFileError:
            modes = []
        acting = getattr(self._daemon, "acting", None)
        role = getattr(acting, "current", None)
        return {
            "commands": commands,
            "modes": modes,
            "mode": self._state.snapshot_mode(),
            "roles": self._role_names(),
            "role": role.name if role is not None else "",
            "lamps": [lamp.name for lamp in self._lamp_list().all()],
            "settings": [{"label": k.label, "section": k.section, "help": k.help, "page": k.page}
                         for k in KNOBS if not k.key.endswith("_hours_on")],
        }  # fmt: skip

    def run_command(self, name) -> None:
        """One of your commands, by its name."""
        self._bus.request("command", str(name or ""))

    # ----- the cards on Home (web/cards.js) -----

    def timers(self) -> list[dict]:
        """The running timers and reminders, soonest first."""
        alarms = getattr(self._daemon, "alarms", None)
        return list(alarms()) if alarms is not None else []

    def cancel_timer(self, key) -> bool:
        cancel = getattr(self._daemon, "cancel_alarm", None)
        return bool(cancel is not None and cancel(str(key or "")))

    def more_time(self, key) -> bool:
        more = getattr(self._daemon, "more_time", None)
        return bool(more is not None and more(str(key or "")))

    def media(self, key) -> bool:
        """The music card's buttons: a media or volume key."""
        from abdoh.phone.hub import MEDIA

        if key not in MEDIA:
            return False
        self._bus.request("phone_control", {"kind": "media", "value": key})
        return True

    def set_lamp(self, which, how) -> dict:
        """Change a lamp now, from the Lamps page ("Desk lamp", "40%")."""
        from abdoh.commands.actions import ActionError

        try:
            self._lamp_list().set(str(which or "all"), str(how or ""))
        except ActionError as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True}

    def try_lamp(self, which, how) -> dict:
        """Show a lamp setting for a few seconds, from the lamp dialog ("Desk lamp", "party
        fast 60%"); then the lamps go back as they were."""
        return self._lamp_action(self._lamp_list().preview, str(which or "all"), str(how or ""))

    def find_lamps(self) -> dict:
        """Look for WiZ lamps on your network (a couple of seconds)."""
        try:
            found = self._lamp_list().find_new()
        except Exception:
            log.warning("Couldn't look for lamps", exc_info=True)
            return {"ok": False, "error": "Couldn't look for lamps on your network."}
        return {"ok": True, **self.lamps(), "lamps": [vars(lamp) for lamp in found]}

    def rename_lamp(self, mac, name) -> dict:
        return self._lamp_action(self._lamp_list().rename, str(mac), str(name))

    def blink_lamp(self, mac) -> dict:
        return self._lamp_action(self._lamp_list().blink, str(mac))

    def forget_lamp(self, mac) -> dict:
        return self._lamp_action(self._lamp_list().forget, str(mac))

    def _lamp_action(self, action, *args) -> dict:
        from abdoh.commands.actions import ActionError

        try:
            action(*args)
        except ActionError as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True, **self.lamps()}

    def connectors(self) -> dict:
        """Your claude.ai connectors (Gmail, Google Calendar, ...) and which ones Claude may use."""
        try:
            return self._claude().connectors(self._config())
        except Exception:
            log.warning("Couldn't list the connectors", exc_info=True)
            return {"available": False, "reason": "Couldn't check your connectors."}

    def install_claude(self) -> dict:
        """Run Anthropic's installer for Claude Code in a window you can watch."""
        return self._claude_action(self._claude().install_claude_code)

    def _claude_code(self):
        return self._claude().find_claude_code(self._config().claude.code_path)

    def claude_sign_in(self) -> dict:
        """Start Claude Code's own sign-in (in the background): it opens your browser. The
        link comes back too, in case the browser didn't open."""
        exe = self._claude_code()
        if not exe:
            return {"ok": False, "error": "Install Claude Code first."}
        try:
            url = self._claude().sign_in(exe)
        except self._claude().SetupError as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True, "url": url or ""}

    def claude_sign_out(self) -> dict:
        exe = self._claude_code()
        if not exe:
            return {"ok": False, "error": "Claude Code isn't installed."}
        return self._claude_action(self._claude().sign_out, exe, refresh=True)

    def set_api_key(self, key) -> dict:
        """Save your own Anthropic API key on this computer ("" removes it)."""
        return self._claude_action(
            self._claude().set_api_key, self._config(), str(key or ""), refresh=True
        )

    def set_openrouter_key(self, key) -> dict:
        """Save your own OpenRouter key on this computer ("" removes it)."""
        return self._claude_action(
            self._claude().set_openrouter_key, self._config(), str(key or ""), refresh=True
        )

    def set_gemini_key(self, key) -> dict:
        """Save your own Gemini API key on this computer ("" removes it)."""
        return self._claude_action(
            self._claude().set_gemini_key, self._config(), str(key or ""), refresh=True
        )

    def gemini_models(self) -> dict:
        """The Gemini models: your plan's (Antigravity's) and your key's."""
        return self._claude().gemini_models(self._config())

    def claude_models(self, which="code") -> dict:
        """Claude's models and their efforts: your plan's, or your API key's ("api")."""
        return self._claude().claude_models(self._config(), "api" if which == "api" else "code")

    def openrouter_models(self) -> dict:
        """The models on OpenRouter (its public list), to pick one in Settings."""
        return self._claude().openrouter_models()

    def openrouter_pictures(self) -> dict:
        """The picture models, the chosen one's price, and the credit left."""
        return self._claude().openrouter_pictures(self._config())

    def picture_price(self, model) -> dict:
        return self._claude().picture_price(str(model or ""))

    def claude_test(self, which="") -> dict:
        """Ask the AI for one word, to check the connection: `which` account (code, api,
        openrouter, chatgpt, ...), or "" for the one that answers now."""
        return self._claude().check_connection(self._config(), str(which or ""))

    # ----- your ChatGPT plan (Sign in with ChatGPT) -----

    def chatgpt_connect(self) -> dict:
        """Start "Continue with ChatGPT": OpenAI's page opens in your browser. The link comes
        back too, in case the browser didn't open."""
        from abdoh.claude import chatgpt

        return chatgpt.connect(self._config(), open_browser=self._open_url)

    def chatgpt_progress(self) -> dict:
        """How the sign-in goes; once it's done, Abdoh reconnects."""
        from abdoh.claude import chatgpt

        return chatgpt.progress()

    def chatgpt_models(self) -> dict:
        """The models your ChatGPT plan may use here."""
        from abdoh.claude import chatgpt

        return chatgpt.models(self._config())

    def chatgpt_disconnect(self) -> dict:
        """Sign Abdoh out of ChatGPT: revoked at OpenAI, the tokens deleted here."""
        from abdoh.claude import chatgpt

        result = chatgpt.disconnect(self._config())
        self.refresh_claude()
        return result

    # ----- email (IMAP with an app password, story 183) -----

    def mail_state(self) -> dict:
        from abdoh.google import mailbox

        return mailbox.state(self._config())

    def mail_help(self, address="") -> dict:
        """As the address is typed: its provider and where to make an app password."""
        from abdoh.google import mailbox

        return mailbox.help_for(str(address or ""))

    def mail_connect(self, address="", password="", imap_host="", smtp_host="") -> dict:
        """Sign in to the mail servers with the app password; kept (encrypted) if it works."""
        from abdoh.google import mailbox

        return mailbox.connect(self._config(), address, password, imap_host, smtp_host)

    def mail_disconnect(self) -> dict:
        from abdoh.google import mailbox

        return mailbox.disconnect(self._config())

    # ----- calendar (Connect with Google, story 177) -----

    def google_state(self) -> dict:
        from abdoh.google import auth

        return auth.state(self._config())

    def google_connect(self) -> dict:
        """Start "Connect with Google": Google's page opens in your browser."""
        from abdoh.google import auth

        return auth.connect(self._config(), open_browser=self._open_url)

    def google_progress(self) -> dict:
        from abdoh.google import auth

        return auth.progress()

    def google_disconnect(self) -> dict:
        """Revoked at Google, the tokens deleted here."""
        from abdoh.google import auth

        return auth.disconnect(self._config())

    def google_send_without_asking(self, on) -> dict:
        return self.save_settings({"mail_send_without_asking": bool(on)})

    # ----- connectors: online services through MCP (ABDOH_EPIC_23.md, story 296) -----

    def _connectors(self):
        from abdoh.connectors import Connectors

        connectors = Connectors.of(self._cfg.app_dir)
        connectors.open_browser = self._open_url
        if connectors.changed is None:
            connectors.changed = lambda: self._bus.emit("connectors", None)
        return connectors

    def connectors_state(self) -> dict:
        """The Connectors page: what's connected (never a token) and what can be added."""
        return self._connectors().view()

    def connector_add(self, kind, fields=None) -> dict:
        """Connect one: a token checked at once, or a sign-in opened in the browser."""
        fields = fields if isinstance(fields, dict) else {}
        return self._connectors().add(
            str(kind or ""), token=str(fields.get("token") or ""),
            url=str(fields.get("url") or ""), name=str(fields.get("name") or ""),
            sign_in=str(fields.get("sign_in") or ""), **self._own_app(fields),
        )  # fmt: skip

    @staticmethod
    def _own_app(fields: dict) -> dict:
        """The app the user made at the service (LinkedIn): its id and secret."""
        return {k: str(fields.get(k) or "") for k in ("client_id", "client_secret")}

    def connector_reconnect(self, cid, fields=None) -> dict:
        """Sign in again, or a new token, at the same address."""
        fields = fields if isinstance(fields, dict) else {}
        return self._connectors().reconnect(str(cid or ""), str(fields.get("token") or ""),
                                            **self._own_app(fields))  # fmt: skip

    def connector_progress(self, cid) -> dict:
        return self._connectors().progress(str(cid or ""))

    def connector_cancel(self, cid) -> None:
        self._connectors().cancel(str(cid or ""))

    def connector_choices(self, cid, field, query="") -> dict:
        """What a watch's field can be (GitHub: your repositories), from the connector."""
        return self._connectors().choices(str(cid or ""), str(field or ""), str(query or ""))

    def connector_check(self, cid) -> dict:
        return self._connectors().check(str(cid or ""))

    def connector_disconnect(self, cid) -> dict:
        return {"ok": self._connectors().disconnect(str(cid or ""))}

    def connector_on(self, cid, on) -> dict:
        return {"ok": self._connectors().set_on(str(cid or ""), bool(on)) is not None}

    def connector_permission(self, cid, permission) -> dict:
        """From the page (the user's own choice): any permission. Abdoh's AI can only make one
        stricter without asking (story 297)."""
        done = self._connectors().set_permission(str(cid or ""), str(permission or ""))
        return {"ok": done is not None}

    def refresh_claude(self) -> None:
        """The connection changed (signed in, installed, key): Abdoh reconnects."""
        self._bus.request("settings_changed")

    # ----- updates -----

    def check_update(self, force=False) -> dict:
        """Is a newer Abdoh out? At most one check a day (unless force), and only if
        check_updates is on (or you pressed Check now)."""
        if not force and not self._config().check_updates:
            return {"available": False, "current": __version__}
        if self._check_for_update is None:
            from abdoh.updates import check_for_update

            self._check_for_update = check_for_update
        latest = self._check_for_update(force=bool(force))
        if not latest:
            return {"available": False, "current": __version__}
        return {"available": True, "current": __version__, **latest,
                "installing": self._update_job().status}  # fmt: skip

    def _update_job(self):
        if getattr(self, "_updater", None) is None:
            from abdoh.updates import Updater

            self._updater = Updater(
                on_status=lambda status: self._state.feed("update", status),
                on_ready=self._close_for_update,
            )
        return self._updater

    def install_update(self) -> dict:
        """Download the newer Abdoh and install it: the installer runs quietly after Abdoh
        closes, and the new Abdoh opens. Returns how it's going ({state, percent, error})."""
        check = self._check_for_update
        if check is None:
            from abdoh.updates import check_for_update as check
        latest = check(force=False)
        if not latest:
            return {"state": "failed", "error": "You already have the latest version."}
        return self._update_job().install(latest)

    def update_status(self) -> dict:
        return dict(self._update_job().status)

    def _close_for_update(self) -> None:
        """The installer is ready and waits for Abdoh to close: close, after a moment for the
        window to say so."""
        import threading

        def close() -> None:
            import time

            time.sleep(UPDATE_CLOSE_SECONDS)
            self._bus.request("quit")

        threading.Thread(target=close, name="abdoh-update-close", daemon=True).start()

    # ----- the window -----

    def hide(self) -> None:
        if self._window is not None:
            self._window.hide()

    def quit(self) -> None:
        self._bus.request("quit")

    def restart(self) -> None:
        """Quit and start again (for settings that are only read at start)."""
        if self._window is not None:
            self._window.restart_requested = True
        self._bus.request("quit")

    def open_link(self, url) -> bool:
        """Open a web link in the browser (only http and https)."""
        url = str(url or "")
        if not url.lower().startswith(("https://", "http://")):
            return False
        self._open_url(url)
        return True

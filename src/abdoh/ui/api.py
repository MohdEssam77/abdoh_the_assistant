"""What the app page can ask Abdoh for, and what it shows.

AppApi's public methods are called from JavaScript (window.pywebview.api.<name>). pywebview also
exposes public attributes, so everything else is kept in _underscore names. Methods return plain
data (dicts, lists, strings) and never raise to the page for expected problems.
"""

import copy
import json
import logging
import os
import sys
import threading
import webbrowser
from collections import deque
from collections.abc import Callable
from datetime import date
from pathlib import Path

from abdoh import __version__
from abdoh.commands.registry import CommandsFileError
from abdoh.commands.store import TEMPLATES, CommandsStore
from abdoh.config import Config, load_config
from abdoh.events import Bus
from abdoh.settings import RESTART_KEYS, SettingsError, settings_view
from abdoh.settings import save_settings as _save_settings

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


class UiState:
    """What the page shows, kept in Python: a page that (re)loads late still shows it all.

    The conversation is today's only: at the first sign of a new day it is emptied, and the
    page is told to clear the chat (("clear", None)).
    """

    HISTORY = 200
    BOARD = 30  # board items kept for the Act as page
    MAILS = 20  # emails kept to show again (story 189)

    def __init__(self, today=date.today):
        self._today = today
        self._day = today()
        self._lock = threading.Lock()
        self._pending: list[tuple[str, object]] = []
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
        self._history: deque[str] = deque(maxlen=self.HISTORY)
        self._jobs: list[dict] = []  # work going on in the background (story 187)
        self._mails: dict[str, dict] = {}  # emails shown in the chat, by key (story 189)
        self._watching: list[dict] = []  # things Abdoh keeps an eye on (story 191)

    def _new_day(self) -> None:
        """Called with the lock held: a new day starts with an empty conversation."""
        today = self._today()
        if today != self._day:
            self._day = today
            self._history.clear()
            self._pending.append(("clear", None))

    def feed(self, kind: str, value) -> None:
        """An event from the daemon (or the app): remember it and queue it for the page."""
        with self._lock:
            self._new_day()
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
            elif kind == "history":
                self._history.append(value)
            elif kind == "history_replace":
                if self._history and str(self._history[-1]).startswith("You: "):
                    self._history[-1] = value
                else:
                    self._history.append(value)
            elif kind == "chat_card":  # what the AI shows in the chat (story 188): kept in
                # the day's conversation where it came, and replaced while it grows
                mark = f"{CARD_MARK}{value['id']}\x00"
                line = mark + str(value.get("text") or "")
                at = next((i for i, h in enumerate(self._history) if h.startswith(mark)), None)
                if at is None:
                    self._history.append(line)
                else:
                    self._history[at] = line
            elif kind == "mail_view":  # an email in the chat (story 189): the page gets
                # its card; its HTML is asked for (mail_page) when it's drawn
                key = str(value["key"])
                self._mails[key] = dict(value)
                while len(self._mails) > self.MAILS:
                    self._mails.pop(next(iter(self._mails)))
                value = mail_card(value)
                self._history.append(f"{MAIL_MARK}{key}\x00{json.dumps(value)}")
            elif kind == "watching":
                self._watching = [dict(w) for w in value or []]
            elif kind == "jobs":
                self._jobs = [dict(j) for j in value or []]
            elif kind == "remote_control":  # the phone uses the mouse and keyboard, or stopped
                self._remote = dict(value) if value and value.get("on") else None
            elif kind == "ai_control":  # the AI uses the mouse and keyboard, or stopped
                self._ai_control = bool(value)
            elif kind == "control_mode":  # live hands-free Control Mode on or off
                self._control_mode = bool(value)
            self._pending.append((kind, value))

    def mail(self, key: str) -> dict | None:
        """An email shown in the chat, whole (with its HTML), or None."""
        with self._lock:
            shown = self._mails.get(key)
            return dict(shown) if shown else None

    def drain(self) -> list[tuple[str, object]]:
        with self._lock:
            self._new_day()  # the page asks often: a chat left open clears at midnight
            pending, self._pending = self._pending, []
            return pending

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
                "history": list(self._history),
                "jobs": [dict(j) for j in self._jobs],
                "watching": [dict(w) for w in self._watching],
                "remote": dict(self._remote) if self._remote else None,
                "ai_control": self._ai_control,
                "control_mode": self._control_mode,
            }


# A chat card in the conversation's history: CARD_MARK, its id, a NUL, then its text.
CARD_MARK = "\x00card "
# An email in the conversation's history: MAIL_MARK, its key, a NUL, then its card as JSON.
MAIL_MARK = "\x00mail "


def mail_card(shown: dict) -> dict:
    """What the page needs to draw an email's card (its HTML comes from mail_page)."""
    card = {k: shown.get(k, "") for k in ("key", "id", "from", "to", "cc", "date", "subject")}
    card["html"] = bool(shown.get("html"))
    card["remote"] = bool(shown.get("remote"))
    card["text"] = "" if card["html"] else str(shown.get("text") or "")[:20_000]
    card["attachments"] = list(shown.get("attachments") or [])
    return card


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
AI_PICTURE_GONE = "That picture isn't in Pictures › Abdoh any more."
# Edge made no PDF: the page opens the print dialog instead.
PRINT_INSTEAD = " I opened the print dialog instead: pick Microsoft Print to PDF."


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
        codoh=None,
    ):
        self._bus = bus
        self._state = state
        self._cfg = cfg
        self._window = window  # WebWindow: hide, pick a folder, restart
        self._daemon = None  # set once the daemon is running (for the mic level)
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
        self._codoh = codoh  # abdoh.codoh.manager.Codoh, made when the page first asks
        self._installing = False  # Chromium for Abdoh's browser is being downloaded
        # What Abdoh started with, to tell which saved changes still need a restart. (The
        # daemon updates the shared Config in place when settings change.)
        self._started = {key: copy.deepcopy(getattr(cfg, key)) for key in RESTART_KEYS}

    def _attach(self, daemon) -> None:
        self._daemon = daemon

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
        }

    def events(self) -> list:
        """What happened since the last call, as [kind, value] pairs."""
        return [[kind, value] for kind, value in self._state.drain()]

    # ----- talking to Abdoh -----

    def send(self, text) -> bool:
        """A typed request."""
        text = str(text or "").strip()
        if not text:
            return False
        self._bus.request("text", text)
        return True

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
        return {"ok": True, "commands": items, "templates": TEMPLATES}

    def save_command(self, command, old_name=None) -> dict:
        """Add a command, or change the one called old_name."""
        try:
            saved = self._store().save(command, old_name or None)
        except CommandsFileError as e:
            return {"ok": False, "error": str(e)}
        self._bus.request("commands_changed")
        return {"ok": True, "command": saved}

    def delete_command(self, name) -> dict:
        try:
            self._store().delete(str(name))
        except CommandsFileError as e:
            return {"ok": False, "error": str(e)}
        self._bus.request("commands_changed")
        return {"ok": True}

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
        return {**result, "entries": [e.as_item() for e in entries], "chars": size(entries)}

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

    def forget_memory(self, text) -> dict:
        return self._memory_change(lambda memory: memory.forget(str(text or "")))

    # ----- the week's conversations (the Memory page) -----

    def _conversations(self):
        from abdoh.conversations import FOLDER, Conversations

        cfg = self._config()
        return Conversations(cfg.app_dir / FOLDER, cfg.conversation_days)

    def conversations(self) -> dict:
        """The days kept, newest first, with how many exchanges each has."""
        from abdoh.conversations import day_label

        kept = self._conversations()
        today = kept.today()
        days = [
            {"date": d.isoformat(), "label": day_label(d, today), "count": n}
            for d, n in kept.days_kept()
        ]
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
        exchanges = kept.day(when)
        if not exchanges:
            return {"ok": False, "error": "That day isn't kept anymore."}
        return {
            "ok": True,
            "label": day_label(when, kept.today()),
            "exchanges": [e.as_item() for e in exchanges],
        }

    def delete_conversation_day(self, day) -> dict:
        try:
            when = date.fromisoformat(str(day))
        except ValueError:
            return {"ok": False, "error": "That day isn't kept."}
        self._conversations().delete_day(when)
        return {"ok": True}

    def forget_conversations(self) -> dict:
        return {"ok": True, "days": self._conversations().forget_all()}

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
            self._roles_store().delete(str(name))
        except RolesFileError as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True}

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
            ask = getattr(self._daemon, "_ask_ai", None) if self._daemon is not None else None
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

        return {"ok": True, "mode": as_form(saved)}

    def delete_mode(self, name) -> dict:
        from abdoh.modes.model import ModesFileError

        try:
            self._modes_store().delete(str(name))
        except ModesFileError as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True}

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

    # ----- Codoh: the coding assistant page (abdoh/codoh) -----

    def _codoh_manager(self):
        if self._codoh is None:
            if self._daemon is not None and hasattr(self._daemon, "_codoh"):
                self._codoh = self._daemon._codoh()
            else:
                from abdoh.codoh.manager import shared

                self._codoh = shared(self._cfg)  # the same Codoh Abdoh's voice uses
        return self._codoh

    def codoh_state(self) -> dict:
        return self._codoh_manager().state()

    def codoh_models(self, refresh=False) -> dict:
        return self._codoh_manager().models(bool(refresh))

    # Codex, which runs Codoh's chats on the ChatGPT plan (codoh/agents/codex_setup.py)

    def _codex(self):
        from abdoh.codoh.agents import codex_setup

        return codex_setup.shared(self._cfg.app_dir)  # the same one Codoh uses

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

    # ----- your Gemini plan, through Antigravity (Codoh and Abdoh's chat share it) -----

    def _agy(self):
        from abdoh.codoh.agents import agy_setup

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

    def codoh_open_folder(self, path=None) -> dict:
        """Open a project folder: the one given, or one picked in the folder dialog."""
        if not path:
            path = self.pick_folder()
            if not path:
                return {"ok": False, "cancelled": True}
        return self._codoh_manager().open_folder(str(path))

    def codoh_folder(self, path) -> dict:
        return self._codoh_manager().folder_info(str(path))

    def codoh_forget_folder(self, path) -> dict:
        return self._codoh_manager().forget_folder(str(path))

    def codoh_remove_project(self, path) -> dict:
        return self._codoh_manager().remove_project(str(path))

    def codoh_new_chat(self, folder, account="", model="", mode="") -> dict:
        return self._codoh_manager().new_chat(str(folder), str(account), str(model), str(mode))

    def codoh_chat(self, chat_id, since=0) -> dict:
        return self._codoh_manager().chat(str(chat_id), int(since or 0))

    def codoh_send(self, chat_id, text, attachments=None, target="", route="") -> dict:
        return self._codoh_manager().send(
            str(chat_id),
            str(text or ""),
            attachments=list(attachments or []),
            target=str(target or ""),
            route=str(route or ""),
        )

    def codoh_reroute(self, chat_id, item_id, route) -> dict:
        """Story 240: "Change" on a message written while Codoh works."""
        return self._codoh_manager().reroute(str(chat_id or ""), str(item_id or ""),
                                             str(route or ""))  # fmt: skip

    def codoh_side_to_agent(self, chat_id, card_id, how) -> dict:
        return self._codoh_manager().side_to_agent(str(chat_id or ""), str(card_id or ""),
                                                   str(how or ""))  # fmt: skip

    def codoh_queue_edit(self, chat_id, entry_id, text) -> dict:
        return self._codoh_manager().queue_edit(str(chat_id or ""), str(entry_id or ""),
                                                str(text or ""))  # fmt: skip

    def codoh_queue_hold(self, chat_id, entry_id, on) -> dict:
        return self._codoh_manager().queue_hold(str(chat_id or ""), str(entry_id or ""), bool(on))

    def codoh_queue_move(self, chat_id, entry_id, index) -> dict:
        try:
            index = int(index)
        except (TypeError, ValueError):
            return {"ok": False, "error": "Where to?"}
        return self._codoh_manager().queue_move(str(chat_id or ""), str(entry_id or ""), index)

    def codoh_queue_send_now(self, chat_id, entry_id) -> dict:
        return self._codoh_manager().queue_send_now(str(chat_id or ""), str(entry_id or ""))

    def codoh_queue_resume(self, chat_id) -> dict:
        return self._codoh_manager().queue_resume(str(chat_id or ""))

    def codoh_pick_files(self, chat_id) -> dict:
        """Open Windows' multi-file picker and attach chosen files to this Codoh chat."""
        if self._window is None or not hasattr(self._window, "pick_files"):
            return {"ok": False, "error": "File picker isn't available here."}
        chat = self._codoh_manager().chat(str(chat_id or ""), look=False)
        folder = (chat.get("chat") or {}).get("folder", "") if chat.get("ok") else ""
        chosen = self._window.pick_files(directory=folder, allow_multiple=True)
        if not chosen:
            return {"ok": False, "cancelled": True}
        return self._codoh_manager().attach_paths(str(chat_id or ""), chosen)

    def codoh_attach_project_file(self, chat_id, rel_path) -> dict:
        return self._codoh_manager().attach_project_file(str(chat_id or ""), str(rel_path or ""))

    def codoh_attachment_view(self, chat_id, att_id) -> dict:
        return self._codoh_manager().attachment_view(str(chat_id or ""), str(att_id or ""))

    def codoh_attachment_open(self, chat_id, att_id) -> dict:
        return self._codoh_manager().attachment_open(str(chat_id or ""), str(att_id or ""))

    def codoh_attach_data(self, chat_id, name, data_b64, mime="") -> dict:
        return self._codoh_manager().attach_data(
            str(chat_id or ""), str(name or ""), str(data_b64 or ""), str(mime or "")
        )

    def codoh_queue_remove(self, chat_id, item_id) -> dict:
        return self._codoh_manager().queue_remove(str(chat_id or ""), str(item_id or ""))

    def codoh_queue_clear(self, chat_id) -> dict:
        return self._codoh_manager().queue_clear(str(chat_id or ""))

    def codoh_dictate_start(self) -> dict:
        if self._daemon is None or not hasattr(self._daemon, "start_dictation"):
            return {"ok": False, "error": "Voice dictation isn't available right now."}
        return self._daemon.start_dictation()

    def codoh_dictate_text(self) -> dict:
        """What the dictation heard so far, shown in the box while you talk (story 264)."""
        if self._daemon is None or not hasattr(self._daemon, "dictation_text"):
            return {"ok": False, "text": ""}
        return self._daemon.dictation_text()

    def codoh_dictate_stop(self, cancel=False) -> dict:
        if self._daemon is None or not hasattr(self._daemon, "stop_dictation"):
            return {"ok": False, "error": "Voice dictation isn't available right now."}
        return self._daemon.stop_dictation(cancel=bool(cancel))

    def codoh_stop(self, chat_id) -> dict:
        return self._codoh_manager().stop(str(chat_id))

    def codoh_steps_edit(self, chat_id, n, changes) -> dict:
        """A step of the plan card changed (its model, task, kind, or removed)."""
        return self._codoh_manager().steps_edit(str(chat_id), int(n), dict(changes or {}))

    def codoh_steps_action(self, chat_id, action) -> dict:
        """The plan card's and a step's buttons: run, cancel, retry, skip, stop."""
        return self._codoh_manager().steps_action(str(chat_id), str(action))

    def codoh_steps_at_once(self, on) -> dict:
        """Run a task's steps without showing the plan card first (Settings too)."""
        result = self.save_settings({"codoh_steps_at_once": bool(on)})
        if result.get("ok") and self._codoh is not None:
            self._codoh.cfg.codoh_steps_at_once = bool(on)
        return result

    def codoh_answer(self, chat_id, item_id, decision, answers=None) -> dict:
        return self._codoh_manager().answer(
            str(chat_id), str(item_id), str(decision), dict(answers or {})
        )

    def page_shown(self, name) -> None:
        """The page the window shows now: while it's Codoh, Abdoh knows what Codoh does."""
        if str(name) == "codoh":
            self._codoh_manager().page_open = True
        elif self._codoh is not None:
            self._codoh.page_open = False

    def window_focused(self, focused) -> None:
        """Whether Abdoh's window currently has focus (for proactive Codoh alerts)."""
        self._bus.request("window_focused", bool(focused))

    def codoh_configure(self, chat_id, changes) -> dict:
        return self._codoh_manager().configure(str(chat_id), dict(changes or {}))

    def codoh_rename(self, chat_id, title) -> dict:
        return self._codoh_manager().rename(str(chat_id), str(title or ""))

    def codoh_name_with_ai(self, chat_id) -> dict:
        return self._codoh_manager().name_with_ai(str(chat_id))

    def codoh_delete(self, chat_id) -> dict:
        return self._codoh_manager().delete(str(chat_id))

    def codoh_changes(self, folder, repo="") -> dict:
        return self._codoh_manager().changes(str(folder), str(repo or ""))

    def codoh_diff(self, folder, path, repo="") -> dict:
        return self._codoh_manager().diff(str(folder), str(path), str(repo or ""))

    def codoh_tree(self, folder, rel="") -> dict:
        return self._codoh_manager().tree(str(folder or ""), str(rel or ""))

    def codoh_read_doc(self, folder, path) -> dict:
        return self._codoh_manager().read_document(str(folder or ""), str(path or ""))

    def codoh_read_image(self, folder, path) -> dict:
        return self._codoh_manager().read_image(str(folder or ""), str(path or ""))

    def codoh_git(self, folder, repo="", op="status", args=None) -> dict:
        args = args if isinstance(args, dict) else {}
        return self._codoh_manager().git_op(str(folder or ""), str(repo or ""), str(op or ""), args)

    def codoh_paths(self, folder) -> dict:
        return self._codoh_manager().paths(str(folder or ""))

    def codoh_find_files(self, folder, query="") -> dict:
        return self._codoh_manager().find_files(str(folder or ""), str(query or ""))

    def codoh_read_file(self, folder, path, line=1, limit=300) -> dict:
        return self._codoh_manager().read_file(
            str(folder or ""), str(path or ""), int(line or 1), int(limit or 300)
        )

    def codoh_term_list(self, chat_id) -> dict:
        return self._codoh_manager().term_list(str(chat_id or ""))

    def codoh_term_new(self, chat_id, name="") -> dict:
        return self._codoh_manager().term_new(str(chat_id or ""), str(name or ""))

    def codoh_term_close(self, chat_id, term_id) -> dict:
        return self._codoh_manager().term_close(str(chat_id or ""), str(term_id or ""))

    def codoh_term_run(self, chat_id, command, term_id="") -> dict:
        return self._codoh_manager().term_run(
            str(chat_id or ""), str(command or ""), str(term_id or "")
        )

    def codoh_term_poll(self, chat_id, since=0, term_id="") -> dict:
        return self._codoh_manager().term_poll(
            str(chat_id or ""), int(since or 0), str(term_id or "")
        )

    def codoh_term_stop(self, chat_id, term_id="") -> dict:
        return self._codoh_manager().term_stop(str(chat_id or ""), str(term_id or ""))

    def codoh_term_clear(self, chat_id, term_id="") -> dict:
        return self._codoh_manager().term_clear(str(chat_id or ""), str(term_id or ""))

    def codoh_reveal(self, path) -> bool:
        """Show a project folder (or a file in it) in Explorer."""
        target = Path(str(path or ""))
        if not target.exists():
            return False
        self._open_path(target if target.is_dir() else target.parent)
        return True

    def codoh_open_editor(self, folder, path="", line=0) -> dict:
        """Open the project (or a specific file/line inside it) in VS Code or Cursor, else
        Explorer."""
        from abdoh.codoh import workspace

        return workspace.open_in_editor(
            Path(str(folder or "")),
            str(path or ""),
            int(line or 0),
            open_path=self._open_path,
        )

    # ----- Abdoh's own browser and the routines (ABDOH_EPIC_16.md) -----

    def _browser(self):
        return self._daemon.browser_manager()

    def _routines(self):
        return self._daemon.routines_store()

    def browser_status(self) -> dict:
        st = self._browser().status()
        st["enabled"] = bool(self._config().claude.allow_browser)
        st["installing"] = self._installing
        return st

    def browser_open(self, url="") -> dict:
        """Open Abdoh's window (at `url`); the first time also turns the browser on."""
        res = self._daemon.open_browser(str(url or "").strip())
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
        return self._daemon.rename_site(str(site_id or ""), str(name or ""))

    def browser_clear_session(self, site_id) -> dict:
        return {"ok": self._browser().clear_session(str(site_id or ""))}

    def browser_remove_site(self, site_id) -> dict:
        return {"ok": self._daemon.remove_site(str(site_id or ""))}

    def routines_list(self) -> list[dict]:
        from abdoh.routines import describe_schedule

        return [{**r.to_dict(), "schedule_label": describe_schedule(r.schedule)}
                for r in self._routines().list_routines()]  # fmt: skip

    def routine_schedules(self) -> list[dict]:
        """The edit dialog's "How often" list (story 251)."""
        from abdoh.routines import SCHEDULE_CHOICES

        return [{"value": v, "label": label} for v, label in SCHEDULE_CHOICES]

    def routine_edit(self, routine_id, changes=None) -> dict:
        """Change a routine's name, what it watches, schedule, notes or downloads folder."""
        return self._daemon.edit_routine(str(routine_id or ""), dict(changes or {}))

    def routine_pick_folder(self) -> str:
        return self.pick_folder() or ""

    def routine_add(self, what, schedule="every 2h", sources=None, name="") -> dict:
        what = " ".join(str(what or "").split())
        if not what:
            return {"ok": False, "error": "Say what the routine should keep track of."}
        sources = [str(s).strip() for s in sources or [] if str(s).strip()]
        vault = self._browser().vault
        if any(s.startswith("browser:") and vault.get(s[8:]) is None for s in sources):
            return {"ok": False, "error": "That site isn't in Abdoh's browser any more."}
        schedule = self._daemon.routine_schedule(str(schedule or "")) or "every 2h"
        r = self._routines().add(what=what, schedule=schedule, sources=sources,
                                 name=str(name or ""))  # fmt: skip
        self._daemon._routines_changed()
        return {"ok": True, "routine": r.to_dict()}

    def routine_run(self, routine_id) -> dict:
        rid = str(routine_id or "")
        if self._routines().get(rid) is None:
            return {"ok": False, "error": "No such routine."}
        self._daemon.run_routine_now(rid)
        return {"ok": True}

    def _routine_status(self, routine_id, status: str) -> dict:
        r = self._routines().set_status(str(routine_id or ""), status)
        if r is None:
            return {"ok": False, "error": "No such routine."}
        self._daemon._routines_changed()
        return {"ok": True, "routine": r.to_dict()}

    def routine_pause(self, routine_id) -> dict:
        return self._routine_status(routine_id, "paused")

    def routine_resume(self, routine_id) -> dict:
        return self._routine_status(routine_id, "active")

    def routine_delete(self, routine_id) -> dict:
        ok = self._daemon.delete_routine(str(routine_id or ""))
        self._daemon._routines_changed()
        return {"ok": ok}

    def browser_deadlines(self, days=14) -> list[dict]:
        return self._routines().all_upcoming_deadlines(days=int(days or 14))

    def browser_pending_approval(self) -> dict | None:
        return self._daemon.browser_waiting()

    def browser_approve(self, approve=True) -> dict:
        return self._daemon.approve_browser_action(bool(approve))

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

"""Desktop pywebview JavaScript API bridge for standalone Codoh.

Every public method on :class:`CodohApi` is exposed to the desktop page as
``window.pywebview.api.<name>(...)``. All internal state is kept on ``_underscore`` attributes so
pywebview never serializes private objects. Methods return plain JSON-serializable data and never
raise to the UI for expected user or environment errors.
"""

from __future__ import annotations

import functools
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from collections.abc import Callable
from pathlib import Path

from abdoh_core import autostart as core_autostart
from abdoh_core import updates as core_updates
from abdoh_core.ai import accounts as ai_accounts
from abdoh_core.ai.agents import agy_setup, codex_setup
from abdoh_core.audio.devices import windows_snapshot
from abdoh_core.audio.mic import input_devices, same_name
from abdoh_core.backup import BackupDesk
from abdoh_core.env import MUNSIT_KEY, save_api_key
from abdoh_core.events import Bus
from abdoh_core.ipc import LocalBridgeClient
from abdoh_core.layout import LayoutStore
from abdoh_core.page_feed import PageFeed
from abdoh_core.proc import NO_WINDOW
from abdoh_core.undo import Undos
from abdoh_core.webview_util import open_emoji_panel, zoom_step
from codoh import __version__, backup, custom_themes, explorer_menu
from codoh.call import CodohCall
from codoh.config import CodohConfig, for_page, save_config
from codoh.engine import policy, workspace
from codoh.engine.manager import CodohManager, lean
from codoh.engine.workspace import VIDEO_TYPES
from codoh.machines import Machines, unmark
from codoh.ui import autostart_config
from codoh.voice_service import CodohVoiceService

LOOK = "look"  # the place in your layout for the text size

log = logging.getLogger(__name__)

UPDATE_CLOSE_SECONDS = 1.5
CODOH_UPDATE_ASSET = "Codoh-Setup.exe"
CODOH_EXE_NAME = "Codoh.exe"


def _default_open_path(path: Path) -> None:
    if sys.platform == "win32":
        os.startfile(str(path))
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


def _installed_abdoh_exe() -> Path | None:
    if sys.platform == "win32":
        candidate = (
            Path(os.environ.get("LOCALAPPDATA", str(Path.home())))
            / "Programs"
            / "Abdoh"
            / "Abdoh.exe"
        )
        if candidate.is_file():
            return candidate
    found = shutil.which("abdoh")
    return Path(found) if found else None


def theme_prompt(slug: str, name: str, wish: str) -> str:
    """The first message of a theme's chat: the AI reads the guide, then writes the theme."""
    return (
        f'Make my Codoh theme "{name}": edit `{slug}/theme.json` (and `{slug}/theme.css` '
        "if colours aren't enough). Read AGENTS.md here first: it says what each colour is for. "
        "Codoh shows each change at once, so keep text readable and every button where it is. "
        f"What I want: {wish}"
    )


class CodohUiState(PageFeed):
    """What Codoh's window shows, and what its page still has to hear."""

    def __init__(self, *, voice_notify: bool = True, theme: str = "system") -> None:
        super().__init__()
        self._status = "idle"
        self._voice_notify = bool(voice_notify)
        self._theme = str(theme or "system")
        self._update: dict = {"state": "idle"}
        self._download: dict = {"state": "idle"}

    def feed(self, kind: str, value=None) -> None:
        with self._lock:
            if kind == "status":
                self._status = str(value or "idle")
            elif kind == "voice":
                self._voice_notify = bool(value)
            elif kind == "update" and isinstance(value, dict):
                self._update = dict(value)
            elif kind == "download" and isinstance(value, dict):
                self._download = dict(value)
            elif (
                kind == "setting_changed"
                and isinstance(value, dict)
                and value.get("key") == "theme"
            ):
                self._theme = str(value.get("value") or "system")
            self._push(kind, value)

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "status": self._status,
                "voice_notify": self._voice_notify,
                "theme": self._theme,
                "update": dict(self._update),
                "download": dict(self._download),
            }


# An e-mail address in a document, with a subject at most: nothing else Windows could open
MAIL_TO = re.compile(r"mailto:[\w.+-]+@[\w-]+(\.[\w-]+)+(\?subject=[^&\s\"'<>]*)?", re.I)


class CodohApi:
    """Standalone desktop JS bridge for Codoh."""

    def __init__(
        self,
        cfg: CodohConfig,
        manager: CodohManager,
        voice: CodohVoiceService,
        bus: Bus | None = None,
        state: CodohUiState | None = None,
        *,
        window=None,
        phone_server=None,
        abdoh_client: LocalBridgeClient | None = None,
        on_bridge_toggle: Callable[[bool], None] | None = None,
        on_phone_toggle: Callable[[bool], None] | None = None,
        open_url: Callable[[str], None] = webbrowser.open,
        open_path: Callable[[Path], None] = _default_open_path,
        check_for_update: Callable | None = None,
        autostart_mod=core_autostart,
        explorer=explorer_menu,
        popen=subprocess.Popen,
        devices=windows_snapshot,
    ) -> None:
        self._cfg = cfg
        self._manager = manager
        self._voice = voice
        self._bus = bus if bus is not None else Bus()
        self._state = (
            state
            if state is not None
            else CodohUiState(voice_notify=cfg.voice_notify, theme=cfg.theme)
        )
        self._window = window
        self._zoom = 0  # how big the window shows the page, once it was changed
        self._phone = phone_server
        machines = getattr(phone_server, "machines", None)
        self._machines = machines if isinstance(machines, Machines) else None
        # the chats of this computer, and of the ones it's linked with
        self._desk = self._machines.desk if self._machines is not None else manager
        self._abdoh = abdoh_client if abdoh_client is not None else LocalBridgeClient("abdoh")
        self._on_bridge_toggle = on_bridge_toggle
        self._on_phone_toggle = on_phone_toggle
        self._open_url = open_url
        self._open_path = open_path
        self._check_for_update = check_for_update
        self._autostart = autostart_mod
        self._explorer = explorer
        self._popen = popen
        self._snapshot = devices  # the microphones Windows has now
        self._updater = None
        self._focused = True
        self._chats_mark = ""  # the list of chats, as the page has it
        self._call = CodohCall(
            voice,
            manager,
            lambda prompt, seconds=14.0: manager.ask_ai(prompt, seconds),
            cfg,
            lambda event: self._state.feed("call", event),
            lambda chat: self._state.feed("codoh_open", chat),
        )
        voice.tell_page = lambda line: self._state.feed("say", line)
        voice.talk = self._call  # a notice is said on the call, or hears what you answer to it
        manager.change_settings = self._settings_by_voice
        manager.on_beside = lambda what: self._bus.emit("codoh_beside", what)

    def _autostart_cfg(self):
        return autostart_config(self._cfg.app_dir)

    def _update_state_path(self) -> Path:
        return Path(self._cfg.app_dir) / "update.json"

    def _codex(self):
        return codex_setup.shared(self._cfg.app_dir)

    def _agy(self):
        return agy_setup.shared(self._cfg.app_dir)

    def _sync_manager_cfg(self) -> None:
        self._manager.cfg = self._cfg

    # ----- Event polling & window state -----

    def snapshot(self) -> dict:
        return self._state.snapshot()

    def poll(self, wait: float = 0) -> list[list]:
        """What happened since the last call, as [kind, value] pairs. When nothing did, it
        waits for it, `wait` seconds at most."""
        self.look_at_themes()
        found = self._state.wait(wait)
        if found is None:
            raise SystemExit  # ends this call's thread: its page is gone, nobody hears it
        return [[kind, value] for kind, value in found]

    def look_at_themes(self) -> None:
        """The window's pump asks each second: a theme's files changed, so it's worn now."""
        try:
            self._themes_changed()
        except Exception:
            log.debug("Codoh: couldn't look at the themes", exc_info=True)

    def look_at_chats(self) -> None:
        """The window's pump asks each second: a chat began, waits, ended or got another name,
        so the page's list shows it (chats work in the background and from the phone)."""
        try:
            mark, before = self._desk.list_mark(), self._chats_mark
            self._chats_mark = mark
            if before and mark != before:
                self._state.feed("chats")
        except Exception:
            log.debug("Codoh: couldn't look at the list of chats", exc_info=True)

    # ----- your layout: the order of buttons, tabs and lists (ABDOH_EPIC_26.md) -----

    def _layout(self) -> LayoutStore:
        store = LayoutStore.of(self._cfg.app_dir)
        if store.changed is None:
            store.changed = self._layout_changed
        return store

    def _layout_changed(self, view: dict) -> None:
        self._state.feed("layout", view)
        percent = self.text_percent()  # also when everything is reset, or by voice
        if percent != self._zoom and hasattr(self._window, "set_zoom"):
            self._zoom = percent
            self._window.set_zoom(percent)

    # ----- the text size: the window's zoom, kept with the layout (ABDOH_EPIC_27.md) -----

    def text_percent(self) -> int:
        kept = self._layout().place(LOOK).get("options", {}).get("text")
        return int(kept) if str(kept).isdecimal() and 25 <= int(kept) <= 500 else 100

    def text_size(self, by: int = 0) -> int:
        """A step bigger (1) or smaller (-1), or 0: as usual. How many percent it is then."""
        now = self.text_percent()
        self._keep_text(zoom_step(now, int(by)) if by else 100)
        return self.text_percent()

    def text_turned(self, percent: int) -> None:
        """Ctrl and the mouse wheel zoomed the window: it's kept."""
        if percent != self.text_percent():
            self._zoom = percent  # it is that big already
            self._keep_text(percent)

    def _keep_text(self, percent: int) -> None:
        store = self._layout()
        options = {**store.place(LOOK).get("options", {}), "text": str(percent)}
        if percent == 100:
            del options["text"]
        store.save(LOOK, {"options": options} if options else None)

    def layout(self) -> dict:
        return self._layout().view()

    def layout_save(self, place: str, value=None) -> dict:
        """A place as it was arranged; None: as usual again. Gives the whole layout."""
        store = self._layout()
        store.save(str(place or ""), value)
        return store.view()

    # ----- every shortcut, and yours (ABDOH_EPIC_27.md) -----

    def shortcuts(self) -> dict:
        self._manager.shortcuts.changed = lambda view: self._state.feed("shortcuts", view)
        return self._manager.shortcuts.view()

    def shortcut_set(self, name: str, keys: str | None = None, sure: bool = False) -> dict:
        """New keys for one ("": none, None: the usual). See ShortcutBook.set."""
        keys = None if keys is None else str(keys)
        return self._manager.shortcuts.set(str(name or ""), keys, bool(sure))

    def shortcuts_rest(self, on: bool = True) -> None:
        """The page waits for new keys. Codoh has no keys that work in every app."""

    # ----- a backup (ABDOH_EPIC_27.md; abdoh_core/backup.py) -----

    @functools.cached_property
    def _backup(self) -> BackupDesk:
        def parts():
            book, layout = self._manager.shortcuts, self._layout()
            return backup.parts(self._cfg, self.save_settings, book, layout, self._manager.prompts)

        return BackupDesk("Codoh", __version__, self._cfg.app_dir, parts, Undos(),
                          lambda: self._state.feed("settings"))  # fmt: skip

    def backup_undo(self, undo_id: str) -> dict:
        return self._backup.undos.undo(str(undo_id or ""))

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

    def page_shown(self, name: str = "codoh") -> None:
        self._manager.page_open = str(name or "codoh") == "codoh"

    def window_focused(self, focused: bool) -> None:
        self._focused = bool(focused)
        self._bus.request("window_focused", self._focused)

    # ----- Codoh workspace & chat methods (100% parity with abdoh/ui/api.py) -----

    def codoh_state(self) -> dict:
        return self._desk.state()

    def codoh_models(self, refresh: bool = False, chat_id: str = "") -> dict:
        """`chat_id`: the open chat; one on another computer has that computer's models."""
        if unmark(chat_id)[0]:
            return self._desk.models(bool(refresh), str(chat_id))
        return self._manager.models(bool(refresh))

    def codoh_tidy_dictation(self, text: str = "", chat_id: str = "") -> dict:
        """Voice typing made into a clean message by the orchestrator (story 294)."""
        return self._desk.tidy_dictation(str(text or ""), str(chat_id or ""))

    def codoh_improve(self, text: str = "", chat_id: str = "", quote: str = "") -> dict:
        """The message box's Improve button: the prompt, clearer, with nothing left out."""
        return self._desk.improve_prompt(str(text or ""), str(chat_id or ""), str(quote or ""))

    def codoh_when(self, text: str = "", about: dict | None = None) -> dict:
        """The day meant by words the date field (when.js) can't read."""
        a = about or {}
        return self._manager.when_words(str(text or ""), str(a.get("now") or ""),
                                        bool(a.get("day")), bool(a.get("past")))  # fmt: skip

    def codoh_commands(self, chat_id: str) -> dict:
        """The agent's slash commands and skills for the / menu (story 306)."""
        return self._desk.commands(str(chat_id))

    def codoh_skills(self, chat_id: str) -> dict:
        """The Skills panel (story 308)."""
        return self._desk.skills(str(chat_id))

    def codoh_add_skill(self, chat_id: str, name: str, use_when: str, scope: str = "project"):
        """A new skill's SKILL.md, for this project or every project (story 308)."""
        return self._desk.add_skill(str(chat_id), str(name or ""), str(use_when or ""),
                                       str(scope or "project"))  # fmt: skip

    def codoh_context(self, chat_id: str) -> dict:
        """How full the chat's context is (story 307): the Context panel."""
        return self._desk.context(str(chat_id))

    def codoh_usage(self, refresh: bool = False) -> dict:
        """How much of each connected plan is used (the ⋯ menu's Usage, story 293)."""
        return self._desk.usage(bool(refresh))

    def codoh_spending(self, start: str = "", end: str = "") -> dict:
        """What the tokens of each plan are worth (the Spending page); `start` and `end`: also
        for these days ("2026-12-01")."""
        return self._desk.spending_report(str(start or ""), str(end or ""))

    def codoh_plan_price(self, account: str, price) -> dict:
        """What you pay a month for a plan (0 or nothing: not said)."""
        if account not in ("claude", "chatgpt", "gemini"):
            return {"ok": False, "error": "Codoh doesn't know that plan."}
        kept = dict(self._cfg.plan_prices)
        try:
            kept[account] = max(0.0, float(price or 0))
        except (TypeError, ValueError):
            return {"ok": False, "error": "Type a number, like 20."}
        return self.save_settings({"plan_prices": kept})

    def pick_folder(self) -> str | None:
        if self._window is None or not hasattr(self._window, "pick_folder"):
            return None
        return self._window.pick_folder()

    def codoh_open_folder_dialog(self) -> dict:
        return self.codoh_open_folder(None)

    def codoh_open_folder(self, path=None) -> dict:
        if not path:
            path = self.pick_folder()
            if not path:
                return {"ok": False, "cancelled": True}
        return self._desk.open_folder(str(path))

    def codoh_folder(self, path: str) -> dict:
        return self._desk.folder_info(str(path))

    def codoh_forget_folder(self, path: str) -> dict:
        return self._desk.forget_folder(str(path))

    def codoh_remove_project(self, path: str) -> dict:
        return self._desk.remove_project(str(path))

    def codoh_new_chat(
        self, folder: str, account: str = "", model: str = "", mode: str = ""
    ) -> dict:
        return self._desk.new_chat(str(folder), str(account), str(model), str(mode))

    # ----- mods: changing Codoh by asking (ABDOH_EPIC_25.md, stories 325 and 326) -----

    def _mods(self):
        from codoh.mods import Mods

        return Mods(self._cfg.app_dir)

    def codoh_mods(self) -> dict:
        """The user's mods (on or off), for the page's loader and Settings > Customize."""
        from codoh.mods import CALLS

        mods = self._mods()
        return {"mods": mods.all(), "calls": list(CALLS), "folder": str(mods.folder)}

    def codoh_mod_set(self, mod_id: str, on) -> dict:
        mods = self._mods()
        if on and mods.why_not:
            return {"ok": False, "error": mods.why_not}
        return {"ok": mods.set_on(str(mod_id or ""), bool(on))}

    def codoh_mod_rename(self, mod_id: str, name: str) -> dict:
        return {"ok": self._mods().rename(str(mod_id or ""), str(name or ""))}

    def codoh_mod_delete(self, mod_id: str) -> dict:
        return {"ok": self._mods().delete(str(mod_id or ""))}

    def codoh_mods_all_off(self) -> dict:
        return {"ok": True, "off": self._mods().all_off()}

    def codoh_customize(self, words: str, chat_id: str = "") -> dict:
        """Settings > Customize: a chat in the mods folder where the user's AI makes the change."""
        return self._mods().customize(self._manager, str(words or ""), str(chat_id or ""))

    def codoh_chat(self, chat_id: str, since: int = 0, wait: float = 0, seen: str = "") -> dict:
        """The open chat, from revision `since`. With `wait` the call waits until something
        about it changed since the answer with the mark `seen`."""
        found = self._desk.chat(
            str(chat_id), int(since or 0), wait=float(wait or 0), seen=str(seen or "")
        )
        if self._state.closed:
            raise SystemExit  # ends this call's thread: the window is gone
        return {**found, "items": [lean(i) for i in found["items"]]} if found["ok"] else found

    def codoh_ahead(self, chat_id: str) -> None:
        """The mouse rests on a chat in the list: it may be opened now."""
        self._manager.read_ahead(str(chat_id))

    def codoh_showing(self, chats: list, front: str = "") -> None:
        """The chats on the page now (two side by side), and which of them you use."""
        self._manager.show([str(c) for c in chats or []][:4], str(front or ""))

    def codoh_output(self, chat_id: str, item_id: str) -> str:
        return self._desk.output(str(chat_id), str(item_id))

    def codoh_send(
        self,
        chat_id: str,
        text: str,
        attachments=None,
        target: str = "",
        route: str = "",
    ) -> dict:
        return self._desk.send(
            str(chat_id),
            str(text or ""),
            attachments=list(attachments or []),
            target=str(target or ""),
            route=str(route or ""),
        )

    def codoh_send_later(self, chat_id: str, text: str, at: float, attachments=None,
                         target: str = "") -> dict:  # fmt: skip
        """A message that goes at a time (seconds since 1970)."""
        return self._desk.send_later(str(chat_id), str(text or ""), float(at or 0),
                                     list(attachments or []), str(target or ""))  # fmt: skip

    def codoh_later_times(self, chat_id: str) -> dict:
        return self._desk.later_times(str(chat_id))

    def codoh_later_do(self, chat_id: str, entry_id: str, op: str, value=None) -> dict:
        """One of them: "now", "drop", "at", "text", "auto" or "wake"."""
        return self._desk.later_do(str(chat_id), str(entry_id or ""), str(op or ""), value)

    def codoh_copy_start(self, chat_id: str) -> dict:
        """The chat works in its own copy of the project from now on."""
        return self._desk.copy_start(str(chat_id))

    def codoh_copy_fork(self, chat_id: str, item_id: str = "") -> dict:
        """A new chat with what was said, which works in its own copy."""
        return self._desk.copy_fork(str(chat_id), str(item_id or ""))

    def codoh_copy_do(self, chat_id: str, action: str, value=None) -> dict:
        """A button of the copy: "bring", "undo", "sort", "look", "throw", "files", "install",
        "skip" or "here"."""
        return self._desk.copy_do(str(chat_id), str(action or ""), value)

    def codoh_copies(self) -> dict:
        """Every chat's copy on this computer, with its size."""
        return self._manager.copies_list()

    def codoh_copies_remove(self, chat_id: str, unsaved: bool = False) -> dict:
        return self._manager.copies_remove(str(chat_id), bool(unsaved))

    def codoh_reroute(self, chat_id: str, item_id: str, route: str) -> dict:
        return self._desk.reroute(str(chat_id or ""), str(item_id or ""), str(route or ""))

    def codoh_side_to_agent(self, chat_id: str, card_id: str, how: str) -> dict:
        return self._desk.side_to_agent(str(chat_id or ""), str(card_id or ""), str(how or ""))

    def codoh_react(self, chat_id: str, item_id: str, emoji: str = "") -> dict:
        """Your emoji on an answer ("": taken back)."""
        return self._desk.react_to(str(chat_id or ""), str(item_id or ""), str(emoji or ""))

    def codoh_box_ask(
        self,
        chat_id: str,
        box_id: str,
        text: str,
        parent: str = "",
        quote: str = "",
        spot: int = -1,
        opts: dict | None = None,
        attachments: list | None = None,
    ) -> dict:
        """Something written in a box below an answer ("Reply here")."""
        about = str(parent or ""), str(quote or ""), int(spot)
        o = opts if isinstance(opts, dict) else {}
        files = [a for a in (attachments or []) if isinstance(a, dict)] or None
        return self._desk.box_ask(
            str(chat_id or ""),
            str(box_id or ""),
            str(text or ""),
            *about,
            effort=str(o.get("effort") or ""),
            account=str(o.get("account") or ""),
            model=str(o.get("model") or ""),
            **({"attachments": files} if files else {}),  # an older Codoh elsewhere has none
        )

    def codoh_box_do(self, chat_id: str, box_id: str, op: str) -> dict:
        """The box's buttons: "do", "moved", "delete", "undelete"."""
        return self._desk.box_do(str(chat_id or ""), str(box_id or ""), str(op or ""))

    def emoji_panel(self) -> dict:
        """Windows' own emoji picker, for the field that has the cursor."""
        return {"ok": open_emoji_panel()}

    def codoh_queue_edit(self, chat_id: str, entry_id: str, text: str, files=None) -> dict:
        ids = str(chat_id or ""), str(entry_id or ""), str(text or "")
        if files is None:  # unchanged (also what an older linked computer takes)
            return self._desk.queue_edit(*ids)
        return self._desk.queue_edit(*ids, list(files))

    def codoh_queue_hold(self, chat_id: str, entry_id: str, on: bool) -> dict:
        return self._desk.queue_hold(str(chat_id or ""), str(entry_id or ""), bool(on))

    def codoh_queue_move(self, chat_id: str, entry_id: str, index) -> dict:
        try:
            idx = int(index)
        except (TypeError, ValueError):
            return {"ok": False, "error": "Where to?"}
        return self._desk.queue_move(str(chat_id or ""), str(entry_id or ""), idx)

    def codoh_queue_send_now(self, chat_id: str, entry_id: str) -> dict:
        return self._desk.queue_send_now(str(chat_id or ""), str(entry_id or ""))

    def codoh_queue_resume(self, chat_id: str) -> dict:
        return self._desk.queue_resume(str(chat_id or ""))

    def codoh_go_on(self, chat_id: str, how: str = "now") -> dict:
        """A used-up limit's card: "now", "on" (by itself, when it resets) or "off"."""
        return self._desk.go_on(str(chat_id or ""), str(how or "now"))

    def codoh_queue_remove(self, chat_id: str, item_id: str) -> dict:
        return self._desk.queue_remove(str(chat_id or ""), str(item_id or ""))

    def codoh_queue_clear(self, chat_id: str) -> dict:
        return self._desk.queue_clear(str(chat_id or ""))

    def codoh_pick_files(self, chat_id: str) -> dict:
        if self._window is None or not hasattr(self._window, "pick_files"):
            return {"ok": False, "error": "File picker isn't available here."}
        chat = self._desk.chat(str(chat_id or ""), look=False)
        folder = (chat.get("chat") or {}).get("folder", "") if chat.get("ok") else ""
        folder = "" if unmark(folder)[0] else folder  # (its folder isn't on this computer)
        chosen = self._window.pick_files(directory=folder, allow_multiple=True)
        if not chosen:
            return {"ok": False, "cancelled": True}
        return self._desk.attach_paths(str(chat_id or ""), chosen)

    def codoh_attach_project_file(self, chat_id: str, rel_path: str) -> dict:
        return self._desk.attach_project_file(str(chat_id or ""), str(rel_path or ""))

    def codoh_attachment_view(self, chat_id: str, att_id: str) -> dict:
        offer = getattr(self._window, "offer", None)
        return self._desk.attachment_view(str(chat_id or ""), str(att_id or ""), offer=offer)

    def codoh_attachment_open(self, chat_id: str, att_id: str) -> dict:
        return self._desk.attachment_open(str(chat_id or ""), str(att_id or ""))

    def codoh_attach_data(self, chat_id: str, name: str, data_b64: str, mime: str = "") -> dict:
        return self._desk.attach_data(
            str(chat_id or ""), str(name or ""), str(data_b64 or ""), str(mime or "")
        )

    def codoh_dictate_start(self) -> dict:
        return self._voice.dictate_start()

    def codoh_dictate_text(self) -> dict:
        return self._voice.dictate_text()

    def codoh_dictate_break(self) -> dict:
        """Shift+Enter while you dictate: what you say next starts on a new line."""
        return self._voice.dictate_break()

    def codoh_dictate_stop(self, cancel: bool = False) -> dict:
        return self._voice.dictate_stop(cancel=bool(cancel))

    def codoh_where_hint(self, chat_id: str, text: str) -> dict:
        """Would this prompt suit the cloud? ({} when not, or when it can't run there)."""
        return self._desk.where_hint(str(chat_id), str(text or ""))

    def codoh_where(self, chat_id: str) -> dict:
        """Can this chat run in the cloud, and if not, why?"""
        return self._desk.where_info(str(chat_id))

    def codoh_cloud(self, chat_id: str, action: str) -> dict:
        """A cloud card's button: bring_back or done."""
        return self._desk.cloud_do(str(chat_id), str(action))

    def codoh_cloud_setup(self, agent: str, chat_id: str = "") -> dict:
        """Open what gets an agent's cloud ready: its own window, or its page."""
        found = self._desk.cloud_setup(str(agent), str(chat_id or ""))
        if found.get("url"):
            self.open_link(found["url"])
        return found

    def codoh_cloud_agents(self) -> list[dict]:
        return self._desk.cloud_agents()

    def call_start(self, chat_id: str = "") -> dict:
        return self._call.start(str(chat_id or ""))

    def call_stop(self) -> dict:
        return self._call.stop()

    def call_mute(self, muted: bool = True) -> dict:
        return self._call.mute(bool(muted))

    def call_state(self) -> dict:
        return self._call.state()

    def codoh_stop(self, chat_id: str) -> dict:
        return self._desk.stop(str(chat_id))

    def codoh_rewind_preview(self, chat_id: str, item_id: str) -> dict:
        """Edit from here: which files would go back (story 309)."""
        return self._desk.rewind_preview(str(chat_id), str(item_id))

    def codoh_rewind(self, chat_id: str, item_id: str, files: bool = False, also=None) -> dict:
        """Edit from here: back to before this message, with the files or without."""
        return self._desk.rewind(str(chat_id), str(item_id), bool(files), list(also or []))

    def codoh_rewind_undo(self, chat_id: str, undo_id: str) -> dict:
        return self._desk.rewind_undo(str(chat_id), str(undo_id))

    def codoh_fork(self, chat_id: str, item_id: str = "") -> dict:
        """/fork and Fork from here: a new chat with the conversation so far (story 310)."""
        return self._desk.fork(str(chat_id), str(item_id or ""))

    # Run buttons (story 311)
    def codoh_runs(self, chat_id: str) -> dict:
        return self._desk.runs(str(chat_id))

    def codoh_run_save(self, chat_id: str, run: dict, old_name: str = "") -> dict:
        return self._desk.run_save(str(chat_id), dict(run or {}), str(old_name or ""))

    def codoh_run_delete(self, chat_id: str, name: str) -> dict:
        return self._desk.run_delete(str(chat_id), str(name))

    def codoh_search(self, typed: str, before: float = 0, machine: str = "") -> dict:
        """The chats of a computer ("": this one) with a message that has these words."""
        more = (str(machine),) if machine else ()  # without links the desk is the manager itself
        return self._desk.search_chats(str(typed), before, *more)

    def codoh_search_text(self, folder: str, typed: str) -> dict:
        return self._desk.search_text(str(folder), str(typed))

    def codoh_project_defaults(self, folder: str, chosen: dict) -> dict:
        return self._desk.project_defaults(str(folder), chosen)

    # ----- your saved prompts (engine/prompts.py) -----

    def codoh_prompts(self) -> list[dict]:
        return self._manager.prompts.all()

    def codoh_prompt_save(self, prompt: dict) -> dict:
        return self._manager.prompts.save(prompt)

    def codoh_prompt_delete(self, prompt_id: str) -> dict:
        return self._manager.prompts.delete(str(prompt_id))

    def codoh_run_start(self, chat_id: str, key: str) -> dict:
        return self._desk.run_start(str(chat_id), str(key))

    def codoh_clear(self, chat_id: str) -> dict:
        """/clear: a fresh session for the chat's agent (story 306)."""
        return self._desk.clear(str(chat_id))

    def codoh_steps_edit(self, chat_id: str, n, changes) -> dict:
        return self._desk.steps_edit(str(chat_id), int(n), dict(changes or {}))

    def codoh_steps_action(self, chat_id: str, action: str) -> dict:
        return self._desk.steps_action(str(chat_id), str(action))

    def codoh_steps_at_once(self, on: bool) -> dict:
        return self.save_settings({"steps_at_once": bool(on)})

    def codoh_answer(self, chat_id: str, item_id: str, decision: str, answers=None) -> dict:
        return self._desk.answer(str(chat_id), str(item_id), str(decision), dict(answers or {}))

    def codoh_configure(self, chat_id: str, changes) -> dict:
        return self._desk.configure(str(chat_id), dict(changes or {}))

    def codoh_set_model(self, chat_id: str, account: str, model: str) -> dict:
        return self._desk.configure(
            str(chat_id), {"account": str(account or ""), "model": str(model or "")}
        )

    def codoh_set_mode(self, chat_id: str, mode: str) -> dict:
        return self._desk.configure(str(chat_id), {"mode": str(mode or "")})

    def codoh_set_effort(self, chat_id: str, effort: str) -> dict:
        return self._desk.configure(str(chat_id), {"effort": str(effort or "")})

    def codoh_rename(self, chat_id: str, title: str) -> dict:
        return self._desk.rename(str(chat_id), str(title or ""))

    def codoh_name_with_ai(self, chat_id: str) -> dict:
        return self._desk.name_with_ai(str(chat_id))

    def codoh_delete(self, chat_id: str) -> dict:
        return self._desk.delete(str(chat_id))

    def codoh_archive(self, chat_id: str, on: bool = True) -> dict:
        return self._desk.archive(str(chat_id), bool(on))

    def codoh_export(self, chat_id: str, kind: str, steps: bool = False, title: str = "") -> dict:
        """A chat as a document, where you choose. {"ok": False} without an error: closed."""
        from codoh.engine import export

        kind = "html" if kind == "html" else "md"
        if self._window is None or not hasattr(self._window, "pick_document"):
            return {"ok": False}
        path = self._window.pick_document(export.file_name(title, kind))
        if not path:
            return {"ok": False}
        done = self._desk.export_chat(str(chat_id), kind, bool(steps), Path(path))
        return {**done, "path": path} if done["ok"] else done

    def codoh_export_text(self, chat_id: str, steps: bool = False) -> dict:
        return self._desk.export_text(str(chat_id), bool(steps))

    def codoh_mute(self, chat_id: str, on: bool = True) -> dict:
        return self._desk.mute(str(chat_id), bool(on))

    def codoh_archive_older(self, folder: str, days: int = 30, do: bool = False) -> dict:
        """A project's older chats: how many, and with `do` they go into the archive."""
        return self._desk.archive_older(str(folder), int(days or 30), bool(do))

    def codoh_archived(self, machine: str = "") -> dict:
        target = str(machine or "")
        return self._desk.archived(target) if target else self._desk.archived()

    def codoh_undelete(self, undo_id: str) -> dict:
        """The Undo after deleting a chat or removing a project."""
        return self._desk.undelete(str(undo_id))

    def codoh_trash(self) -> dict:
        """The chats deleted lately on this computer (Settings → General)."""
        return self._manager.trash()

    def codoh_trash_restore(self, chat_id: str) -> dict:
        return self._manager.restore(str(chat_id))

    def codoh_trash_forget(self, chat_id: str) -> dict:
        return self._manager.forget_deleted(str(chat_id))

    def codoh_changes(self, folder: str, repo: str = "") -> dict:
        return self._desk.changes(str(folder), str(repo or ""))

    def codoh_diff(self, folder: str, path: str, repo: str = "") -> dict:
        return self._desk.diff(str(folder), str(path), str(repo or ""))

    def codoh_tree(self, folder: str, rel: str = "") -> dict:
        return self._desk.tree(str(folder or ""), str(rel or ""))

    def codoh_tree_many(self, folder: str, rels: list | None = None) -> dict:
        return self._desk.tree_many(str(folder or ""), [str(r or "") for r in rels or [""]])

    def codoh_tree_stamps(self, folder: str, rels: list | None = None, file: str = "") -> dict:
        names = [str(r or "") for r in rels or [""]]
        return self._desk.tree_stamps(str(folder or ""), names, str(file or ""), outside=True)

    def codoh_git_stamp(self, folder: str, repo: str = "", files=None) -> dict:
        names = [str(f) for f in files or []]
        return self._desk.git_stamp(str(folder or ""), str(repo or ""), names)

    def codoh_read_doc(self, folder: str, path: str) -> dict:
        return self._desk.read_document(str(folder or ""), str(path or ""), outside=True)

    def codoh_read_image(self, folder: str, path: str, outside: bool = False) -> dict:
        """`outside`: Preview may show a picture elsewhere on the computer too, a Markdown file's
        pictures are the project's own. A video the same way."""
        folder, path = str(folder or ""), str(path or "")
        offer = getattr(self._window, "offer", None)
        got = self._desk.read_image(folder, path, outside=bool(outside), offer=offer)
        machine, there = unmark(folder)
        video = Path(path).suffix.lower() in VIDEO_TYPES
        if got.get("ok") or not (machine and offer and video):
            return got
        try:  # on another computer: it comes here first, for as long as it's looked at
            file = self._machines.fetch(machine, {"folder": there, "path": path})
        except LookupError as e:
            return {"ok": False, "error": str(e)}
        url, size = offer(file, VIDEO_TYPES[file.suffix]), file.stat().st_size
        return {"ok": True, "url": url, "path": path, "size": size, "external": False,
                "video": True}  # fmt: skip

    def codoh_git(self, folder: str, repo: str = "", op: str = "status", args=None) -> dict:
        parsed = args if isinstance(args, dict) else {}
        return self._desk.git_op(str(folder or ""), str(repo or ""), str(op or ""), parsed)

    def codoh_paths(self, folder: str) -> dict:
        return self._desk.paths(str(folder or ""))

    def codoh_find_files(self, folder: str, query: str = "") -> dict:
        return self._desk.find_files(str(folder or ""), str(query or ""))

    def codoh_read_file(self, folder: str, path: str, line: int = 1, limit: int = 0) -> dict:
        """The whole file (story 302); `limit` is no longer used, kept for older pages."""
        return self._desk.read_file(
            str(folder or ""), str(path or ""), int(line or 1), outside=True
        )

    def codoh_term_list(self, chat_id: str) -> dict:
        return self._desk.term_list(str(chat_id or ""))

    def codoh_term_new(self, chat_id: str, name: str = "") -> dict:
        return self._desk.term_new(str(chat_id or ""), str(name or ""))

    def codoh_term_close(self, chat_id: str, term_id: str) -> dict:
        return self._desk.term_close(str(chat_id or ""), str(term_id or ""))

    def codoh_term_run(self, chat_id: str, command: str, term_id: str = "") -> dict:
        return self._desk.term_run(str(chat_id or ""), str(command or ""), str(term_id or ""))

    def codoh_term_poll(self, chat_id: str, since: int = 0, term_id: str = "") -> dict:
        return self._desk.term_poll(str(chat_id or ""), int(since or 0), str(term_id or ""))

    def codoh_term_stop(self, chat_id: str, term_id: str = "") -> dict:
        return self._desk.term_stop(str(chat_id or ""), str(term_id or ""))

    def codoh_term_clear(self, chat_id: str, term_id: str = "") -> dict:
        return self._desk.term_clear(str(chat_id or ""), str(term_id or ""))

    def codoh_reveal(self, path: str) -> bool:
        target = Path(str(path or ""))
        if unmark(path)[0] or not target.exists():
            return False
        self._open_path(target if target.is_dir() else target.parent)
        return True

    def codoh_open_editor(self, folder: str, path: str = "", line: int = 0) -> dict:
        if unmark(folder)[0]:
            return {"ok": False, "error": "That project is on your other computer."}
        return workspace.open_in_editor(
            Path(str(folder or "")),
            str(path or ""),
            int(line or 0),
            open_path=self._open_path,
            outside=True,
        )

    # ----- AI Accounts & Orchestrator -----

    def ai_accounts_state(self) -> dict:
        summary = ai_accounts.accounts_summary(
            self._cfg.app_dir,
            code_path=self._cfg.code_path,
        )
        credit = None
        if self._cfg.openrouter_api_key:
            try:
                credit = ai_accounts.openrouter_credits(self._cfg.openrouter_api_key)
            except Exception:
                credit = None
        return {
            "accounts": summary,
            "ai_order": list(self._cfg.ai_order),
            "fallback": bool(self._cfg.fallback),
            "orchestrator_account": str(self._cfg.orchestrator_account or ""),
            "orchestrator_model": str(self._cfg.orchestrator_model or ""),
            "steps_at_once": bool(self._cfg.steps_at_once),
            "openrouter_credit": credit,
        }

    def claude_install(self) -> dict:
        try:
            ai_accounts.install_claude_code()
            return {"ok": True}
        except ai_accounts.AccountSetupError as e:
            return {"ok": False, "error": str(e)}

    def claude_sign_in(self) -> dict:
        info = ai_accounts.claude_status(self._cfg.code_path)
        if not info.get("installed") or not info.get("exe"):
            return {"ok": False, "error": "Claude Code isn't installed yet."}
        try:
            url = ai_accounts.sign_in_claude_code(Path(info["exe"]))
            if url:
                self.open_link(url)
            return {"ok": True, "url": url}
        except ai_accounts.AccountSetupError as e:
            return {"ok": False, "error": str(e)}

    def claude_sign_out(self) -> dict:
        info = ai_accounts.claude_status(self._cfg.code_path)
        if not info.get("installed") or not info.get("exe"):
            return {"ok": False, "error": "Claude Code isn't installed."}
        try:
            ai_accounts.sign_out_claude_code(Path(info["exe"]))
            return {"ok": True}
        except ai_accounts.AccountSetupError as e:
            return {"ok": False, "error": str(e)}

    def codex_status(self) -> dict:
        return self._codex().status()

    def codex_setup(self) -> dict:
        return self._codex().setup()

    def codex_sign_in(self) -> dict:
        return self._codex().sign_in()

    def codex_cancel(self) -> dict:
        return self._codex().cancel()

    def codex_sign_out(self) -> dict:
        return self._codex().sign_out()

    def gemini_status(self) -> dict:
        return self._agy().status()

    def gemini_setup(self) -> dict:
        return self._agy().setup()

    def gemini_sign_in(self) -> dict:
        return self._agy().sign_in()

    def gemini_cancel(self) -> dict:
        return self._agy().cancel()

    def gemini_sign_out(self) -> dict:
        return self._agy().sign_out()

    def save_openrouter_key(self, key: str) -> dict:
        try:
            note = ai_accounts.save_openrouter_key(self._cfg.env_path, str(key or ""))
            cleaned = (key or "").strip()
            self._cfg.openrouter_api_key = cleaned or None
            self._sync_manager_cfg()
            return {"ok": True, "has_key": bool(cleaned), "note": note}
        except ai_accounts.AccountSetupError as e:
            return {"ok": False, "error": str(e)}

    def save_anthropic_key(self, key: str) -> dict:
        try:
            note = ai_accounts.save_anthropic_key(self._cfg.env_path, str(key or ""))
            cleaned = (key or "").strip()
            self._cfg.anthropic_api_key = cleaned or None
            self._sync_manager_cfg()
            return {"ok": True, "has_key": bool(cleaned), "note": note}
        except ai_accounts.AccountSetupError as e:
            return {"ok": False, "error": str(e)}

    def save_gemini_key(self, key: str) -> dict:
        try:
            note = ai_accounts.save_gemini_key(self._cfg.env_path, str(key or ""))
            cleaned = (key or "").strip()
            self._cfg.gemini_api_key = cleaned or None
            self._sync_manager_cfg()
            return {"ok": True, "has_key": bool(cleaned), "note": note}
        except ai_accounts.AccountSetupError as e:
            return {"ok": False, "error": str(e)}

    def save_munsit_key(self, key: str) -> dict:
        cleaned = str(key or "").strip()
        try:
            save_api_key(self._cfg.env_path, cleaned, MUNSIT_KEY)
            self._cfg.munsit_api_key = cleaned or None
            return {"ok": True, "has_key": bool(cleaned)}
        except OSError as e:
            return {"ok": False, "error": f"Couldn't save Munsit key: {e}"}

    def set_orchestrator(self, account: str = "", model: str = "") -> dict:
        return self.save_settings(
            {
                "orchestrator_account": str(account or "").strip(),
                "orchestrator_model": str(model or "").strip(),
            }
        )

    # ----- Settings & Voice -----

    def get_settings(self) -> dict:
        data = self._cfg.to_yaml_dict()
        data["has_api_key"] = self._cfg.has_api_key
        data["has_openrouter_key"] = self._cfg.has_openrouter_key
        data["has_gemini_key"] = self._cfg.has_gemini_key
        data["has_munsit_key"] = self._cfg.has_munsit_key
        data["app_dir"] = str(self._cfg.app_dir)
        data["version"] = __version__
        try:
            data["autostart"] = bool(self._autostart.is_installed(self._autostart_cfg()))
        except Exception:
            data["autostart"] = False
        data["explorer_menu"] = self._explorer.is_on()  # None: not on Windows
        return data

    def save_settings(self, patch) -> dict:
        if not isinstance(patch, dict):
            return {"ok": False, "error": "Invalid settings payload."}
        if refused := policy.refused_settings(patch, self._cfg.app_dir):
            patch = {k: v for k, v in patch.items() if k not in refused}
            if not patch:
                return {"ok": False, "error": next(iter(refused.values()))}
            log.info("Codoh: a rule keeps these settings: %s", ", ".join(refused))
        before_theme = self._cfg.theme
        before_voice = self._cfg.voice_notify
        before_bridge = self._cfg.abdoh_bridge
        before_phone = self._cfg.phone
        before_page = for_page(self._cfg)
        try:
            save_config(self._cfg, patch)
        except Exception as e:
            log.exception("Couldn't save Codoh settings")
            return {"ok": False, "error": str(e)}

        self._sync_manager_cfg()
        self._voice.reconfigure()

        if self._cfg.theme != before_theme:
            if self._window is not None and hasattr(self._window, "set_theme"):
                self._window.set_theme(self._cfg.theme)
            hub = getattr(self._phone, "hub", None)
            if hub is not None and hasattr(hub, "set_theme"):
                hub.set_theme(self._cfg.theme)
            self._bus.emit("setting_changed", {"key": "theme", "value": self._cfg.theme})
            self._state.feed("setting_changed", {"key": "theme", "value": self._cfg.theme})

        if (page := for_page(self._cfg)) != before_page:
            hub = getattr(self._phone, "hub", None)
            if hub is not None and hasattr(hub, "set_page"):
                hub.set_page(page)
            self._state.feed("page_settings", page)

        if self._cfg.voice_notify != before_voice:
            self._bus.emit("voice", self._cfg.voice_notify)
            self._state.feed("voice", self._cfg.voice_notify)

        if self._cfg.abdoh_bridge != before_bridge and self._on_bridge_toggle is not None:
            try:
                self._on_bridge_toggle(bool(self._cfg.abdoh_bridge))
            except Exception:
                log.exception("Couldn't toggle Codoh IPC bridge")

        if self._cfg.phone != before_phone:
            try:
                if self._on_phone_toggle is not None:
                    self._on_phone_toggle(bool(self._cfg.phone))
                elif self._phone is not None:
                    if self._cfg.phone and hasattr(self._phone, "start"):
                        self._phone.start()
                    elif not self._cfg.phone and hasattr(self._phone, "stop"):
                        self._phone.stop()
            except Exception:
                log.exception("Couldn't toggle Codoh phone server")

        return {"ok": True, "settings": self.get_settings()}

    def _settings_by_voice(self, patch: dict) -> dict:
        """A setting changed on a call or through Abdoh: done as the settings page does it, which
        shows it when it's open."""
        if "autostart" in patch:
            done = self.autostart_set(bool(patch["autostart"]))
        elif "explorer_menu" in patch:
            done = self.explorer_menu_set(bool(patch["explorer_menu"]))
        else:
            done = self.save_settings(patch)
        self._state.feed("settings")
        return done

    # ----- Themes the user makes (codoh/custom_themes.py) -----

    def themes_custom(self) -> dict:
        self._themes_stamp = custom_themes.stamp(self._cfg.app_dir)
        return {"ok": True, "themes": self._themes_list()}

    def _themes_list(self) -> list[dict]:
        """The user's themes, each with its latest chat (for "Edit with AI" and its line)."""
        found = custom_themes.all_themes(self._cfg.app_dir)
        for theme in found:
            try:
                chat = self._manager.theme_chat(theme["id"], theme.get("name", ""))
            except Exception:
                chat = None
            theme["chat"] = None
            if chat:
                theme["chat"] = {"id": chat["id"], "updated": chat.get("updated") or 0}
        return found

    def _themes_changed(self) -> None:
        """Twice a second at most (the page's poll): a theme's files changed, so the window and
        the phone show it now, while the AI is still writing it."""
        now = time.monotonic()
        if now - getattr(self, "_themes_checked", 0.0) < 0.45:
            return
        self._themes_checked = now
        mark = custom_themes.stamp(self._cfg.app_dir)
        if mark == getattr(self, "_themes_stamp", None):
            return
        self._themes_stamp = mark
        found = self._themes_list()
        self._state.feed("themes", found)
        hub = getattr(self._phone, "hub", None)
        if hub is not None and hasattr(hub, "set_custom_themes"):
            hub.set_custom_themes(found)
        if custom_themes.is_custom(self._cfg.theme) and self._window is not None:
            if hasattr(self._window, "set_theme"):
                self._window.set_theme(self._cfg.theme)  # dark or light may have changed

    def _themes_again(self) -> None:
        """The themes changed here: the page and the phone get the list now."""
        self._themes_stamp, self._themes_checked = None, 0.0
        self._bus.wake()

    def theme_create(self, name: str = "", wish: str = "", start=None) -> dict:
        """A new theme, worn at once, and a chat in the Themes folder where the user's own AI
        makes it: from `wish` straight away, or from what they type next."""
        try:
            made = custom_themes.create(
                self._cfg.app_dir, str(name or ""), start if isinstance(start, dict) else None
            )
        except OSError as e:
            return {"ok": False, "error": f"Couldn't make the theme's folder: {e}"}
        theme = made["theme"]
        self._themes_again()
        saved = self.save_settings({"theme": theme["id"]})
        if not saved.get("ok"):
            return saved
        chat = self._manager.new_chat(made["root"])
        if not chat.get("ok"):
            return {"ok": True, "theme": theme, "chat": None, "error": chat.get("error", "")}
        chat_id = chat["chat"]["id"]
        slug = theme["id"].removeprefix(custom_themes.PREFIX)
        try:
            self._manager.rename(chat_id, f"Theme: {theme['name']}")
            self._manager.tag_theme(chat_id, theme["id"])
        except Exception:
            log.debug("Codoh: couldn't name the theme's chat", exc_info=True)
        wish = str(wish or "").strip()
        if wish:
            self._manager.send(chat_id, theme_prompt(slug, theme["name"], wish))
        return {"ok": True, "theme": theme, "chat": chat_id, "sent": bool(wish), "slug": slug}

    def theme_edit(self, theme_id: str) -> dict:
        """A chat to change one of the user's themes (it's worn while they do)."""
        theme = custom_themes.load(self._cfg.app_dir, str(theme_id or ""))
        if theme is None:
            return {"ok": False, "error": "That theme is gone."}
        if self._cfg.theme != theme["id"]:
            self.save_settings({"theme": theme["id"]})
        slug = theme["id"].removeprefix(custom_themes.PREFIX)
        earlier = self._manager.theme_chat(theme["id"], theme.get("name", ""))
        if earlier is not None:  # go on where the user and their AI left off
            return {"ok": True, "chat": earlier["id"], "slug": slug, "theme": theme,
                    "reused": True}  # fmt: skip
        chat = self._manager.new_chat(str(custom_themes.root(self._cfg.app_dir)))
        if not chat.get("ok"):
            return chat
        chat_id = chat["chat"]["id"]
        try:
            self._manager.rename(chat_id, f"Theme: {theme['name']}")
            self._manager.tag_theme(chat_id, theme["id"])
        except Exception:
            log.debug("Codoh: couldn't name the theme's chat", exc_info=True)
        return {"ok": True, "chat": chat_id, "slug": slug, "theme": theme}

    def theme_delete(self, theme_id: str) -> dict:
        theme_id = str(theme_id or "")
        if self._cfg.theme == theme_id:
            self.save_settings({"theme": "system"})
        done = custom_themes.delete(self._cfg.app_dir, theme_id)
        self._themes_again()
        return done

    def set_voice_notify(self, on: bool) -> dict:
        return self.save_settings({"voice_notify": bool(on)})

    def microphones(self) -> dict:
        """What's connected right now: {"devices": [{"name", "default", "chosen"}], "current":
        your choice ("" = the default), "connected": is your choice plugged in?}. Windows is
        asked each time: sounddevice keeps the list it read when Codoh started."""
        current = str(getattr(self._cfg, "mic_device", "") or "")
        try:
            now = self._snapshot()
        except Exception:
            log.debug("Couldn't read Windows' microphones", exc_info=True)
            now = None
        try:
            found = (
                [{"name": n, "default": i == now.microphone} for i, n in now.microphones]
                if now is not None
                else input_devices()
            )
        except Exception:
            log.debug("Couldn't list microphones", exc_info=True)
            found = []
        devices = [{**d, "chosen": same_name(d["name"], current)} for d in found]
        return {
            "devices": devices,
            "current": current,
            "connected": not current or any(d["chosen"] for d in devices),
        }

    def voice_models_status(self) -> dict:
        return self._voice.voice_models_status()

    def download_voice_model(self, kind: str, model_id: str = "") -> dict:
        return self._voice.download_voice_model(str(kind or ""), str(model_id or ""))

    def test_voice(self, text: str = "Codoh voice is ready.") -> dict:
        return self._voice.test_voice(str(text or "Codoh voice is ready."))

    # ----- Phone PWA hooks (plugged in cleanly by Story 285's CodohPhoneServer) -----

    def phone_state(self) -> dict:
        if self._phone is not None and hasattr(self._phone, "state"):
            try:
                return dict(self._phone.state())
            except Exception as e:
                log.warning("Codoh phone_state failed: %s", e)
        tailscale = {"installed": False, "signed_in": False, "shared": False, "address": ""}
        try:
            from abdoh_core.phone.tailscale import Tailscale

            tailscale = Tailscale(https_port=self._cfg.phone_https_port).state(self._cfg.phone_port)
        except Exception:
            pass
        return {
            "available": self._phone is not None,
            "enabled": bool(self._cfg.phone),
            "running": bool(getattr(self._phone, "running", False)),
            "port": int(self._cfg.phone_port),
            "https_port": int(self._cfg.phone_https_port),
            "phone_terminal": policy.phone_terminal(self._cfg),
            "phones": [],
            "tailscale": tailscale,
        }

    def phone_toggle(self, on: bool) -> dict:
        res = self.save_settings({"phone": bool(on)})
        if not res.get("ok"):
            return res
        return {"ok": True, "phone": self.phone_state()}

    def phone_pair_code(self) -> dict:
        if self._phone is None or not hasattr(self._phone, "pair_code"):
            return {"ok": False, "error": "Enable Codoh Phone App first."}
        try:
            return dict(self._phone.pair_code())
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def phone_unpair(self, phone_id: str) -> dict:
        if self._phone is None or not hasattr(self._phone, "unpair"):
            return {"ok": False, "error": "Phone server isn't running."}
        try:
            return dict(self._phone.unpair(str(phone_id or "")))
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def phone_tailscale_share(self) -> dict:
        if self._phone is not None and hasattr(self._phone, "tailscale_share"):
            try:
                return dict(self._phone.tailscale_share())
            except Exception as e:
                return {"ok": False, "error": str(e)}
        try:
            from abdoh_core.phone.tailscale import Tailscale

            ts = Tailscale(https_port=self._cfg.phone_https_port)
            return {**ts.share(self._cfg.phone_port), "phone": self.phone_state()}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def phone_tailscale_unshare(self) -> dict:
        if self._phone is not None and hasattr(self._phone, "tailscale_unshare"):
            try:
                return dict(self._phone.tailscale_unshare())
            except Exception as e:
                return {"ok": False, "error": str(e)}
        try:
            from abdoh_core.phone.tailscale import Tailscale

            ts = Tailscale(https_port=self._cfg.phone_https_port)
            if not ts.unshare():
                return {"ok": False, "error": "Couldn't stop sharing Codoh on Tailscale.",
                        "phone": self.phone_state()}  # fmt: skip
            return {"ok": True, "phone": self.phone_state()}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ----- your other computers (codoh/machines.py) -----

    def _other(self, work) -> dict:
        """One of the calls below, when this Codoh can have other computers at all."""
        if self._machines is None:
            return {"ok": False, "error": "That isn't available right now.", "machines": []}
        return work(self._machines)

    def machines_state(self) -> dict:
        return self._other(lambda _: self._phone.machines_state())

    def machines_on(self) -> dict:
        """What the other computers need to reach this one: the door, shared over Tailscale."""
        if not self._cfg.phone:
            done = self.phone_toggle(True)
            if not done.get("ok"):
                return done
        return self.phone_tailscale_share()

    def machines_find(self) -> dict:
        return self._other(lambda all: {"ok": True, "found": all.find()})

    def machines_code(self) -> dict:
        return self._other(lambda all: all.code())

    def machines_connect(self, address: str, code: str) -> dict:
        return self._other(lambda all: all.connect(str(address or ""), str(code or "")))

    def machines_forget(self, machine_id: str) -> dict:
        return self._other(lambda all: all.forget(str(machine_id or "")))

    def codoh_move_look(self, chat_id: str, to: str = "") -> dict:
        """What a move would take: does it work now, and which private files are there?"""
        return self._other(lambda all: all.move_look(str(chat_id or ""), str(to or "")))

    def codoh_move(self, chat_id: str, to: str = "", how: str = "wait", private=None) -> dict:
        """Take a chat to another computer ("": this one), with its code and unsaved changes."""
        names = [str(p) for p in private or []]
        return self._other(lambda all: all.move(str(chat_id), str(to or ""), str(how), names))

    def codoh_moving(self) -> list[dict]:
        return self._machines.moving() if self._machines is not None else []

    def codoh_move_cancel(self, move: str) -> dict:
        return self._other(lambda all: all.move_cancel(str(move or "")))

    def codoh_move_stay(self, chat_id: str) -> dict:
        """A chat that moved away is used here again, from where it was."""
        return self._other(lambda all: all.move_stay(str(chat_id or "")))

    # ----- Abdoh Link -----

    def abdoh_link_state(self) -> dict:
        exe = _installed_abdoh_exe()
        installed = exe is not None or not getattr(sys, "frozen", False)
        enabled = bool(self._cfg.abdoh_bridge)
        record = self._abdoh.info() if enabled else None
        connected = False
        version = ""
        listening = False
        if record is not None:
            version = record.version
            pong = self._abdoh.get("/ipc/ping", timeout=0.8)
            if isinstance(pong, dict) and pong.get("ok"):
                connected = True
                version = str(pong.get("version") or version)
                listening = bool(pong.get("listening", False))
        return {
            "enabled": enabled,
            "connected": connected,
            "running": record is not None,
            "version": version,
            "listening": listening,
            "installed": installed,
            "exe": str(exe) if exe else "",
        }

    def launch_abdoh(self) -> dict:
        exe = _installed_abdoh_exe()
        if exe is not None:
            cmd = [str(exe), "run", "--show"]
        elif not getattr(sys, "frozen", False):
            cmd = [sys.executable, "-m", "abdoh", "run", "--show"]
        else:
            return {"ok": False, "error": "Abdoh isn't installed on this computer."}
        try:
            self._popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=NO_WINDOW,
            )
            return {"ok": True, "launched": True}
        except OSError as e:
            return {"ok": False, "error": f"Couldn't launch Abdoh: {e}"}

    # ----- App lifecycle, updates, autostart -----

    def app_info(self) -> dict:
        try:
            auto = bool(self._autostart.is_installed(self._autostart_cfg()))
        except Exception:
            auto = False
        return {
            "app": "Codoh",
            "version": __version__,
            "app_dir": str(self._cfg.app_dir),
            "theme": self._cfg.theme,
            "autostart": auto,
            "frozen": bool(getattr(sys, "frozen", False)),
        }

    def check_update(self, force: bool = False) -> dict:
        if not force and not self._cfg.check_updates:
            return {"available": False, "current": __version__}
        checker = self._check_for_update
        if checker is None:
            latest = core_updates.check_for_update(
                __version__,
                state_path=self._update_state_path(),
                force=bool(force),
                asset=CODOH_UPDATE_ASSET,
            )
        else:
            latest = checker(force=bool(force))
        if not latest:
            return {"available": False, "current": __version__}
        return {
            "available": True,
            "current": __version__,
            **latest,
            "installing": self._update_job().status,
        }

    def _update_job(self) -> core_updates.Updater:
        if self._updater is None:
            self._updater = core_updates.Updater(
                on_status=lambda st: self._state.feed("update", st),
                on_ready=self._close_for_update,
                display_name="Codoh",
                exe_name=CODOH_EXE_NAME,
                asset_prefix="Codoh-Setup",
            )
        return self._updater

    def install_update(self) -> dict:
        checker = self._check_for_update
        if checker is None:
            latest = core_updates.check_for_update(
                __version__,
                state_path=self._update_state_path(),
                force=False,
                asset=CODOH_UPDATE_ASSET,
            )
        else:
            latest = checker(force=False)
        if not latest:
            return {"state": "failed", "error": "You already have the latest version."}
        return self._update_job().install(latest)

    def update_status(self) -> dict:
        return dict(self._update_job().status)

    def _close_for_update(self) -> None:
        def close() -> None:
            time.sleep(UPDATE_CLOSE_SECONDS)
            self._bus.emit("quit")

        threading.Thread(target=close, name="codoh-update-close", daemon=True).start()

    def autostart_set(self, on: bool) -> dict:
        wanted = bool(on)
        cfg = self._autostart_cfg()
        try:
            msg = self._autostart.install(cfg) if wanted else self._autostart.uninstall(cfg)
            return {"ok": True, "enabled": wanted, "message": msg}
        except Exception as e:
            log.exception("Couldn't change Codoh autostart")
            return {"ok": False, "error": str(e)}

    def explorer_menu_set(self, on: bool) -> dict:
        """ "Open in Codoh" in Explorer's menu of a folder."""
        try:
            self._explorer.switch(bool(on))
            return {"ok": True}
        except OSError as e:
            log.exception("Couldn't change Explorer's menu")
            return {"ok": False, "error": f"Couldn't change Explorer's menu: {e.strerror or e}"}

    def restart_app(self) -> dict:
        if self._window is not None:
            self._window.restart_requested = True
        self._bus.emit("restart")
        return {"ok": True}

    def quit_app(self) -> dict:
        self._bus.emit("quit")
        return {"ok": True}

    def hide_window(self) -> None:
        if self._window is not None and hasattr(self._window, "hide"):
            self._window.hide()

    def open_link(self, url: str) -> bool:
        target = str(url or "").strip()
        web = target.lower().startswith(("https://", "http://"))
        if not web and not MAIL_TO.fullmatch(target):
            return False
        self._open_url(target)
        return True

    # ----- High-priority workbench API (PRs, Design Mode, PTY, Reviews, MCP, Issues, Config) -----

    def codoh_pr_status(self, folder: str, repo: str = "") -> dict:
        from codoh.engine import prs

        return prs.status(folder, repo)

    def codoh_pr_draft(self, folder: str, repo: str = "", base: str = "") -> dict:
        from codoh.engine import prs

        strip = policy.conventions(self._cfg.app_dir)["strip_co_author"]
        return prs.draft_pr(folder, repo, base=base, strip_co_author=strip)

    def codoh_pr_create(
        self,
        folder: str,
        repo: str = "",
        title: str = "",
        body: str = "",
        base: str = "",
        draft: bool = False,
    ) -> dict:
        from codoh.engine import prs

        strip = policy.conventions(self._cfg.app_dir)["strip_co_author"]
        return prs.create(
            folder,
            repo,
            title=title,
            body=body,
            base=base,
            draft=bool(draft),
            strip_co_author=strip,
        )

    def codoh_preview_proxy(self, url: str) -> dict:
        return self._manager.preview_proxy_url(url)

    def codoh_read_to_edit(self, folder: str, path: str) -> dict:
        return workspace.read_to_edit(folder, path)

    def codoh_write_file(self, folder: str, path: str, content: str, stamp: str = "") -> dict:
        return workspace.write_file(folder, path, content, str(stamp or ""))

    def codoh_review_list(self, chat_id: str) -> dict:
        items = self._manager.reviews.list(chat_id)
        return {"ok": True, "comments": items, "count": len(items)}

    def codoh_review_add(
        self,
        chat_id: str,
        path: str,
        line: int,
        comment: str,
        side: str = "new",
        code: str = "",
    ) -> dict:
        return self._manager.reviews.add(
            chat_id, path=path, line=line, comment=comment, side=side, code=code
        )

    def codoh_review_delete(self, chat_id: str, comment_id: str) -> dict:
        return self._manager.reviews.delete(chat_id, comment_id)

    def codoh_review_submit(self, chat_id: str, send: bool = True) -> dict:
        compiled = self._manager.reviews.compile_prompt(chat_id, clear=False)
        if not compiled.get("ok") or not send:
            return compiled
        sent = self._manager.send(chat_id, compiled["text"])
        if not sent.get("ok"):  # they stay, to send again
            return {"ok": False, "error": sent.get("error") or "Couldn't send them."}
        self._manager.reviews.sent(chat_id, compiled["ids"])
        return {**compiled, "sent": sent}

    def codoh_pty_new(self, chat_id: str, name: str = "", cols: int = 100, rows: int = 28) -> dict:
        return self._manager.pty_new(chat_id, name=name, cols=cols, rows=rows)

    def codoh_pty_agent_cli(self, chat_id: str, cols: int = 100, rows: int = 28) -> dict:
        return self._manager.pty_agent_cli(chat_id, cols=cols, rows=rows)

    def codoh_pty_input(self, chat_id: str, term_id: str, data: str) -> dict:
        return self._manager.pty_input(chat_id, term_id, data)

    def codoh_pty_resize(self, chat_id: str, term_id: str, cols: int, rows: int) -> dict:
        return self._manager.pty_resize(chat_id, term_id, cols, rows)

    def codoh_pty_poll(self, chat_id: str, term_id: str, since: int = 0) -> dict:
        return self._manager.pty_poll(chat_id, term_id, since=since)

    def codoh_pty_close(self, chat_id: str, term_id: str) -> dict:
        return self._manager.pty_close(chat_id, term_id)

    def codoh_mcp_list(self, folder: str = "") -> dict:
        from codoh.engine import mcp

        return mcp.list_servers(folder, kept=self._cfg.app_dir)

    def codoh_mcp_save(self, folder: str, server: dict) -> dict:
        from codoh.engine import mcp

        return mcp.save_server(folder, server, kept=self._cfg.app_dir)

    def codoh_mcp_toggle(
        self, folder: str, name: str, enabled: bool, scope: str = "project"
    ) -> dict:
        from codoh.engine import mcp

        return mcp.toggle_server(folder, name, enabled, scope, kept=self._cfg.app_dir)

    def codoh_mcp_delete(self, folder: str, name: str, scope: str = "project") -> dict:
        from codoh.engine import mcp

        return mcp.delete_server(folder, name, scope, kept=self._cfg.app_dir)

    def codoh_mcp_endpoint(self) -> dict:
        """How another agent or editor starts Codoh's own MCP server."""
        from codoh.engine import mcp

        command, *args = mcp.command()
        return {
            "ok": True,
            "command": command,
            "args": args,
            "typed": subprocess.list2cmdline([command, *args]),
            "tools": [{"name": t["name"], "about": t["description"]} for t in mcp.TOOLS],
        }

    def codoh_issues_list(self, folder: str, provider: str = "github", query: str = "") -> dict:
        return self._manager.issues(str(folder or ""), str(provider or ""), str(query or ""))

    def codoh_issue_keys(self, keys: dict) -> dict:
        """Linear's or Jira's keys, kept in Codoh's .env like the other keys."""
        from codoh.engine import issues

        try:
            for name, value in (keys or {}).items():
                if name in issues.KEYS:
                    save_api_key(self._cfg.env_path, "".join(str(value or "").split()), name)
        except OSError as e:
            return {"ok": False, "error": f"Couldn't keep it: {e.strerror or e}"}
        return {"ok": True}

    def codoh_issue_start(self, folder: str, issue: dict, use_copy: bool = True) -> dict:
        return self._manager.start_issue(folder, issue, use_copy=bool(use_copy))

    def codoh_project_config(self, folder: str) -> dict:
        from codoh.engine import parcel, project_config

        cfg = project_config.load(folder)
        root = parcel.top(Path(folder)) if folder and Path(folder).is_dir() else None
        allowed = self._manager.trusted.allows(root or folder, cfg["setup"])
        return {**cfg, "allowed": allowed}

    def codoh_project_config_allow(self, folder: str, on: bool, shown: list) -> dict:
        """The setup commands you saw (`shown`) may run by themselves in this project's copies."""
        from codoh.engine import parcel, project_config

        setup = project_config.load(folder)["setup"]
        if on and setup != [str(c) for c in shown or []]:
            return {"ok": False, "error": "The commands changed meanwhile. Look at them again."}
        self._manager.trusted.set(parcel.top(Path(folder)) or folder, setup, bool(on))
        return {"ok": True}

    def codoh_project_config_init(self, folder: str) -> dict:
        from codoh.engine import project_config

        made = project_config.init_template(folder)
        return {**made, "config": self.codoh_project_config(folder)} if made.get("ok") else made

    # ----- one task for several chats, goals, your own agents, secrets, other computers -----

    def together_list(self) -> dict:
        return {"ok": True, "groups": self._manager.together.list()}

    def race_start(self, folder: str, prompt: str, models: list) -> dict:
        return self._manager.together.race(folder, prompt, models)

    def together_take(self, group_id: str, chat_id: str) -> dict:
        return self._manager.together.take(group_id, chat_id)

    def together_forget(self, group_id: str) -> dict:
        return self._manager.together.forget(group_id)

    def workspaces_list(self) -> dict:
        from codoh.engine import workspaces

        return {"ok": True, "workspaces": workspaces.list_workspaces(self._cfg.app_dir)}

    def workspace_save(self, name: str, folders: list, ws_id: str = "") -> dict:
        from codoh.engine import workspaces

        return workspaces.save_workspace(self._cfg.app_dir, name, folders, ws_id=ws_id)

    def workspace_delete(self, ws_id: str) -> dict:
        from codoh.engine import workspaces

        return workspaces.delete_workspace(self._cfg.app_dir, ws_id)

    def workspace_status(self, ws_id: str) -> dict:
        from codoh.engine import workspaces

        return workspaces.workspace_status(self._cfg.app_dir, ws_id)

    def workspace_task(self, ws_id: str, prompt: str) -> dict:
        return self._manager.workspace_task(ws_id, prompt)

    def goal_stop(self, chat_id: str) -> dict:
        return self._manager.goal_stop(chat_id)

    def goal_go_on(self, chat_id: str) -> dict:
        return self._manager.goal_go_on(chat_id)

    def own_agents(self) -> dict:
        return self._manager.own_agents.listed()

    def own_agent_add(self, preset_id: str) -> dict:
        return self._manager.own_agents.add_preset(preset_id)

    def own_agent_save(self, spec: dict) -> dict:
        return self._manager.own_agents.save(spec)

    def own_agent_delete(self, agent_id: str) -> dict:
        return self._manager.own_agents.delete(agent_id)

    def secrets_list(self) -> dict:
        try:
            return {"ok": True, "secrets": self._manager.secrets.list_names()}
        except OSError as e:
            return {"ok": False, "error": str(e), "secrets": []}

    def secret_save(self, name: str, value: str, env_var: str = "") -> dict:
        return self._manager.secret_set(name, value, env_var)

    def secret_delete(self, name: str) -> dict:
        return self._manager.secrets.delete_secret(name)

    def ssh_list(self) -> dict:
        from codoh.engine import ssh_remote

        return {"ok": True, "hosts": ssh_remote.list_hosts(self._cfg.app_dir)}

    def ssh_save(self, host: dict) -> dict:
        from codoh.engine import ssh_remote

        host = host if isinstance(host, dict) else {}
        known = ("name", "target", "port", "identity_file", "root_dir", "host_id")
        given = {k: host[k] for k in known if host.get(k)}
        return ssh_remote.save_host(self._cfg.app_dir, **{"target": "", **given})

    def ssh_delete(self, host_id: str) -> dict:
        from codoh.engine import ssh_remote

        return ssh_remote.delete_host(self._cfg.app_dir, host_id)

    def _on_host(self, host_id: str, work) -> dict:
        from codoh.engine import ssh_remote

        host = ssh_remote.find(self._cfg.app_dir, host_id)
        if host is None:
            return {"ok": False, "error": "That computer isn't in your list any more."}
        return work(ssh_remote, host)

    def ssh_test(self, host_id: str) -> dict:
        return self._on_host(host_id, lambda ssh, host: ssh.test_connection(host))

    def ssh_worktree(self, host_id: str, repo: str, branch: str) -> dict:
        return self._on_host(
            host_id, lambda ssh, host: ssh.create_remote_worktree(host, repo, branch)
        )

    def ssh_worktrees(self, host_id: str, repo: str) -> dict:
        return self._on_host(host_id, lambda ssh, host: ssh.list_remote_worktrees(host, repo))

    def ssh_terminal(self, host_id: str, folder: str = "", cols: int = 100, rows: int = 28) -> dict:
        return self._manager.ssh_terminal(host_id, folder, int(cols), int(rows))

    def tunnel_state(self) -> dict:
        return {"ok": True, **self._manager.tunnel.status()}

    def tunnel_start(self) -> dict:
        """The phone page at a public address, and the code that pairs a phone with it there."""
        if self._phone is None:
            return {"ok": False, "error": "The phone app isn't available right now."}
        if not self._phone.running:
            self.phone_toggle(True)
            if not self._phone.running:
                why = self._phone.error or "The phone app couldn't start."
                return {"ok": False, "error": why}
        found = self._manager.tunnel.start(self._phone.port)
        return {**found, "pair": self._phone.pair_code(found["url"])} if found["ok"] else found

    def tunnel_stop(self) -> dict:
        return self._manager.tunnel.stop()

    # ----- a team's chat, programs that start chats, and the rules (bots.py, policy.py) -----

    def bots_get(self) -> dict:
        return {**self._manager.bots.shown(), "address": self._hook_address()}

    def bots_save(self, patch: dict) -> dict:
        return {**self._manager.bots.save(patch), "address": self._hook_address()}

    def bots_test(self) -> dict:
        return self._manager.bots.test()

    def bots_find_telegram(self, token: str = "") -> dict:
        return self._manager.bots.find_telegram(token)

    def _hook_address(self) -> str:
        """Where programs reach Codoh now ("": the phone page is off)."""
        from codoh.engine.bots import ROUTE

        if self._phone is None or not self._phone.running:
            return ""
        return self._phone.base(self._manager.tunnel.status()["url"]) + ROUTE

    def rules_get(self) -> dict:
        return policy.status(self._cfg.app_dir)

    def conventions_save(self, patch: dict) -> dict:
        return policy.save_conventions(self._cfg.app_dir, patch)

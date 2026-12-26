"""Standalone Codoh desktop window: pywebview hosting src/codoh/ui/web + shared abdoh_core/web."""

from __future__ import annotations

import logging
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

from abdoh_core import webview_util as _wv
from abdoh_core.events import Bus
from abdoh_core.web import SHARED_WEB_DIR
from abdoh_core.webview_util import (
    LocalAssetServer,
    apply_window_theme,
    ask_for_zip,
    ask_where_to_save,
    forget_answered,
    forget_old_page,
    own_window_focused,
    set_zoom,
    watch_zoom,
)
from codoh import themes
from codoh.config import CodohConfig
from codoh.engine.manager import CodohManager
from codoh.ui.api import CodohApi, CodohUiState
from codoh.voice_service import CodohVoiceService

log = logging.getLogger(__name__)

WEB_DIR = Path(__file__).resolve().parent / "web"
INDEX = WEB_DIR / "index.html"
STORAGE = Path.home() / ".codoh" / "webview"

WINDOW_TITLE = "Codoh"
DEFAULT_WIDTH = 1280
DEFAULT_HEIGHT = 820
MIN_SIZE = (820, 560)
STATUS_TICK_SECONDS = 1.0


def page_stamp(version: str, web_dir: Path | None = None, *extra_dirs: Path) -> str:
    """Version plus fingerprint of Codoh's desktop UI files + shared abdoh_core/web assets."""
    if web_dir is None:
        dirs = (WEB_DIR, SHARED_WEB_DIR, *extra_dirs)
    else:
        dirs = (web_dir, *extra_dirs)
    return _wv.page_stamp(version, *dirs)


def shift_held() -> bool:
    """Is Shift held down right now (Windows)? Codoh then opens without the user's mods."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        return bool(ctypes.windll.user32.GetAsyncKeyState(0x10) & 0x8000)
    except Exception:
        return False


def manager_tray_status(manager: CodohManager) -> tuple[str, str]:
    """Compute (status_key, detail) for the tray icon from CodohManager's live chats."""
    running, waiting = manager.activity()
    if waiting:
        return ("waiting", f"{waiting} waiting for your input")
    if running:
        noun = "chat" if running == 1 else "chats"
        return ("working", f"{running} {noun} working…")
    return ("idle", "")


class CodohWindow:
    """Standalone pywebview desktop window for Codoh.

    Closes to tray unless quitting, keeping background coding agents and the optional phone PWA
    alive.
    """

    def __init__(
        self,
        bus: Bus,
        cfg: CodohConfig,
        manager: CodohManager,
        voice: CodohVoiceService,
        *,
        start_hidden: bool = False,
        tray=None,
        phone_server=None,
        on_bridge_toggle: Callable[[bool], None] | None = None,
        on_phone_toggle: Callable[[bool], None] | None = None,
        webview_mod=None,
        asset_server: LocalAssetServer | None = None,
    ) -> None:
        if webview_mod is None:
            import webview as webview_mod

        self.bus = bus
        self.cfg = cfg
        self.manager = manager
        self.voice = voice
        self.tray = tray
        self._webview = webview_mod
        self._quitting = threading.Event()
        self.restart_requested = False

        self._open = not start_hidden
        self._minimized = False
        self._maximized = False
        self._focused = not start_hidden
        self._theme = getattr(cfg, "theme", "system") or "system"
        self._last_status_check = 0.0

        self.state = CodohUiState(voice_notify=cfg.voice_notify, theme=self._theme)
        self.api = CodohApi(
            cfg,
            manager,
            voice,
            bus=bus,
            state=self.state,
            window=self,
            phone_server=phone_server,
            on_bridge_toggle=on_bridge_toggle,
            on_phone_toggle=on_phone_toggle,
        )
        mods = Path(cfg.app_dir) / "mods"  # the user's mods (codoh/mods.py), served as /mods/
        self._assets = (
            asset_server
            if asset_server is not None
            else LocalAssetServer(
                WEB_DIR,
                SHARED_WEB_DIR,
                mounts={"mods": mods},
                port_file=Path(cfg.app_dir) / "page_port.txt",
            )
        )
        page_url = self._assets.url("index.html") + f"?theme={self._theme}"
        if shift_held():  # Shift while Codoh opens: without mods (story 325)
            page_url += "&safe=1"
        self._page_url = page_url
        self.window = self._webview.create_window(
            WINDOW_TITLE,
            url=page_url,
            js_api=self.api,
            width=DEFAULT_WIDTH,
            height=DEFAULT_HEIGHT,
            min_size=MIN_SIZE,
            hidden=start_hidden,
            text_select=True,
            background_color=themes.frame(self._theme, cfg.app_dir),
        )
        self.window.events.closing += self._on_closing
        if hasattr(self.window.events, "before_show"):
            self.window.events.before_show += self._first_zoom
        if hasattr(self.window.events, "shown"):
            self.window.events.shown += self._paint_frame
        if hasattr(self.window.events, "minimized"):
            self.window.events.minimized += lambda: self._sized(minimized=True)
        if hasattr(self.window.events, "restored"):
            self.window.events.restored += lambda: self._sized(maximized=False)
        if hasattr(self.window.events, "maximized"):
            self.window.events.maximized += lambda: self._sized(maximized=True)

    # ----- window visibility / focus hooks for CodohManager -----

    def is_open(self) -> bool:
        return bool(self._open)

    def is_focused(self) -> bool:
        if not self._open:
            return False
        os_focus = own_window_focused()
        return self._focused if os_focus is None else bool(os_focus)

    def _sized(self, minimized: bool = False, maximized: bool | None = None) -> None:
        self._minimized = minimized
        if maximized is not None:
            self._maximized = maximized
        self._open = not minimized
        if minimized:
            self._focused = False

    def _on_closing(self):
        """Closing the window hides it to the tray unless Codoh is quitting."""
        if self._quitting.is_set():
            return True
        self.hide()
        return False

    def set_theme(self, theme: str) -> None:
        self._theme = str(theme or "system")
        self._paint_frame()

    def _paint_frame(self) -> None:
        """The title bar in the colour of the frame around the panes: the window is one piece."""
        app_dir = getattr(self.cfg, "app_dir", None)
        apply_window_theme(
            self.window,
            themes.is_dark(self._theme, app_dir),
            title=WINDOW_TITLE,
            frame=themes.frame(self._theme, app_dir),
        )

    # ----- the text size (ABDOH_EPIC_27.md) -----

    def _first_zoom(self) -> None:
        """Before the window shows, so nothing jumps."""
        set_zoom(self.window, self.api.text_percent())
        watch_zoom(self.window, self.api.text_turned)

    def set_zoom(self, percent: int) -> None:
        set_zoom(self.window, percent)

    def show(self) -> None:
        self.window.show()
        if self._minimized:
            maximized = self._maximized
            self.window.restore()
            if maximized:
                self.window.maximize()
            self._minimized = False
        self._open = True
        self._focused = True

    def hide(self) -> None:
        self.window.hide()
        self._open = False
        self._focused = False

    def pick_folder(self) -> str | None:
        dialogs = getattr(self._webview, "FileDialog", None)
        kind = dialogs.FOLDER if dialogs else self._webview.FOLDER_DIALOG
        chosen = self.window.create_file_dialog(kind)
        return str(chosen[0]) if chosen else None

    def pick_backup(self, save_as: str = "") -> str:
        """Where to save a backup with that name, or which one to load; "" when closed."""
        if save_as:
            return ask_where_to_save(self._webview, self.window, save_as)
        return ask_for_zip(self._webview, self.window)

    def pick_document(self, name: str) -> str:
        """Where to save a chat as a document with that name; "" when closed."""
        page = name.endswith(".html")
        kind = "Web page (*.html)" if page else "Markdown (*.md)"
        types = (kind, "All files (*.*)")
        return ask_where_to_save(self._webview, self.window, name, types)

    def pick_files(self, directory: str = "", allow_multiple: bool = True) -> list[str]:
        dialogs = getattr(self._webview, "FileDialog", None)
        kind = dialogs.OPEN if dialogs else self._webview.OPEN_DIALOG
        chosen = self.window.create_file_dialog(
            kind,
            directory=str(directory or ""),
            allow_multiple=bool(allow_multiple),
        )
        return [str(p) for p in (chosen or []) if p]

    def _open_project(self, folder: str) -> None:
        """The project's latest chat on the page, or a new one."""
        done = self.manager.latest_or_new(folder)
        if done.get("ok"):
            self.state.feed("codoh_open", done["chat"]["id"])
        else:
            log.warning("Codoh couldn't open %s: %s", folder, done.get("error"))

    # ----- event routing -----

    def route(self, kind: str, value=None) -> None:
        try:
            if kind == "status" and self.tray:
                self.tray.show_status(str(value or "idle"))
            elif kind == "voice" and self.tray:
                self.tray.show_voice(bool(value))
            elif kind == "codoh_notice" and self.tray and value:
                if own_window_focused() is not True:
                    self.tray.notify(str(value))
        except Exception:
            log.exception("Couldn't update Codoh tray")

        if kind == "show":
            self.show()
        elif kind == "safe_mode":  # the tray's "Open without mods"
            self.show()
            try:
                self.window.load_url(self._page_url.split("&safe=")[0] + "&safe=1")
            except Exception:
                log.exception("Couldn't open Codoh without mods")
        elif kind == "codoh_open":
            self.show()
            self.state.feed("codoh_open", str(value or ""))
        elif kind == "codoh_beside":  # a chat's id, "swap" or "close"
            self.show()
            self.state.feed("codoh_beside", str(value or ""))
        elif kind == "open_folder":  # Explorer's "Open in Codoh"
            self.show()
            threading.Thread(target=self._open_project, args=(str(value),), daemon=True).start()
        elif kind == "quit":
            self._end()
            self.window.destroy()
            self._stop_assets()
        elif kind == "restart":
            self.restart_requested = True
            self._end()
            self.window.destroy()
            self._stop_assets()
        else:
            if (
                kind == "setting_changed"
                and isinstance(value, dict)
                and value.get("key") == "theme"
                and value.get("value")
            ):
                self.set_theme(str(value["value"]))
            self.state.feed(kind, value)

    def _handle_request(self, action: str, arg=None) -> None:
        if action == "quit":
            self.route("quit", None)
        elif action == "voice":
            self.api.set_voice_notify(bool(arg))
        elif action == "window_focused":
            self._focused = bool(arg)

    def _sync_tray_status(self) -> None:
        if self.tray is None:
            return
        now = time.monotonic()
        if now - self._last_status_check < STATUS_TICK_SECONDS:
            return
        self._last_status_check = now
        key, detail = manager_tray_status(self.manager)
        self.tray.show_status(key, detail)

    def _drain_requests(self) -> list[tuple[str, object]]:
        items: list[tuple[str, object]] = []
        while True:
            req = self.bus.next_request(timeout=0)
            if req is None:
                return items
            items.append(req)

    def _end(self) -> None:
        """The window closes for good: whatever waits, waits no more."""
        self._quitting.set()
        self.state.close()
        self.manager.let_go()
        self.bus.wake()

    def _pump(self) -> None:
        while not self._quitting.is_set():
            for action, arg in self._drain_requests():
                try:
                    self._handle_request(action, arg)
                except Exception:
                    log.exception("Couldn't handle Codoh request %r", action)
            for kind, value in self.bus.pending_events():
                try:
                    self.route(kind, value)
                except Exception:
                    log.exception("Couldn't route Codoh event %r", kind)
            forget_answered(self.window)
            self._sync_tray_status()
            self.api.look_at_themes()
            self.api.look_at_chats()
            if not self._quitting.is_set():
                self.bus.wait(STATUS_TICK_SECONDS)

    def offer(self, path: Path, kind: str) -> str:
        """A link the page can load this one file from (a photo in Preview)."""
        return self._assets.offer(path, kind)

    def _stop_assets(self) -> None:
        assets = getattr(self, "_assets", None)
        if assets is not None:
            assets.stop()

    def mainloop(self) -> None:
        from codoh import __version__

        forget_old_page(STORAGE, page_stamp(__version__))
        gui = "edgechromium" if sys.platform == "win32" else None
        try:
            self._webview.start(
                self._pump,
                gui=gui,
                private_mode=False,
                storage_path=str(STORAGE),
            )
        finally:
            self._end()
            self._stop_assets()

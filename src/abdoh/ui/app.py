"""The app window: Abdoh's HTML page (src/abdoh/ui/web) in a native window.

pywebview shows the page with Windows' built-in WebView2 (Edge). Like the old tkinter window it
only shows events and forwards requests; AppApi (abdoh.ui.api) is the page's only way in.
"""

import hashlib
import logging
import os
import shutil
import sys
import threading
from pathlib import Path

from abdoh.config import Config
from abdoh.events import Bus
from abdoh.ui.api import AppApi, UiState

log = logging.getLogger(__name__)

WEB_DIR = Path(__file__).resolve().parent / "web"
INDEX = WEB_DIR / "index.html"
STORAGE = Path.home() / ".abdoh" / "webview"  # the page's own small storage (e.g. the theme)


def page_stamp(version: str, web_dir: Path = WEB_DIR) -> str:
    """The version plus a fingerprint of the page's files: it changes with any change to the
    page, also when running from source between releases (the version stays the same then)."""
    digest = hashlib.sha1()
    for path in sorted(p for p in web_dir.rglob("*") if p.is_file()):
        digest.update(path.relative_to(web_dir).as_posix().encode("utf-8"))
        digest.update(path.read_bytes())
    return f"{version}+{digest.hexdigest()[:12]}"


def forget_old_page(storage: Path, version: str) -> None:
    """After an update, drop the window's cached copy of the page, or it keeps showing the
    old version's page. What the page remembers (Local Storage) is kept."""
    marker = storage / "version.txt"
    try:
        if marker.read_text(encoding="utf-8").strip() == version:
            return
    except OSError:
        pass
    for name in ("Cache", "Code Cache"):
        shutil.rmtree(storage / "EBWebView" / "Default" / name, ignore_errors=True)
    storage.mkdir(parents=True, exist_ok=True)
    marker.write_text(version, encoding="utf-8")


POLL_SECONDS = 0.1
# The tray's notice when the phone starts using the mouse and keyboard (story 160).
REMOTE_NOTICE = "{phone} is using this computer's mouse and keyboard. Stop it in Abdoh's window."
WEBVIEW2_CLIENT = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"


def _registry_value(root: str, key: str, name: str):
    import winreg

    try:
        with winreg.OpenKey(getattr(winreg, root), key) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


def webview2_available(read=_registry_value) -> bool:
    """Is Microsoft's WebView2 runtime installed (it ships with Windows 11 and recent 10)?"""
    if sys.platform != "win32":
        return True  # pywebview picks the platform's own web engine
    places = [
        ("HKEY_LOCAL_MACHINE", rf"SOFTWARE\WOW6432Node\{WEBVIEW2_CLIENT}"),
        ("HKEY_LOCAL_MACHINE", rf"SOFTWARE\{WEBVIEW2_CLIENT}"),
        ("HKEY_CURRENT_USER", rf"Software\{WEBVIEW2_CLIENT}"),
    ]
    return any(read(root, key, "pv") not in (None, "", "0.0.0.0") for root, key in places)


def windows_dark_mode(read=_registry_value) -> bool:
    if sys.platform != "win32":
        return False
    key = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
    return read("HKEY_CURRENT_USER", key, "AppsUseLightTheme") == 0


def is_dark_theme(theme: str = "system", read=_registry_value) -> bool:
    """Whether Abdoh's window should use dark surfaces/titlebar for `theme`."""
    if theme == "dark":
        return True
    if theme == "light":
        return False
    return windows_dark_mode(read)


def own_window_focused() -> bool | None:
    """Whether Abdoh's own process owns the foreground window on Windows (None elsewhere)."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes

        hwnd = ctypes.windll.user32.GetForegroundWindow()
        if not hwnd:
            return False
        pid = ctypes.c_ulong(0)
        ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return int(pid.value) == os.getpid()
    except Exception:
        return None


def apply_window_theme(window, dark: bool) -> None:
    """Ask Windows DWM to paint the native titlebar dark or light (no-op off Windows)."""
    if sys.platform != "win32" or window is None:
        return
    try:
        import ctypes

        native = getattr(window, "native", None)
        hwnd = getattr(native, "Handle", None)
        if hwnd is not None and hasattr(hwnd, "ToInt64"):
            hwnd = hwnd.ToInt64()
        elif isinstance(hwnd, int):
            pass
        else:
            hwnd = ctypes.windll.user32.FindWindowW(None, "Abdoh")
        if not hwnd:
            return
        value = ctypes.c_int(1 if dark else 0)
        dwm = ctypes.windll.dwmapi.DwmSetWindowAttribute
        # 20 = DWMWA_USE_IMMERSIVE_DARK_MODE (Win10 20H1+/Win11); 19 = older Win10 builds
        if dwm(ctypes.c_void_p(hwnd), 20, ctypes.byref(value), ctypes.sizeof(value)) != 0:
            dwm(ctypes.c_void_p(hwnd), 19, ctypes.byref(value), ctypes.sizeof(value))
    except Exception:
        log.debug("Couldn't update the window titlebar theme", exc_info=True)


IDENTIFY_HTML = """<!doctype html><html><body style="margin:0;height:100vh;display:flex;
flex-direction:column;align-items:center;justify-content:center;background:#0d9668;color:#fff;
font-family:Segoe UI,system-ui,sans-serif;border-radius:16px;overflow:hidden">
<div style="font-size:120px;font-weight:700;line-height:1">{number}</div>
<div style="font-size:22px;margin-top:8px;opacity:.9">{label}</div></body></html>"""


def _escape(text: str) -> str:
    import html

    return html.escape(text)


class WebWindow:
    _open: bool | None = None  # the window is open (shown, not minimized); None: not known yet
    _minimized = False
    _maximized = False  # before it was minimized, too

    def __init__(self, bus: Bus, cfg: Config, start_hidden: bool = False, tray=None):
        import webview

        self.bus = bus
        self.tray = tray  # the tray icon also shows status and voice state
        self.state = UiState()
        self._webview = webview
        self._quitting = threading.Event()
        self.restart_requested = False  # the page's Restart button
        self.api = AppApi(bus, self.state, cfg, window=self)
        self._theme = getattr(cfg, "theme", "system") or "system"
        self.window = webview.create_window(
            "Abdoh",
            url=str(INDEX),
            js_api=self.api,
            width=1100,
            height=740,
            min_size=(760, 540),
            hidden=start_hidden,
            text_select=True,
            background_color="#0f1115" if is_dark_theme(self._theme) else "#f4f5f7",
        )
        self.window.events.closing += self._on_closing
        if hasattr(self.window.events, "shown"):
            self.window.events.shown += lambda: apply_window_theme(
                self.window, is_dark_theme(self._theme)
            )
        # Open (not hidden in the tray, not minimized)? Abdoh keeps listening in a lesson only
        # while you can see the board.
        self._open = None
        self._seen(not start_hidden)
        self.window.events.minimized += lambda: self._sized(minimized=True)
        self.window.events.restored += lambda: self._sized(maximized=False)
        self.window.events.maximized += lambda: self._sized(maximized=True)

    def _sized(self, minimized: bool = False, maximized: bool | None = None) -> None:
        """Minimized, or back up: normal size or maximized (a minimized window keeps what it
        was)."""
        self._minimized = minimized
        if maximized is not None:
            self._maximized = maximized
        self._seen(not minimized)

    def _seen(self, open_: bool) -> None:
        if open_ != self._open:
            self._open = open_
            self.bus.request("window_open", open_)

    def _on_closing(self):
        """Closing the window only hides it; Abdoh keeps running in the tray."""
        if self._quitting.is_set():
            return True
        self.hide()
        return False

    def set_theme(self, theme: str) -> None:
        self._theme = str(theme or "system")
        apply_window_theme(self.window, is_dark_theme(self._theme))

    def show(self) -> None:
        """Bring the window up. Only a minimized one is restored: a maximized window stays
        maximized (the board shows a new card on every reply)."""
        self.window.show()
        if self._minimized:
            maximized = self._maximized
            self.window.restore()  # pywebview's restore is to normal size
            if maximized:
                self.window.maximize()
            self._minimized = False
        self._seen(True)

    def hide(self) -> None:
        self.window.hide()
        self._seen(False)

    def own_window(self, action: str) -> None:
        """Abdoh's window, asked for by name: hide puts it in the tray."""
        if action == "hide":
            self.hide()
        elif action == "minimize":
            self.window.minimize()
        elif action in ("maximize", "restore"):
            self.show()  # from the tray too
            if action == "maximize":
                self.window.maximize()
            else:
                self.window.restore()
        else:
            self.show()

    def pick_folder(self) -> str | None:
        """A folder chosen in Windows' folder picker, or None."""
        dialogs = getattr(self._webview, "FileDialog", None)
        kind = dialogs.FOLDER if dialogs else self._webview.FOLDER_DIALOG
        chosen = self.window.create_file_dialog(kind)
        return str(chosen[0]) if chosen else None

    def pick_files(self, directory: str = "", allow_multiple: bool = True) -> list[str]:
        """One or more files chosen in Windows' file picker."""
        dialogs = getattr(self._webview, "FileDialog", None)
        kind = dialogs.OPEN if dialogs else self._webview.OPEN_DIALOG
        chosen = self.window.create_file_dialog(
            kind,
            directory=str(directory or ""),
            allow_multiple=bool(allow_multiple),
        )
        return [str(p) for p in (chosen or []) if p]

    def identify(self, displays: list[dict], seconds: float = 3.0) -> None:
        """A big number in the middle of each screen that's on, for a few seconds."""
        made = []
        for d in displays:
            if not d.get("active") or not d.get("rect"):
                continue
            left, top, width, height = d["rect"]
            label = d.get("nickname") or d.get("label") or ""
            html = IDENTIFY_HTML.format(number=d["number"], label=_escape(label))
            made.append(
                self._webview.create_window(
                    f"Screen {d['number']}", html=html, width=360, height=240,
                    x=left + (width - 360) // 2, y=top + (height - 240) // 2,
                    frameless=True, on_top=True, focus=False, resizable=False,
                )
            )  # fmt: skip

        def close() -> None:
            for window in made:
                try:
                    window.destroy()
                except Exception:
                    log.debug("Couldn't close an identify window", exc_info=True)

        timer = threading.Timer(seconds, close)
        timer.daemon = True
        timer.start()

    def route(self, kind: str, value) -> None:
        """One event from the daemon: to the tray, the window, or the page."""
        try:
            if kind == "status" and self.tray:
                self.tray.show_status(value)
            elif kind == "voice" and self.tray:
                self.tray.show_voice(bool(value))
            elif kind == "mode" and self.tray:
                self.tray.show_mode(str(value or ""))
            elif kind == "remote_control" and self.tray and value and value.get("on"):
                self.tray.notify(REMOTE_NOTICE.format(phone=value.get("phone") or "Your phone"))
            elif kind == "codoh_notice" and self.tray and value:
                if own_window_focused() is not True:
                    self.tray.notify(str(value))
        except Exception:  # the page must still get the event
            log.exception("Couldn't update the tray icon")
        if kind == "show":
            self.show()
        elif kind == "own_window":  # "hide yourself", "maximize Abdoh" (story 194)
            self.own_window(str(value))
        elif kind == "quit":
            self._quitting.set()
            self.window.destroy()
        elif kind == "restart":  # Abdoh restarts itself, when you said yes (a setting)
            self.restart_requested = True
            self._quitting.set()
            self.window.destroy()
        else:
            if (
                kind == "setting_changed"
                and isinstance(value, dict)
                and value.get("key") == "theme"
                and value.get("value")
            ):
                self.set_theme(str(value["value"]))
            self.state.feed(kind, value)

    def _pump(self) -> None:
        while not self._quitting.is_set():
            for kind, value in self.bus.pending_events():
                try:
                    self.route(kind, value)
                except Exception:
                    log.exception("Couldn't show event %r", kind)
            self._quitting.wait(POLL_SECONDS)

    def mainloop(self) -> None:
        from abdoh import __version__

        forget_old_page(STORAGE, page_stamp(__version__))
        gui = "edgechromium" if sys.platform == "win32" else None
        self._webview.start(self._pump, gui=gui, private_mode=False, storage_path=str(STORAGE))
        self._quitting.set()

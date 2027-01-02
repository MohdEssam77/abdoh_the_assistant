"""Shared desktop WebView2 helpers: cache busting, theme detection, DWM titlebar, focus check."""

from __future__ import annotations

import hashlib
import logging
import os
import random
import secrets
import shutil
import sys
import threading
from collections import OrderedDict
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from abdoh_core.ranges import asked
from abdoh_core.web import SHARED_WEB_DIR

log = logging.getLogger(__name__)

WEBVIEW2_CLIENT = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"

KEPT_ANSWERS = 200  # pywebview's leftovers are let go of from here on (forget_answered)
# A page's address, kept from one start to the next: under the ports Windows hands to programs
PAGE_PORTS = range(20000, 45000)
KEPT_OFFERS = 300  # links to single files (LocalAssetServer.offer)

ASSET_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".webmanifest": "application/manifest+json",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".woff2": "font/woff2",
    ".woff": "font/woff",
    ".ttf": "font/ttf",
    ".map": "application/json; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
}


def page_stamp(version: str, *web_dirs: Path) -> str:
    """The version plus a fingerprint of the page's files across ``web_dirs``: it changes with
    any change to the page, also when running from source between releases."""
    digest = hashlib.sha1()
    for web_dir in web_dirs:
        root = Path(web_dir)
        if not root.exists():
            continue
        for path in sorted(p for p in root.rglob("*") if p.is_file()):
            digest.update(path.relative_to(root).as_posix().encode("utf-8"))
            digest.update(path.read_bytes())
    return f"{version}+{digest.hexdigest()[:12]}"


def forget_old_page(storage: Path, version: str) -> None:
    """After an update, drop the window's cached copy of the page, or it keeps showing the
    old version's page. What the page remembers (Local Storage) is kept."""
    storage = Path(storage)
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
    """Whether the window should use dark surfaces/titlebar for ``theme``."""
    if theme == "dark":
        return True
    if theme == "light":
        return False
    return windows_dark_mode(read)


def own_window_focused() -> bool | None:
    """Whether this process owns the foreground window on Windows (None elsewhere)."""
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


def colour_ref(colour: str) -> int:
    """ "#rrggbb" the way Windows writes a colour: 0x00bbggrr."""
    value = int(colour.lstrip("#")[:6], 16)
    return (value & 0xFF) << 16 | value & 0xFF00 | value >> 16


def apply_window_theme(window, dark: bool, title: str = "Abdoh", frame: str | None = None) -> None:
    """Ask Windows DWM to paint the native titlebar dark or light (no-op off Windows), in the
    page's own ``frame`` colour where Windows can (11): the window is then one piece."""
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
            hwnd = ctypes.windll.user32.FindWindowW(None, title)
        if not hwnd:
            return
        value = ctypes.c_int(1 if dark else 0)
        dwm = ctypes.windll.dwmapi.DwmSetWindowAttribute
        # 20 = DWMWA_USE_IMMERSIVE_DARK_MODE (Win10 20H1+/Win11); 19 = older Win10 builds
        if dwm(ctypes.c_void_p(hwnd), 20, ctypes.byref(value), ctypes.sizeof(value)) != 0:
            dwm(ctypes.c_void_p(hwnd), 19, ctypes.byref(value), ctypes.sizeof(value))
        if frame:  # 35 = DWMWA_CAPTION_COLOR (Windows 11; an older one says no, and that's fine)
            value = ctypes.c_int(colour_ref(frame))
            dwm(ctypes.c_void_p(hwnd), 35, ctypes.byref(value), ctypes.sizeof(value))
    except Exception:
        log.debug("Couldn't update the window titlebar theme", exc_info=True)


def forget_answered(window) -> None:
    """pywebview keeps an empty entry for each answer it gave the page and never lets go of it:
    at several calls a second, 30 to 60 MB for each day a window stays open."""
    kept = getattr(window, "_callbacks", None)
    if not isinstance(kept, dict) or len(kept) < KEPT_ANSWERS:
        return
    for key, callback in list(kept.items()):
        if callback is None:  # one that waits for a promise has a function
            kept.pop(key, None)


# ----- the text size: WebView2's own zoom, as in a browser (ABDOH_EPIC_27.md) -----

ZIPS = ("Backups (*.zip)", "All files (*.*)")
ZOOMS = (80, 90, 100, 110, 125, 150, 175)  # percent, the steps of Ctrl + and Ctrl -
ZOOM_SETTLES = 0.5  # seconds after the last turn of the wheel


def open_emoji_panel() -> bool:
    """Win + . pressed for the user: Windows' emoji picker opens at the cursor."""
    if sys.platform != "win32":
        return False
    import ctypes

    press = ctypes.windll.user32.keybd_event
    for key, up in ((0x5B, 0), (0xBE, 0), (0xBE, 2), (0x5B, 2)):
        press(key, 0, up, 0)
    return True


def zoom_step(now: int, by: int) -> int:
    """The next step up or down from any size (the wheel gives ones between the steps)."""
    others = [z for z in ZOOMS if (z > now if by > 0 else z < now)]
    return (others[0] if by > 0 else others[-1]) if others else now


def _webview(window):
    return getattr(getattr(window, "native", None), "webview", None)


def ask_where_to_save(webview_mod, window, name: str, types: tuple = ZIPS) -> str:
    """Windows' "Save as", with this name written in it (its ending is added when it's left out).
    "" when it was closed."""
    dialogs = getattr(webview_mod, "FileDialog", None)
    kind = dialogs.SAVE if dialogs else webview_mod.SAVE_DIALOG
    chosen = window.create_file_dialog(kind, save_filename=name, file_types=types)
    if isinstance(chosen, list | tuple):
        chosen = chosen[0] if chosen else ""
    path = str(chosen or "")
    ending = Path(name).suffix or ".zip"
    return path if not path or path.lower().endswith(ending) else f"{path}{ending}"


def ask_for_zip(webview_mod, window) -> str:
    """One zip file from Windows' file picker, or ""."""
    dialogs = getattr(webview_mod, "FileDialog", None)
    kind = dialogs.OPEN if dialogs else webview_mod.OPEN_DIALOG
    chosen = window.create_file_dialog(kind, file_types=ZIPS)
    return str(chosen[0]) if chosen else ""


def set_zoom(window, percent: int) -> None:
    """How big the page is shown. Nothing happens where the window can't do it."""
    try:
        view = _webview(window)
        if view is None:
            return
        from System import Action

        def do() -> None:
            view.ZoomFactor = percent / 100

        if view.InvokeRequired:
            view.BeginInvoke(Action(do))
        else:
            do()
    except Exception:
        log.debug("Couldn't change the window's zoom", exc_info=True)


def watch_zoom(window, turned: Callable[[int], None]) -> None:
    """`turned(percent)`, on a thread of its own, when Ctrl and the wheel changed the zoom and it
    stayed so for a moment. Call it on the window's thread, before it shows."""
    view, waiting = _webview(window), []
    if view is None:
        return

    def changed(*_) -> None:
        percent = round(view.ZoomFactor * 100)
        while waiting:
            waiting.pop().cancel()
        timer = threading.Timer(ZOOM_SETTLES, turned, (percent,))
        timer.daemon = True
        waiting.append(timer)
        timer.start()

    try:
        view.ZoomFactorChanged += changed
    except Exception:
        log.debug("Couldn't follow the window's zoom", exc_info=True)


def _safe_join(root: Path, parts: list[str]) -> Path | None:
    """Resolve ``parts`` under ``root``, rejecting traversal, hidden files, and symlinks outside."""
    if not parts:
        return None
    for part in parts:
        if (
            not part
            or part in (".", "..")
            or part.startswith(".")
            or "\\" in part
            or "\x00" in part
        ):
            return None
    base = root.resolve()
    try:
        candidate = base.joinpath(*parts).resolve()
    except OSError:
        return None
    if not candidate.is_relative_to(base) or not candidate.is_file():
        return None
    return candidate


class _QuietThreadingHTTPServer(ThreadingHTTPServer):
    # Connections that may wait while the app is busy (it's starting). A page opens 6 at once, and
    # Python's own 5 would refuse one: a script missing, and so a window that stays empty.
    request_queue_size = 128
    daemon_threads = True
    allow_reuse_address = sys.platform != "win32"  # Windows would share a port someone listens on

    def handle_error(self, request, client_address) -> None:
        err = sys.exc_info()[1]
        if isinstance(err, ConnectionError | TimeoutError):
            log.debug("Local asset client disconnected: %s", err)
        else:
            log.debug("Local asset server error", exc_info=True)


class LocalAssetServer:
    """Tiny localhost static file server for desktop pywebview windows.

    Serves ``app_web_dir`` first, falling back to ``shared_web_dir`` (``abdoh_core/web``) for
    both root filenames (e.g. ``/markdown.js``, ``/vendor/katex/katex.min.js``) and ``/shared/*``.
    Binds strictly to 127.0.0.1, on a free port. ``port_file`` keeps that port from one start to
    the next: what the page remembers (Local Storage) belongs to its address, port included.
    """

    def __init__(
        self,
        app_web_dir: Path,
        shared_web_dir: Path | None = None,
        *,
        host: str = "127.0.0.1",
        port: int = 0,
        mounts: dict[str, Path] | None = None,
        port_file: Path | None = None,
        frames: str = "http: https:",
    ) -> None:
        # Where a frame on the page may come from, besides the page itself: Codoh's preview
        # frames your own site. "" for a page that frames only what it wrote: a small app there
        # can't go to a website and take something along.
        self.frames = frames
        self.app_web_dir = Path(app_web_dir)
        # /<name>/... served from another folder (Codoh's mods: its app folder's mods/)
        self.mounts = {str(k): Path(v) for k, v in (mounts or {}).items()}
        self.shared_web_dir = Path(SHARED_WEB_DIR if shared_web_dir is None else shared_web_dir)
        self.host = host
        self._requested_port = port
        self._port_file = Path(port_file) if port_file else None
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self.port: int = 0
        self._offers: OrderedDict[str, tuple[Path, str, tuple]] = OrderedDict()
        self._offers_lock = threading.Lock()

    def offer(self, path: Path, kind: str) -> str:
        """A link to one file from anywhere, of any size (a photo in Codoh's Preview). Its name is
        a secret: no other page or program can guess it. A file keeps its link until it changes."""
        path = Path(path)
        info = path.stat()
        version = (kind, info.st_mtime_ns, info.st_size)
        with self._offers_lock:
            for key, (known, _, was) in self._offers.items():
                if known == path and was == version:
                    self._offers.move_to_end(key)
                    break
            else:
                key = secrets.token_urlsafe(24)
                self._offers[key] = (path, kind, version)
                while len(self._offers) > KEPT_OFFERS:
                    self._offers.popitem(last=False)
        return self.url(f"_offer/{key}/{quote(path.name)}")

    def offered(self, url_path: str) -> tuple[Path, str] | None:
        """The file of a link that `offer` gave, and its type."""
        parts = urlsplit(url_path).path.split("/")
        if len(parts) != 4 or parts[1] != "_offer":
            return None
        with self._offers_lock:
            found = self._offers.get(parts[2])
        return found[:2] if found else None

    def resolve_asset(self, url_path: str) -> Path | None:
        """Map a request path to a safe file inside ``app_web_dir`` or ``shared_web_dir``."""
        raw = unquote(urlsplit(url_path).path or "/")
        if "\x00" in raw or "\\" in raw:
            return None
        trimmed = raw.lstrip("/") or "index.html"
        parts = [p for p in trimmed.split("/") if p != ""]
        if not parts:
            parts = ["index.html"]
        if parts[0] in self.mounts:
            found = _safe_join(self.mounts[parts[0]], parts[1:]) if len(parts) > 1 else None
            if found is None or found.suffix.lower() not in ASSET_TYPES:
                return None
            return found
        # Explicit /shared/... prefix serves directly from shared_web_dir
        if parts[0] == "shared" and len(parts) > 1:
            found = _safe_join(self.shared_web_dir, parts[1:])
        else:
            found = _safe_join(self.app_web_dir, parts)
            if found is None:
                found = _safe_join(self.shared_web_dir, parts)
        if found is None or found.suffix.lower() not in ASSET_TYPES:
            return None
        return found

    def start(self) -> str:
        """Start serving in a background daemon thread and return the base URL."""
        if self._server is not None:
            return self.url("")
        owner = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            server_version = "AbdohLocal"
            sys_version = ""

            def log_message(self, fmt, *args) -> None:
                log.debug("Assets: " + fmt, *args)

            def _missing(self, head_only: bool) -> None:
                body = b"Not found."
                self.send_response(404)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                if not head_only:
                    self.wfile.write(body)

            def _send_offered(self, path: Path, kind: str, head_only: bool) -> None:
                """A piece at a time: it can be far bigger than a page's own files."""
                try:
                    file = open(path, "rb")
                except OSError:  # deleted or locked since
                    return self._missing(head_only)
                with file:
                    size = os.fstat(file.fileno()).st_size
                    try:  # a video's player asks for pieces, to start at once and to jump
                        piece = asked(self.headers.get("Range"), size)
                    except ValueError:
                        return self._missing(head_only)
                    first, last = piece or (0, size - 1)
                    left = last - first + 1
                    file.seek(first)
                    self.send_response(200 if piece is None else 206)
                    if piece is not None:
                        self.send_header("Content-Range", f"bytes {first}-{last}/{size}")
                    self.send_header("Accept-Ranges", "bytes")
                    self.send_header("Content-Type", kind)
                    self.send_header("Content-Length", str(left))
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    # a drawing (SVG) opened by itself could run scripts as the page otherwise
                    self.send_header("Content-Security-Policy", "sandbox; default-src 'none'")
                    self.end_headers()
                    while left > 0 and not head_only:
                        piece = file.read(min(left, 256 * 1024))
                        if not piece:  # it got shorter meanwhile
                            self.close_connection = True
                            break
                        self.wfile.write(piece)
                        left -= len(piece)

            def _serve(self, head_only: bool = False) -> None:
                offered = owner.offered(self.path)
                if offered is not None:
                    return self._send_offered(*offered, head_only)
                path = owner.resolve_asset(self.path)
                if path is None:
                    return self._missing(head_only)
                data = path.read_bytes()
                ctype = ASSET_TYPES[path.suffix.lower()]
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-cache")
                self.send_header("X-Content-Type-Options", "nosniff")
                if ctype.startswith("text/html"):
                    self.send_header(
                        "Content-Security-Policy",
                        "default-src 'self' data: blob:; "
                        "script-src 'self' 'unsafe-inline' 'unsafe-eval'; "
                        "style-src 'self' 'unsafe-inline'; "
                        "img-src 'self' data: blob: https: http:; "
                        "media-src 'self' data: blob:; "
                        "font-src 'self' data:; "
                        "connect-src 'self' http://127.0.0.1:* https://127.0.0.1:* "
                        "ws://127.0.0.1:*; "
                        f"frame-src 'self' {owner.frames} data: blob:; "
                        "object-src 'none'; base-uri 'self'",
                    )
                self.end_headers()
                if not head_only:
                    self.wfile.write(data)

            def do_GET(self) -> None:  # noqa: N802
                self._serve(head_only=False)

            def do_HEAD(self) -> None:  # noqa: N802
                self._serve(head_only=True)

        server = self._bound(Handler)
        self._server = server
        self.port = int(server.server_address[1])
        self._thread = threading.Thread(
            target=server.serve_forever, name="abdoh-assets", daemon=True
        )
        self._thread.start()
        return self.url("")

    def _bound(self, handler) -> ThreadingHTTPServer:
        """The server on last time's port; on another free one when a program has that now."""
        if self._port_file is None or self._requested_port:
            return _QuietThreadingHTTPServer((self.host, self._requested_port), handler)
        try:
            last = int(self._port_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            last = 0
        tries = [last] if last in PAGE_PORTS else []
        for port in [*tries, *random.sample(PAGE_PORTS, 20), 0]:
            try:
                server = _QuietThreadingHTTPServer((self.host, port), handler)
            except OSError:
                continue
            if port and port != last:
                try:
                    self._port_file.parent.mkdir(parents=True, exist_ok=True)
                    self._port_file.write_text(str(port), encoding="utf-8")
                except OSError:
                    log.info("Couldn't keep the page's port", exc_info=True)
            return server
        raise OSError("No free port for the window's page")

    def url(self, path: str = "index.html") -> str:
        if not self.port:
            self.start()
        rel = path.lstrip("/")
        return f"http://{self.host}:{self.port}/{rel}"

    def stop(self) -> None:
        server, self._server = self._server, None
        if server is not None:
            server.shutdown()
            server.server_close()
        self.port = 0

    def __enter__(self) -> LocalAssetServer:
        self.start()
        return self

    def __exit__(self, *exc) -> None:
        self.stop()

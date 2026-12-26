"""What Windows tells about apps, screens and headphones, for what starts by itself (starts.py).

Nothing here polls, and nothing runs while no start needs it: another window in front and a
changed screen are Windows' own events (abdoh_core/win_events.py), new headphones come from the
watch Abdoh has for its microphone. Looking which program a window belongs to takes well under a
millisecond, and only a program that wasn't there before is looked at closer.
"""

from __future__ import annotations

import logging
import re
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

SETTLE_SECONDS = 0.8  # a new window has its title by then
SCREEN_SECONDS = 2.0  # Windows says several times that the screens changed
HOST = "applicationframehost"  # the program of every Store app's window
MAKERS = re.compile(r"^(?:microsoft|google|adobe|mozilla|the) ")
YEAR = re.compile(r" (?:19|20)\d\d$| \d+(?:\.\d+)*$")


@dataclass(frozen=True)
class App:
    """A program that has a window."""

    program: str  # "Code": its .exe
    pid: int
    hwnd: int = 0
    called: str = ""  # "Visual Studio Code": what the .exe says it is
    title: str = ""

    @property
    def hosted(self) -> bool:
        return self.program.casefold() == HOST


def _plain(name: str) -> str:
    name = YEAR.sub("", MAKERS.sub("", " ".join(name.casefold().split())))
    return re.sub(r"[^\w+]", "", name)


def fits(wanted: str, app: App) -> bool:
    """Is this the app that was picked ("Visual Studio Code", from the Start menu) or said
    ("vs code")? A Store app's window belongs to Windows: there it's the title's last part."""
    from abdoh.computer import APP_ALIASES
    from abdoh.system import matches_window

    name, program = _plain(wanted), app.program.casefold()
    if not name:
        return False
    if app.hosted:
        return _plain(re.split(r" [-–—] ", app.title)[-1]) == name
    if name in (_plain(app.called), _plain(program)) or program in APP_ALIASES.get(name, ()):
        return True
    # "vs code" is Code.exe; but "code" isn't CodeCompare.exe
    return name not in program and matches_window(name, program, "")


class OpenApps:
    """Which programs have a window. `alive(app)`: it's still running."""

    def __init__(self, alive: Callable[[App], bool]) -> None:
        self._alive = alive
        self._there: dict[tuple[str, int], App] = {}

    def _key(self, app: App) -> tuple[str, int]:
        return app.program.casefold(), app.hwnd if app.hosted else app.pid

    def are(self, apps: list[App]) -> None:
        self._there = {self._key(a): a for a in apps}

    def knows(self, app: App) -> bool:
        return self._key(app) in self._there

    def front(self, app: App) -> bool:
        """Its window came to the front: was it opened just now? Not when that program had a
        window already (a second window, or another process of the same app)."""
        if self.knows(app):
            return False
        program = app.program.casefold()
        for key, other in list(self._there.items()):
            if key[0] == program and not self._alive(other):
                del self._there[key]
        before = [a for k, a in self._there.items() if k[0] == program
                  and (not app.hosted or _plain(a.title) == _plain(app.title))]  # fmt: skip
        self._there[self._key(app)] = app
        return not before


class WindowsNews:
    """`on_app(app)`: an app was opened; `on_screens()`: a screen came or went (maybe). Both on a
    thread of their own. `listen(apps, screens)`: what's needed from now on. `ours()`: Abdoh
    itself is in the middle of something."""

    def __init__(
        self,
        app_dir: Path,
        on_app: Callable[[App], None],
        on_screens: Callable[[], None],
        ours: Callable[[], bool] = lambda: False,
    ) -> None:
        self._app_dir = Path(app_dir)
        self._ours = ours
        self._on_app = on_app
        self._on_screens = on_screens
        self._lock = threading.RLock()
        self._apps = OpenApps(alive)
        self._front = None  # win_events.Foreground
        self._hears_screens = self._wants_screens = False
        self._settling: threading.Timer | None = None

    def listen(self, apps: bool, screens: bool) -> None:
        if sys.platform != "win32":
            return
        with self._lock:
            self._listen_apps(apps)
            self._wants_screens = screens
            if screens and not self._hears_screens:
                from abdoh_core.win_events import WM_DISPLAYCHANGE, events

                events().on(WM_DISPLAYCHANGE, self._screens_changed)
                self._hears_screens = events().start()

    def _listen_apps(self, on: bool) -> None:
        if on == (self._front is not None):
            return
        from abdoh_core.win_events import Foreground

        if on:
            self._apps.are(open_apps())
            front = Foreground(self._in_front)
            self._front = front if front.start() else None
        else:
            self._front.stop()
            self._front = None

    def _in_front(self, hwnd: int) -> None:
        """On Windows' event thread, with every window you switch to: only a quick look."""
        app = quick_look(hwnd)
        if app is None or self._apps.knows(app):
            return
        timer = threading.Timer(SETTLE_SECONDS, self._opened, args=(hwnd,))
        timer.daemon = True
        timer.start()

    def _opened(self, hwnd: int) -> None:
        try:
            app = look(hwnd)
            with self._lock:
                new = app is not None and self._front is not None and self._apps.front(app)
            if new:
                self._on_app(app)
        except Exception:
            log.exception("Couldn't look at the app that was opened")

    def _screens_changed(self, _w: int, _l: int) -> None:
        with self._lock:
            if self._settling is not None:
                self._settling.cancel()
            if not self._wants_screens:
                return
            self._settling = threading.Timer(SCREEN_SECONDS, self._on_screens)
            self._settling.daemon = True
            self._settling.start()

    def stop(self) -> None:
        self.listen(False, False)
        with self._lock:
            if self._settling is not None:
                self._settling.cancel()

    # ----- how it is now -----

    def screens(self) -> dict[str, str]:
        """The connected screens besides the laptop's own, on or off: {id: what you call it}."""
        from abdoh.displays import Displays

        found = Displays(self._app_dir / "displays.json").all()
        return {d.id: d.label for d in found if not d.internal}

    def sounds(self) -> dict[str, str]:
        """The connected speakers and headphones: {id: name}."""
        from abdoh.winaudio import outputs

        return {o.id: o.name for o in outputs()}

    def busy(self) -> bool:
        """The computer is locked, Abdoh uses it, or something records with the microphone (a
        call, a meeting)."""
        from abdoh.winaudio import others_recording
        from abdoh_core.away import computer_locked

        return self._ours() or computer_locked() or bool(others_recording())

    def closed(self, app: App) -> bool:
        return closed(app)

    def fits(self, wanted: str, app: App) -> bool:
        return fits(wanted, app)


# ----- windows and their programs -----


def _user32():
    import ctypes
    from ctypes import wintypes as w

    user32 = ctypes.WinDLL("user32")
    user32.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
    user32.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
    user32.GetWindowLongW.argtypes = [w.HWND, ctypes.c_int]
    for name in ("IsWindow", "IsWindowVisible"):
        getattr(user32, name).argtypes = [w.HWND]
    return user32


def quick_look(hwnd: int) -> App | None:
    """Whose window it is; None for Windows' own small ones and Abdoh's."""
    import ctypes
    import os
    from ctypes import wintypes

    from abdoh.winaudio import process_name

    user32 = _user32()
    if not hwnd or user32.GetWindowLongW(hwnd, -20) & 0x80:  # a tool window
        return None
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value or pid.value == os.getpid():
        return None
    program = process_name(pid.value)
    return App(program, pid.value, int(hwnd)) if program else None


def look(hwnd: int) -> App | None:
    """The same, with its title and what the program calls itself. None: it's gone again."""
    import ctypes

    app = quick_look(hwnd)
    if app is None or not _user32().IsWindowVisible(hwnd):
        return None
    title = ctypes.create_unicode_buffer(300)
    _user32().GetWindowTextW(hwnd, title, 300)
    if not title.value:
        return None
    called = "" if app.hosted else described(app.pid)
    return App(app.program, app.pid, app.hwnd, called, title.value)


def open_apps() -> list[App]:
    from abdoh.system import open_windows

    return [a for w in open_windows() if (a := quick_look(w.hwnd)) is not None]


def alive(app: App) -> bool:
    from abdoh.winaudio import process_name

    if app.hosted:
        return bool(_user32().IsWindow(app.hwnd))
    return process_name(app.pid) == app.program


def closed(app: App) -> bool:
    """None of its windows is there any more (minimized ones are)."""
    from abdoh.system import open_windows

    if app.hosted:
        return not (_user32().IsWindow(app.hwnd) and _user32().IsWindowVisible(app.hwnd))
    return all(w.program.casefold() != app.program.casefold() for w in open_windows())


def described(pid: int) -> str:
    """What the program's file says it is: "Visual Studio Code"."""
    import ctypes

    from abdoh.winaudio import process_path

    try:
        path = process_path(pid)
        version = ctypes.WinDLL("version")
        size = version.GetFileVersionInfoSizeW(path, None) if path else 0
        if not size:
            return ""
        data = ctypes.create_string_buffer(size)
        version.GetFileVersionInfoW(path, 0, size, data)
        at, length = ctypes.c_void_p(), ctypes.c_uint()

        def value(name: str) -> bool:
            return bool(version.VerQueryValueW(data, name, ctypes.byref(at), ctypes.byref(length)))

        if not value(r"\VarFileInfo\Translation") or length.value < 4:
            return ""
        language, page = (ctypes.c_ushort * 2).from_address(at.value)
        if not value(rf"\StringFileInfo\{language:04x}{page:04x}\FileDescription"):
            return ""
        return ctypes.wstring_at(at.value).strip() if length.value else ""
    except Exception:
        log.debug("Couldn't read what a program is called", exc_info=True)
        return ""

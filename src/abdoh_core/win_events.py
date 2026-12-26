"""What Windows tells an app: hotkeys now, new screens and the like later (ABDOH_EPIC_27.md).

One hidden window on one thread for all of it, started by the first thing that needs it. The
thread sleeps until Windows has something to say. It's a normal window that's never shown, not a
message-only one: those aren't told about new screens.
"""

from __future__ import annotations

import logging
import queue
import re
import sys
import threading
from collections.abc import Callable

log = logging.getLogger(__name__)

MODIFIERS = {"alt": 0x0001, "ctrl": 0x0002, "control": 0x0002, "shift": 0x0004, "win": 0x0008}
MOD_NOREPEAT = 0x4000  # holding the keys down doesn't repeat
KEYS = {
    "space": 0x20, "enter": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B, "backspace": 0x08,
    "insert": 0x2D, "delete": 0x2E, "home": 0x24, "end": 0x23, "pageup": 0x21,
    "pagedown": 0x22, "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
}  # fmt: skip
WM_HOTKEY = 0x0312
WM_CLOSE = 0x0010
WM_DISPLAYCHANGE = 0x007E
WM_DESTROY = 0x0002
WM_JOBS = 0x8000 + 27  # WM_APP: something to do on the window's thread
CLASS_NAME = "AbdohSuiteEvents"
TAKEN = 1409  # ERROR_HOTKEY_ALREADY_REGISTERED
LAST_NUMBER = 0xBFFF  # of an app's own hotkeys
REST_SECONDS = 15.0
WAIT_SECONDS = 5.0


def parse_hotkey(text: str) -> tuple[int, int]:
    """'ctrl+alt+space' -> (modifier flags, virtual-key code). Raises ValueError."""
    parts = [p.strip().lower() for p in str(text).split("+") if p.strip()]
    if not parts:
        raise ValueError("The hotkey is empty.")
    *mods, key = parts
    flags = 0
    for mod in mods:
        if mod not in MODIFIERS:
            raise ValueError(f"Unknown key in hotkey: {mod}")
        flags |= MODIFIERS[mod]
    if not flags:
        raise ValueError("A hotkey needs ctrl, alt, shift or win, so normal typing isn't taken.")
    if len(key) == 1 and key.isascii() and key.isalnum():
        return flags, ord(key.upper())
    if key in KEYS:
        return flags, KEYS[key]
    f_key = re.fullmatch(r"f([1-9]|1\d|2[0-4])", key)
    if f_key:
        return flags, 0x70 + int(f_key.group(1)) - 1
    raise ValueError(f"Unknown key in hotkey: {key}")


def shown(keys: str) -> str:
    """'ctrl+alt+space' as it's written on the keys: Ctrl+Alt+Space."""
    return "+".join(p[:1].upper() + p[1:] for p in keys.split("+"))


class EventWindow:
    """The hidden window. `on(message, handler)`: handler(wparam, lparam) runs on its thread each
    time that message comes. `run(job)`: job() on its thread, and what it gave."""

    def __init__(self) -> None:
        self._handlers: dict[int, list[Callable[[int, int], None]]] = {}
        self._jobs: queue.SimpleQueue = queue.SimpleQueue()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._hwnd = 0

    def on(self, message: int, handler: Callable[[int, int], None]) -> None:
        self._handlers.setdefault(message, []).append(handler)

    def start(self) -> bool:
        """The window is there (now). False: not on this system."""
        if sys.platform != "win32":
            return False
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                ready = threading.Event()
                self._thread = threading.Thread(
                    target=self._loop, args=(ready,), name="windows-events", daemon=True
                )
                self._thread.start()
                ready.wait(WAIT_SECONDS)
            return bool(self._hwnd)

    def run(self, job: Callable[[], object], wait: float = WAIT_SECONDS):
        """Hotkeys belong to the thread that asked for them, so it's always this one."""
        if threading.current_thread() is self._thread:
            return job()
        if not self.start():
            raise OSError("There's no window for Windows' events.")
        done: queue.SimpleQueue = queue.SimpleQueue()
        self._jobs.put((job, done))
        _user32().PostMessageW(self._hwnd, WM_JOBS, 0, 0)
        try:
            worked, given = done.get(timeout=wait)
        except queue.Empty:
            raise OSError("Windows' events didn't answer.") from None
        if not worked:
            raise given
        return given

    def register(self, number: int, flags: int, key: int) -> int:
        """A hotkey for this window: 0, or Windows' error."""

        def job() -> int:
            import ctypes

            if _user32().RegisterHotKey(self._hwnd, number, flags | MOD_NOREPEAT, key):
                return 0
            return ctypes.get_last_error() or TAKEN

        return self.run(job)

    def unregister(self, number: int) -> None:
        self.run(lambda: _user32().UnregisterHotKey(self._hwnd, number))

    def stop(self) -> None:
        thread, hwnd = self._thread, self._hwnd
        if thread is not None and hwnd:
            _user32().PostMessageW(hwnd, WM_CLOSE, 0, 0)
            if thread is not threading.current_thread():
                thread.join(WAIT_SECONDS)

    def _do_jobs(self) -> None:
        while True:
            try:
                job, done = self._jobs.get_nowait()
            except queue.Empty:
                return
            try:
                done.put((True, job()))
            except Exception as e:
                done.put((False, e))

    def _told(self, message: int, wparam: int, lparam: int) -> None:
        for handler in self._handlers.get(message, ()):
            try:
                handler(wparam, lparam)
            except Exception:
                log.exception("Error handling what Windows said (%#x)", message)

    def _loop(self, ready: threading.Event) -> None:
        import ctypes
        from ctypes import wintypes

        user32 = _user32()

        def proc(hwnd, message, wparam, lparam):
            if message == WM_JOBS:
                self._do_jobs()
                return 0
            if message == WM_DESTROY:
                user32.PostQuitMessage(0)
                return 0
            if message in self._handlers:
                self._told(message, wparam or 0, lparam or 0)
            return user32.DefWindowProcW(hwnd, message, wparam, lparam)

        kept = _WNDPROC()(proc)  # Windows calls it as long as the window lives
        try:
            here = _module()
            cls = _window_class()(lpfnWndProc=kept, hInstance=here, lpszClassName=CLASS_NAME)
            cls.cbSize = ctypes.sizeof(cls)
            atom = user32.RegisterClassExW(ctypes.byref(cls))
            if not atom:
                log.warning("No window for Windows' events (%s)", ctypes.get_last_error())
                return
            self._hwnd = user32.CreateWindowExW(
                0, CLASS_NAME, "", 0, 0, 0, 0, 0, None, None, here, None
            )  # fmt: skip
            if not self._hwnd:
                log.warning("No window for Windows' events (%s)", ctypes.get_last_error())
            ready.set()
            msg = wintypes.MSG()
            while self._hwnd and user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            self._hwnd = 0
            user32.UnregisterClassW(CLASS_NAME, _module())
            ready.set()


class Hotkeys:
    """Keys that work in every app. `set({"talk": "ctrl+alt+space"})` is all there are from now
    on; `on_press(name)` runs on the window's thread."""

    def __init__(self, on_press: Callable[[str], None], window: EventWindow | None = None) -> None:
        self._on_press = on_press
        self._window = window or events()
        self._lock = threading.RLock()
        self._wanted: dict[str, str] = {}
        self._there: dict[int, tuple[str, tuple[int, int]]] = {}  # number: (name, what it is)
        self._number = 0
        self._resting: threading.Timer | None = None
        self._hears = False

    def set(self, wanted: dict[str, str]) -> dict[str, str]:
        """Exactly these from now on ("": none). {name: why it didn't work}."""
        with self._lock:
            self._stop_resting()
            self._wanted = {name: keys for name, keys in wanted.items() if keys}
            return self._use()

    def rest(self, seconds: float = REST_SECONDS) -> None:
        """All of them are off for a moment: you're pressing new keys. They come back by
        themselves, whatever happens to the page."""
        with self._lock:
            self._stop_resting()
            self._take_away(list(self._there))
            self._resting = threading.Timer(seconds, self.back)
            self._resting.daemon = True
            self._resting.start()

    def back(self) -> None:
        with self._lock:
            if self._resting is not None:
                self._stop_resting()
                for name, error in self._use().items():
                    log.warning("The hotkey for %s didn't come back: %s", name, error)

    def stop(self) -> None:
        self.set({})

    def _stop_resting(self) -> None:
        if self._resting is not None:
            self._resting.cancel()
            self._resting = None

    def _use(self) -> dict[str, str]:
        errors: dict[str, str] = {}
        new: dict[str, tuple[int, int]] = {}
        for name, keys in self._wanted.items():
            try:
                combo = parse_hotkey(keys)
            except ValueError as e:
                errors[name] = str(e)
                continue
            if combo in new.values():
                errors[name] = f"{shown(keys)} is there twice."
            else:
                new[name] = combo
        # first away with the old ones: two may have swapped their keys
        self._take_away([n for n, (name, combo) in self._there.items() if new.get(name) != combo])
        there = {name for name, _ in self._there.values()}
        for name, combo in new.items():
            if name not in there and (why := self._add(name, combo)):
                errors[name] = why
        return errors

    def _add(self, name: str, combo: tuple[int, int]) -> str:
        if not self._hears:
            self._window.on(WM_HOTKEY, self._pressed)
            self._hears = True
        self._number = self._number % LAST_NUMBER + 1
        keys = shown(self._wanted[name])
        try:
            error = self._window.register(self._number, *combo)
        except OSError as e:
            log.info("No hotkeys here: %s", e)
            return "Hotkeys only work on Windows for now."
        if error:
            log.warning("Couldn't use the hotkey %s for %s (%s)", keys, name, error)
            return (
                f"Another app already uses {keys}."
                if error == TAKEN
                else f"Windows doesn't allow {keys}."
            )  # noqa: E501
        self._there[self._number] = (name, combo)
        log.info("Hotkey %s ready for %s", keys, name)
        return ""

    def _take_away(self, numbers: list[int]) -> None:
        for number in numbers:
            del self._there[number]
            try:
                self._window.unregister(number)
            except OSError:
                log.debug("Couldn't take a hotkey away", exc_info=True)

    def _pressed(self, number: int, _what: int) -> None:
        found = self._there.get(number)
        if found is not None:
            self._on_press(found[0])


class Foreground:
    """Another window came to the front: `on_front(hwnd)`, on the events' thread. Windows says
    it only while this is started."""

    def __init__(self, on_front: Callable[[int], None], window: EventWindow | None = None) -> None:
        self._on_front = on_front
        self._window = window or events()
        self._hook = 0
        self._kept = None  # Windows calls it as long as the hook is there

    def start(self) -> bool:
        def job() -> int:
            import ctypes
            from ctypes import wintypes as w

            def told(_hook, _event, hwnd, thing, _child, _thread, _time) -> None:
                if hwnd and thing == 0:  # the window itself
                    try:
                        self._on_front(int(hwnd))
                    except Exception:
                        log.exception("Error handling another window in front")

            kind = ctypes.WINFUNCTYPE(
                None, w.HANDLE, w.DWORD, w.HWND, w.LONG, w.LONG, w.DWORD, w.DWORD
            )
            self._kept = kind(told)
            front, ours = 0x0003, 0x0002  # EVENT_SYSTEM_FOREGROUND; not Abdoh's own windows
            return _user32().SetWinEventHook(front, front, None, self._kept, 0, 0, ours) or 0

        try:
            self._hook = self._window.run(job)
        except OSError as e:
            log.info("No news about windows here: %s", e)
        return bool(self._hook)

    def stop(self) -> None:
        hook, self._hook = self._hook, 0
        if hook:
            try:
                self._window.run(lambda: _user32().UnhookWinEvent(hook))
            except OSError:
                log.debug("Couldn't take the news about windows away", exc_info=True)


_events: EventWindow | None = None
_events_lock = threading.Lock()


def events() -> EventWindow:
    """The app's one hidden window; its thread starts when something needs it."""
    global _events
    with _events_lock:
        if _events is None:
            _events = EventWindow()
        return _events


# ----- Win32 -----

_kept: dict[str, object] = {}


def _WNDPROC():
    import ctypes
    from ctypes import wintypes

    if "proc" not in _kept:
        _kept["proc"] = ctypes.WINFUNCTYPE(
            ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
        )
    return _kept["proc"]


def _window_class():
    import ctypes
    from ctypes import wintypes

    if "class" not in _kept:

        class WNDCLASSEXW(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.UINT), ("style", wintypes.UINT), ("lpfnWndProc", _WNDPROC()),
                ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR),
                ("hIconSm", wintypes.HICON),
            ]  # fmt: skip

        _kept["class"] = WNDCLASSEXW
    return _kept["class"]


def _module():
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    return kernel32.GetModuleHandleW(None)


def _user32():
    import ctypes
    from ctypes import wintypes as w

    if "user32" not in _kept:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.DefWindowProcW.restype = ctypes.c_ssize_t
        user32.DefWindowProcW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
        user32.RegisterClassExW.restype = w.ATOM
        user32.RegisterClassExW.argtypes = [ctypes.c_void_p]
        user32.UnregisterClassW.argtypes = [w.LPCWSTR, w.HINSTANCE]
        user32.CreateWindowExW.restype = w.HWND
        user32.CreateWindowExW.argtypes = [
            w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            ctypes.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID,
        ]  # fmt: skip
        user32.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
        user32.GetMessageW.argtypes = [ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT]
        user32.DispatchMessageW.argtypes = [ctypes.POINTER(w.MSG)]
        user32.DispatchMessageW.restype = ctypes.c_ssize_t
        user32.RegisterHotKey.argtypes = [w.HWND, ctypes.c_int, w.UINT, w.UINT]
        user32.UnregisterHotKey.argtypes = [w.HWND, ctypes.c_int]
        user32.SetWinEventHook.restype = w.HANDLE
        user32.SetWinEventHook.argtypes = [
            w.UINT, w.UINT, w.HMODULE, ctypes.c_void_p, w.DWORD, w.DWORD, w.UINT,
        ]  # fmt: skip
        user32.UnhookWinEvent.argtypes = [w.HANDLE]
        _kept["user32"] = user32
    return _kept["user32"]

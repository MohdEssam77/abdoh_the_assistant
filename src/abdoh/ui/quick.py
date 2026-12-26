"""The quick box: a small window over whatever you're doing, to type to Abdoh from any app
(ABDOH_EPIC_27.md, story 354).

It's made the first time it's asked for and then only hidden, so the next time it's there at once;
unused for ten minutes it closes, and its memory is free again. While you type it has the
keyboard. When you send, the app you were in gets it back (so "close this window" or "type this
here" mean that app), and the answer appears in the box. Esc closes it from anywhere meanwhile.

It's left out of pictures of the screen: "what's this on my screen?" is about what's behind it.
"""

import logging
import sys
import threading
import time
from collections.abc import Callable

from abdoh.events import Bus
from abdoh_core.page_feed import PageFeed
from abdoh_core.webview_util import forget_answered

log = logging.getLogger(__name__)

WIDTH = 640  # of the page, in its own pixels
HEIGHT, MOST_HEIGHT = 74, 620
TITLE = "Type to Abdoh"
UNUSED_SECONDS = 600.0
BUSY = ("Thinking...", "Speaking")
KINDS = frozenset({"status", "history", "answer_part"})
MORE = frozenset({"chat_card", "mail_view", "board"})  # what only the big window can show
KEY_UP_SECONDS = 0.5  # letting go of Enter isn't "you went on in your app"


class Screen:
    """What the box asks of Windows (a fake in tests)."""

    def __init__(self) -> None:
        import ctypes

        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.user32.GetForegroundWindow.restype = ctypes.c_void_p
        self.user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
        self.user32.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p] + [ctypes.c_int] * 4
        self.user32.SetWindowPos.argtypes += [ctypes.c_uint]
        self.user32.SetWindowDisplayAffinity.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        for name in ("GetWindowLongPtrW", "SetWindowLongPtrW"):
            getattr(self.user32, name).restype = ctypes.c_ssize_t
        self.user32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
        self.user32.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
        self._esc: Callable[[], None] | None = None
        self._hears_esc = False

    def front(self) -> int:
        return int(self.user32.GetForegroundWindow() or 0)

    def to_front(self, handle: int) -> bool:
        return bool(handle and self.user32.SetForegroundWindow(handle))

    def dress(self, handle: int) -> None:
        """Round corners, no button in the taskbar, and not in pictures of the screen."""
        import ctypes

        style = self.user32.GetWindowLongPtrW(handle, -20)
        self.user32.SetWindowLongPtrW(handle, -20, (style | 0x80) & ~0x40000)  # a tool window
        if not self.user32.SetWindowDisplayAffinity(handle, 0x11):  # Windows 10 2004 and later
            log.info("This Windows can't leave the quick box out of pictures of the screen")
        rounded = ctypes.c_int(2)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(handle), 33, ctypes.byref(rounded), 4
        )

    def place(self, handle: int, height: int, scale: float, move: bool) -> None:
        """Its size, and with `move` its place: high on the screen with the mouse."""
        import ctypes
        from ctypes import wintypes

        from abdoh.claude.screen import mouse_point

        width, height = round(WIDTH * scale), round(height * scale)
        x = y = 0
        if move:
            area = self._work_area(wintypes.POINT(*(mouse_point() or (0, 0))))
            x = area.left + (area.right - area.left - width) // 2
            y = area.top + (area.bottom - area.top) * 22 // 100
        flags = 0x0010 | (0 if move else 0x0002)  # not activated here; its size only
        self.user32.SetWindowPos(handle, ctypes.c_void_p(-1), x, y, width, height, flags)

    def _work_area(self, point):
        import ctypes
        from ctypes import wintypes

        class Info(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("all", wintypes.RECT), ("work", wintypes.RECT),
                        ("flags", wintypes.DWORD)]  # fmt: skip

        self.user32.MonitorFromPoint.restype = ctypes.c_void_p
        monitor = self.user32.MonitorFromPoint(point, 2)
        info = Info(size=ctypes.sizeof(Info))
        self.user32.GetMonitorInfoW(ctypes.c_void_p(monitor), ctypes.byref(info))
        return info.work

    def scale(self) -> float:
        try:
            return self.user32.GetDpiForSystem() / 96
        except (AttributeError, OSError):
            return 1.0

    def idle_seconds(self) -> float:
        """How long nobody has touched the mouse or the keyboard."""
        import ctypes
        from ctypes import wintypes

        class Last(ctypes.Structure):
            _fields_ = [("size", wintypes.UINT), ("time", wintypes.DWORD)]

        last = Last(size=ctypes.sizeof(Last))
        self.user32.GetLastInputInfo(ctypes.byref(last))
        now = ctypes.windll.kernel32.GetTickCount()
        return ((now - last.time) & 0xFFFFFFFF) / 1000

    def on_esc(self, pressed: Callable[[], None] | None) -> None:
        """Esc in any app calls `pressed`, until this is called with None."""
        from abdoh_core.win_events import LAST_NUMBER, WM_HOTKEY, events

        window = events()
        if pressed is None:
            if self._esc is not None:
                self._esc = None
                window.unregister(LAST_NUMBER)
            return
        if not self._hears_esc:
            self._hears_esc = True

            def heard(number: int, _) -> None:
                if number == LAST_NUMBER and self._esc is not None:
                    threading.Thread(target=self._esc, name="quick-box-esc", daemon=True).start()

            window.on(WM_HOTKEY, heard)
        if self._esc is None and window.register(LAST_NUMBER, 0, 0x1B):
            return  # another app has it: its × and a click still close the box
        self._esc = pressed


class QuickFeed(PageFeed):
    """What the page hears. Nothing is kept while it's hidden."""

    def put(self, kind: str, value=None) -> None:
        with self._lock:
            self._push(kind, value)

    def empty(self) -> None:
        with self._lock:
            self._pending = []


class QuickApi:
    """All the page can ask for."""

    def __init__(self, box: "QuickBox"):
        self._box = box

    def events(self, wait: float = 0) -> list:
        return self._box._events(wait)

    def send(self, text) -> bool:
        return self._box.send(str(text or ""))

    def hide(self, back: bool = True) -> None:
        self._box.hide(bool(back))

    def left(self) -> None:
        self._box.left()

    def stay(self) -> None:
        self._box.stay()

    def size(self, height, scale) -> None:
        self._box.size(float(height or 0), float(scale or 1))

    def open_abdoh(self) -> None:
        self._box.open_abdoh()


class QuickBox:
    """`make(api)`: a new hidden pywebview window with the page."""

    def __init__(self, bus: Bus, make: Callable, screen=None, timer=threading.Timer):
        self.bus = bus
        self._make = make
        self._screen = screen
        self._timer = timer
        self._lock = threading.RLock()
        self._feed = QuickFeed()
        self._window = None
        self._handle = 0
        self._behind = 0  # the window you were in
        self._size = (HEIGHT, 0.0)
        self._closing = False
        self._unused = None
        self._later = None
        self._asked = 0.0  # when you sent something (time.monotonic), 0: nothing is awaited
        self._busy = False
        self._said = ""
        self.visible = False

    # ----- showing and hiding -----

    def toggle(self) -> None:
        """The key: the box is there and has the keyboard, or it's gone again."""
        with self._lock:
            if self.visible and self._screen.front() == self._handle:
                self.hide()
            else:
                self.show()

    def show(self) -> None:
        if self._screen is None:
            if sys.platform != "win32":
                return
            self._screen = Screen()
        with self._lock:
            started = time.perf_counter()
            self._stop_timers()
            front = self._screen.front()
            if front != self._handle:
                self._behind = front
            fresh = self._window is None
            if fresh:
                self._feed = QuickFeed()
                self._window = self._make(QuickApi(self))
                self._window.events.closing += self._on_closing
                self._handle = self._window.native.Handle.ToInt64()
                self._screen.dress(self._handle)
            if not self.visible:
                self._feed.empty()
                height, scale = self._size
                self._screen.place(self._handle, height, scale or self._screen.scale(), True)
            self.visible = True
            self._screen.on_esc(None)
            self._window.show()
            self._screen.to_front(self._handle)
        if not fresh:
            self._window.run_js("opened()")
        log.info("The quick box is there after %d ms%s", (time.perf_counter() - started) * 1000,
                 " (made now)" if fresh else "")  # fmt: skip

    def hide(self, back: bool = True) -> None:
        """Away with it; `back`: the app you were in gets the keyboard again."""
        with self._lock:
            if not self.visible or self._window is None:
                return
            self.visible = False
            self._asked, self._busy = 0.0, False
            self._stop_timers()
            self._screen.on_esc(None)
            if back and self._screen.front() == self._handle:
                self._screen.to_front(self._behind)
            self._window.hide()
            self._feed.put("hidden")
            self._unused = self._start(UNUSED_SECONDS, self.close)

    def close(self) -> None:
        """Its window and memory go; the next time it's made again."""
        with self._lock:
            window, self._window, self._handle = self._window, None, 0
            self.visible = False
            self._stop_timers()
            if self._screen is not None:
                self._screen.on_esc(None)
            self._feed.close()
        if window is not None:
            self._closing = True
            try:
                window.destroy()
            except Exception:
                log.debug("The quick box was gone already", exc_info=True)
            finally:
                self._closing = False

    def _on_closing(self):
        """Alt+F4 only hides it. (On the window's own thread: it mustn't wait here.)"""
        if self._closing:
            return True
        threading.Thread(target=self.hide, name="quick-box-hide", daemon=True).start()
        return False

    def _start(self, seconds: float, run: Callable[[], None]):
        timer = self._timer(seconds, run)
        timer.daemon = True
        timer.start()
        return timer

    def _stop_timers(self) -> None:
        for timer in (self._unused, self._later):
            if timer is not None:
                timer.cancel()
        self._unused = self._later = None

    # ----- the page -----

    def _events(self, wait: float) -> list:
        found = self._feed.wait(wait)
        if self._window is not None:
            forget_answered(self._window)
        if found is None:
            raise SystemExit  # its page is gone, nobody hears it
        return [[kind, value] for kind, value in found]

    def size(self, height: float, scale: float) -> None:
        with self._lock:
            size = (round(min(max(height, 40), MOST_HEIGHT)), min(max(scale, 0.5), 5.0))
            if size != self._size and self._handle:
                self._size = size
                self._screen.place(self._handle, *size, False)

    def send(self, text: str) -> bool:
        text = text.strip()
        if not text:
            return False
        with self._lock:
            if self._later is not None:
                self._later.cancel()
            self._asked, self._busy, self._said = time.monotonic(), False, ""
            self._screen.on_esc(self.hide)
            self._screen.to_front(self._behind)
        self.bus.request("text", text)
        return True

    def left(self) -> None:
        """You clicked elsewhere. (It gives the keyboard back itself while it asks Abdoh.)"""
        with self._lock:
            if not self._asked and self._later is None and self._screen.front() != self._handle:
                self.hide(back=False)

    def stay(self) -> None:
        """The mouse is on it: it doesn't leave by itself."""
        with self._lock:
            if self._later is not None:
                self._later.cancel()
                self._later = None

    def open_abdoh(self) -> None:
        self.hide(back=False)
        self.bus.emit("show")
        self.bus.emit("page", "home")

    # ----- what Abdoh says -----

    def feed(self, kind: str, value) -> None:
        if not self.visible:
            return
        if kind in MORE:
            if value:
                self._feed.put("more")
            return
        if kind not in KINDS:
            return
        if kind == "history":
            if not str(value).startswith("Abdoh: "):
                return
            self._said = str(value)[7:]
            value = self._said
        self._feed.put(kind, value)
        if kind == "status" and self._asked:
            if value in BUSY:
                self._busy = True
            elif self._busy:
                self._answered()

    def _answered(self) -> None:
        """The answer is there. The box takes the keyboard again (for Esc, or your next words)
        only when you waited for it; when you went on in your app, it leaves by itself."""
        with self._lock:
            waited = time.monotonic() - self._asked
            untouched = self._screen.idle_seconds() > waited - KEY_UP_SECONDS
            self._asked, self._busy = 0.0, False
            if untouched and self._screen.front() == self._behind:
                if self._screen.to_front(self._handle):
                    self._screen.on_esc(None)
                    return
            self._later = self._start(min(40.0, 6 + len(self._said) / 15), self.hide)

"""Pictures of the screen for the AI: the monitor you are working on.

"The screen you're using" is the monitor with the mouse on it (story 265: as the phone's
"follow"), else the one that holds the window in front. Abdoh's own window doesn't count (you
may have just typed into it): the window behind it does.

Story 265 (ABDOH_EPIC_20.md), for speed: a picture is a JPEG with its long side at most 1568 px,
the size Claude reads without shrinking it (Gemini and GPT read it in tiles of about the same);
a 2000 px PNG took longer to make, to send and to read, for no more that the AI could see. The
mouse pointer is drawn into it, so "what's this?" while pointing at something works. Each
picture's place on the screen is kept (`last_seen`), so what the AI draws on it lands on the
right spot of the right screen (abdoh/overlay).
"""

import io
import logging
import os
import sys
import threading
import time
from dataclasses import dataclass

from PIL import Image, ImageDraw

log = logging.getLogger(__name__)

MAX_SIDE = 1568  # Claude's own limit: bigger is shrunk by the API anyway (and costs time)
QUALITY = 82  # JPEG: text stays crisp; a 4K screen is about 150 KB
# The Windows arrow pointer, 1 unit = 1 px on a 100 % screen (tip at 0,0).
POINTER = [(0, 0), (0, 17), (4.5, 13), (7.5, 20), (10, 19), (7, 12.2), (12.5, 12.2)]


@dataclass(frozen=True)
class Seen:
    """Where the last picture the AI got came from: the monitor (in the screens' real pixels,
    left, top, width, height) and the picture's size. A point in the picture is
    (left + x * width / image_width, top + y * height / image_height) on the screen."""

    monitor: tuple[int, int, int, int]
    size: tuple[int, int]
    at: float = 0.0

    def to_screen(self, x: float, y: float) -> tuple[int, int]:
        left, top, width, height = self.monitor
        return (round(left + x * width / max(1, self.size[0])),
                round(top + y * height / max(1, self.size[1])))  # fmt: skip

    def to_picture(self, x: float, y: float) -> tuple[int, int]:
        left, top, width, height = self.monitor
        return (round((x - left) * self.size[0] / max(1, width)),
                round((y - top) * self.size[1] / max(1, height)))  # fmt: skip


_seen: Seen | None = None
_seen_lock = threading.Lock()


def last_seen() -> Seen | None:
    """The last picture's place, or None before the first one."""
    with _seen_lock:
        return _seen


def _remember(seen: Seen) -> None:
    global _seen
    with _seen_lock:
        _seen = seen


class ScreenCaptureError(RuntimeError):
    """The screen could not be captured; the message is safe to speak."""


@dataclass(frozen=True)
class FrontWindow:
    """The window you are working in: its title, its program, and where it is on screen."""

    title: str = ""
    program: str = ""
    rect: tuple[int, int, int, int] | None = None  # left, top, right, bottom

    @property
    def center(self) -> tuple[int, int] | None:
        if self.rect is None:
            return None
        left, top, right, bottom = self.rect
        return (left + right) // 2, (top + bottom) // 2


def downscale(img: Image.Image, max_side: int = MAX_SIDE) -> Image.Image:
    """Shrink so the long side is at most max_side (never enlarges)."""
    scale = max_side / max(img.size)
    if scale >= 1:
        return img
    return img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)


def is_all_black(img: Image.Image) -> bool:
    return img.convert("L").getextrema()[1] < 10


def to_png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def to_jpeg(img: Image.Image, quality: int = QUALITY) -> bytes:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=quality)
    return buf.getvalue()


def draw_pointer(img: Image.Image, point: tuple[int, int], scale: float = 1.0) -> None:
    """The mouse pointer at `point` (the picture's pixels), as Windows draws it: white with a
    black edge. Screen captures leave it out; the AI should see what you point at."""
    x, y = point
    shape = [(x + px * scale, y + py * scale) for px, py in POINTER]
    ImageDraw.Draw(img).polygon(shape, fill="white", outline="black", width=max(1, round(scale)))


def picture(img: Image.Image) -> bytes:
    """A screen grab (`grab`'s) as the AI gets it: the pointer in, the long side at most
    MAX_SIDE, a JPEG; its place is remembered for drawing on it."""
    monitor = img.info.get("monitor") or (0, 0, img.width, img.height)
    pointer = img.info.get("pointer")
    if pointer is not None:
        img = img.copy()
        draw_pointer(img, pointer, scale=max(1.0, img.height / 1080))
    small = downscale(img)
    _remember(Seen(tuple(monitor), small.size, time.monotonic()))
    return to_jpeg(small)


def pick_monitor(monitors: list[dict], point: tuple[int, int] | None) -> dict:
    """The monitor (mss's dicts: left, top, width, height) that holds `point`; the nearest one
    if none does; the primary (the first) without a point."""
    if point is None or not monitors:
        return monitors[0]
    x, y = point

    def distance(m: dict) -> int:
        dx = max(m["left"] - x, 0, x - (m["left"] + m["width"] - 1))
        dy = max(m["top"] - y, 0, y - (m["top"] + m["height"] - 1))
        return dx * dx + dy * dy

    return min(monitors, key=distance)


# ----- Windows: real pixels on every screen -----

PER_MONITOR_AWARE_V2 = -4  # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2


class per_monitor_dpi:  # noqa: N801 (used like a function: `with per_monitor_dpi():`)
    """This thread per-monitor DPI-aware while inside (Windows 10 1607 and later; elsewhere
    nothing happens). Without it, a process that is only "system" DPI-aware (the window's
    toolkit can make it so) sees screens with another scaling at the wrong size and place:
    a picture of one screen then holds half of the next one."""

    def __enter__(self):
        self._old = None
        if sys.platform != "win32":
            return self
        try:
            import ctypes

            setter = ctypes.windll.user32.SetThreadDpiAwarenessContext
            setter.restype = ctypes.c_void_p
            setter.argtypes = [ctypes.c_void_p]
            self._old = setter(ctypes.c_void_p(PER_MONITOR_AWARE_V2))
            self._setter = setter
        except Exception:
            log.debug("Couldn't make the thread DPI-aware", exc_info=True)
        return self

    def __exit__(self, *exc):
        if self._old:
            import ctypes

            self._setter(ctypes.c_void_p(self._old))


# ----- Windows: the window in front -----


def front_window() -> FrontWindow:
    """The window you're working in (not Abdoh's own). Empty if it can't tell."""
    if sys.platform != "win32":
        return FrontWindow()
    try:
        with per_monitor_dpi():  # its place in the same pixels as the screens'
            return _front_window_windows()
    except Exception:
        log.debug("Couldn't find the window in front", exc_info=True)
        return FrontWindow()


def front_window_handle() -> int | None:
    """The handle of the window you're working in (not Abdoh's own), or None."""
    if sys.platform != "win32":
        return None
    try:
        return _front_handle()
    except Exception:
        log.debug("Couldn't find the window in front", exc_info=True)
        return None


def _front_handle() -> int | None:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    own = os.getpid()

    def usable(hwnd) -> bool:
        if not hwnd or not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            return False
        if user32.GetWindowTextLengthW(hwnd) == 0:
            return False
        if user32.GetWindowLongW(hwnd, -20) & 0x80:  # GWL_EXSTYLE, WS_EX_TOOLWINDOW
            return False
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == own:
            return False
        cloaked = ctypes.c_int(0)  # hidden by Windows (another virtual desktop, a stored app)
        ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), 4)
        return not cloaked.value

    chosen = user32.GetForegroundWindow()
    if not usable(chosen):
        chosen = None
        found = []
        callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def visit(hwnd, _):
            if usable(hwnd):
                found.append(hwnd)
                return False  # windows come front to back: the first one is it
            return True

        user32.EnumWindows(callback_type(visit), 0)
        chosen = found[0] if found else None
    return chosen


def _front_window_windows() -> FrontWindow:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    chosen = _front_handle()
    if chosen is None:
        return FrontWindow()
    length = user32.GetWindowTextLengthW(chosen)
    buffer = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(chosen, buffer, length + 1)
    rect = wintypes.RECT()
    user32.GetWindowRect(chosen, ctypes.byref(rect))
    return FrontWindow(
        buffer.value, _program(chosen), (rect.left, rect.top, rect.right, rect.bottom)
    )


def _program(hwnd) -> str:
    """The program a window belongs to ("chrome"), or ""."""
    import ctypes
    from ctypes import wintypes

    pid = wintypes.DWORD()
    ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    process = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid.value)  # QUERY_LIMITED_INFO
    if not process:
        return ""
    try:
        size = wintypes.DWORD(1024)
        buffer = ctypes.create_unicode_buffer(size.value)
        if not ctypes.windll.kernel32.QueryFullProcessImageNameW(
            process, 0, buffer, ctypes.byref(size)
        ):
            return ""
        name = os.path.basename(buffer.value)
        return name[:-4] if name.lower().endswith(".exe") else name
    finally:
        ctypes.windll.kernel32.CloseHandle(process)


# ----- taking the picture -----


def mouse_point() -> tuple[int, int] | None:
    """Where the mouse is, in the screens' real pixels, or None."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        point = wintypes.POINT()
        with per_monitor_dpi():
            if not ctypes.windll.user32.GetCursorPos(ctypes.byref(point)):
                return None
        return point.x, point.y
    except Exception:
        return None


def grab_place() -> tuple[int, int, int, int] | None:
    """The screen you're using (`grab`'s "active"): left, top, width, height, or None."""
    try:
        import mss

        with per_monitor_dpi(), mss.MSS() as sct:
            monitor = pick_monitor(sct.monitors[1:], mouse_point() or front_window().center)
            return monitor["left"], monitor["top"], monitor["width"], monitor["height"]
    except Exception:
        log.debug("Couldn't tell which screen is in use", exc_info=True)
        return None


def grab(which: str = "active", window: FrontWindow | None = None) -> Image.Image:
    """A picture of the screen you're using ("active": the one with the mouse, else the one
    with the window in front), or of all of them ("all"). Its info says where it is
    ("monitor": left, top, width, height) and where the pointer is in it ("pointer")."""
    import mss

    with per_monitor_dpi(), mss.MSS() as sct:  # real pixels: window places match the screens
        mouse = mouse_point()
        if which == "all":
            monitor = sct.monitors[0]
        else:
            monitor = pick_monitor(sct.monitors[1:], mouse or (window or front_window()).center)
        shot = sct.grab(monitor)
        image = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    place = (monitor["left"], monitor["top"], monitor["width"], monitor["height"])
    image.info["monitor"] = place
    if mouse is not None:
        x, y = mouse[0] - place[0], mouse[1] - place[1]
        if 0 <= x < place[2] and 0 <= y < place[3]:
            image.info["pointer"] = (x, y)
    return image


def capture_screen(grab=grab, which: str = "active") -> bytes:
    """A picture of the screen you're using for the AI (`picture`: JPEG, long side <=
    MAX_SIDE px, with the pointer)."""
    try:
        img = grab(which)
    except Exception as e:
        log.exception("Screen capture failed")
        raise ScreenCaptureError("I couldn't capture your screen.") from e
    if is_all_black(img):
        hint = (
            " On a Mac, give Screen Recording permission to Terminal or Python in System Settings."
            if sys.platform == "darwin"
            else ""
        )
        raise ScreenCaptureError("Your screenshot came out completely black." + hint)
    return picture(img)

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

    def to_screen_norm(self, x: float, y: float) -> tuple[int, int]:
        """Map normalized 0..1000 coordinates (Gemini's native vision grid) to monitor pixels."""
        left, top, width, height = self.monitor
        return (round(left + x * width / 1000), round(top + y * height / 1000))

    def to_picture_norm(self, x: float, y: float) -> tuple[int, int]:
        """Map monitor pixels to normalized 0..1000 coordinates."""
        left, top, width, height = self.monitor
        return (round((x - left) * 1000 / max(1, width)),
                round((y - top) * 1000 / max(1, height)))  # fmt: skip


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
    return img.resize((round(img.width * scale), round(img.height * scale)), Image.BILINEAR)


def is_all_black(img: Image.Image) -> bool:
    if img.mode == "RGB" and img.width > 0 and img.height > 0:
        # Probe a 3x3 grid first: any non-black pixel proves the frame isn't all black in ~1 us,
        # avoiding a full-frame grayscale copy on 99.99% of real screenshots.
        w, h = img.size
        for fy in (0.5, 0.25, 0.75):
            y = min(h - 1, int(h * fy))
            for fx in (0.5, 0.25, 0.75):
                r, g, b = img.getpixel((min(w - 1, int(w * fx)), y))
                if r * 299 + g * 587 + b * 114 >= 10000:
                    return False
    return img.convert("L").getextrema()[1] < 10


def to_png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def to_jpeg(img: Image.Image, quality: int = QUALITY) -> bytes:
    buf = io.BytesIO()
    rgb = img if img.mode == "RGB" else img.convert("RGB")
    rgb.save(buf, format="JPEG", quality=quality)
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
    orig_w, orig_h = img.size
    small = downscale(img)
    if pointer is not None:
        if small is img:
            small = img.copy()
        sx = small.width / max(1, orig_w)
        sy = small.height / max(1, orig_h)
        draw_pointer(
            small,
            (round(pointer[0] * sx), round(pointer[1] * sy)),
            scale=max(1.0, small.height / 1080),
        )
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


_monitors_cache: tuple[float, list[dict]] = (-1e9, [])


def _monitors() -> list[dict]:
    """mss's monitors (without the "all of them" one), looked up at most every 5 s."""
    global _monitors_cache
    at, found = _monitors_cache
    if time.monotonic() - at > 5.0 or not found:
        import mss

        with per_monitor_dpi(), mss.MSS() as sct:
            found = list(sct.monitors[1:])
        _monitors_cache = (time.monotonic(), found)
    return found


SKETCH = (64, 36)


def idle_seconds() -> float:
    """How long since the user last touched the mouse or keyboard (0 when it can't tell)."""
    if sys.platform != "win32":
        return 0.0
    import ctypes

    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]

    info = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return 0.0
    return ((ctypes.windll.kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000.0


def foreground_center() -> tuple[int, int] | None:
    """Centre of Windows' current foreground window (including Abdoh's own if focused)."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        with per_monitor_dpi():
            user32 = ctypes.windll.user32
            hwnd = user32.GetForegroundWindow()
            if not hwnd or not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
                return None
            rect = wintypes.RECT()
            if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                return None
            if rect.right <= rect.left or rect.bottom <= rect.top:
                return None
            return (rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2
    except Exception:
        return None


_track_lock = threading.Lock()
_track_mouse: tuple[int, int] | None = None
_track_hwnd: int = 0
_track_source: str = "mouse"  # "mouse" or "window": whichever changed most recently


def _active_point(window: FrontWindow | None = None) -> tuple[int, int] | None:
    """Where the user is looking/working right now, across multiple monitors: follows mouse
    movement immediately, AND follows foreground-window switches (Alt+Tab or opening an app on
    another screen) even when the mouse stays on the old monitor."""
    global _track_mouse, _track_hwnd, _track_source
    mouse = mouse_point()
    fg_hwnd = 0
    if sys.platform == "win32":
        try:
            import ctypes

            fg_hwnd = int(ctypes.windll.user32.GetForegroundWindow() or 0)
        except Exception:
            fg_hwnd = 0
    with _track_lock:
        mouse_moved = (
            mouse is not None
            and _track_mouse is not None
            and (abs(mouse[0] - _track_mouse[0]) > 4 or abs(mouse[1] - _track_mouse[1]) > 4)
        )
        fg_changed = bool(fg_hwnd and _track_hwnd and fg_hwnd != _track_hwnd)
        if mouse_moved:
            _track_source = "mouse"
        elif fg_changed:
            _track_source = "window"
        if mouse is not None:
            _track_mouse = mouse
        if fg_hwnd:
            _track_hwnd = fg_hwnd
        source = _track_source
    if source == "window":
        return foreground_center() or (window.center if window is not None else None) or mouse
    return mouse or foreground_center() or (window.center if window is not None else None)


def working_point() -> tuple[int, int] | None:
    """Where you (or Abdoh's hands) work now, in the screens' real pixels: the mouse or the
    window in front, whichever moved last, as Abdoh's own look and edge glow follow it. Abdoh
    moving the mouse to another screen (`set_active_point`) counts."""
    return _active_point(front_window())


def set_active_point(point: tuple[int, int]) -> None:
    """Explicitly point active-monitor tracking at `point` (e.g. after Abdoh moves the mouse to
    another monitor) so the next capture and edge glow follow that monitor immediately."""
    global _track_mouse, _track_hwnd, _track_source
    fg_hwnd = 0
    if sys.platform == "win32":
        try:
            import ctypes

            fg_hwnd = int(ctypes.windll.user32.GetForegroundWindow() or 0)
        except Exception:
            fg_hwnd = 0
    with _track_lock:
        _track_mouse = (int(point[0]), int(point[1]))
        _track_source = "mouse"
        if fg_hwnd:
            _track_hwnd = fg_hwnd


def active_monitors() -> list[tuple[int, int, int, int]]:
    """Physical (left, top, width, height) rects of all active monitors."""
    try:
        with per_monitor_dpi():
            return [(m["left"], m["top"], m["width"], m["height"]) for m in _monitors()]
    except Exception:
        log.debug("Couldn't list active monitors", exc_info=True)
        return []


def sketch(
    window: FrontWindow | None = None,
    which: str = "active",
    point: tuple[int, int] | None = None,
):
    """A tiny grey picture (SKETCH, numpy) of the screen you're using, made by Windows itself
    (StretchBlt into a 64 x 36 bitmap): about a millisecond, where a full picture takes tens.
    Watching live checks the screen with it several times a second (story 269). None when it
    can't be made (then a full picture is used)."""
    if sys.platform != "win32":
        return None
    import ctypes

    import numpy as np

    try:
        with per_monitor_dpi():
            if point is not None:
                target = point
            elif which == "window":
                target = (
                    (window.center if window is not None else None)
                    or foreground_center()
                    or front_window().center
                    or mouse_point()
                )
            else:
                target = _active_point(window)
            monitor = pick_monitor(_monitors(), target)
            user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
            gdi32.CreateCompatibleDC.restype = ctypes.c_void_p
            gdi32.CreateDIBSection.restype = ctypes.c_void_p
            gdi32.SelectObject.restype = ctypes.c_void_p
            user32.GetDC.restype = ctypes.c_void_p
            screen = user32.GetDC(None)
            memory = gdi32.CreateCompatibleDC(ctypes.c_void_p(screen))
            w, h = SKETCH[0] * 4, SKETCH[1] * 4  # sampled, then averaged in fours
            header = (ctypes.c_uint32 * 10)(40, w, ctypes.c_uint32(-h).value, 1 | (32 << 16), 0)
            bits = ctypes.c_void_p()
            bitmap = gdi32.CreateDIBSection(ctypes.c_void_p(memory), header, 0,
                                            ctypes.byref(bits), None, 0)  # fmt: skip
            old = gdi32.SelectObject(ctypes.c_void_p(memory), ctypes.c_void_p(bitmap))
            try:
                gdi32.SetStretchBltMode(ctypes.c_void_p(memory), 3)  # COLORONCOLOR: quick
                gdi32.StretchBlt(ctypes.c_void_p(memory), 0, 0, w, h, ctypes.c_void_p(screen),
                                 monitor["left"], monitor["top"], monitor["width"],
                                 monitor["height"], 0x00CC0020)  # SRCCOPY  # fmt: skip
                raw = np.ctypeslib.as_array((ctypes.c_uint8 * (w * h * 4)).from_address(bits.value))
                bgra = raw.reshape(h, w, 4).astype(np.float32)
                grey = bgra[..., 2] * 0.299 + bgra[..., 1] * 0.587 + bgra[..., 0] * 0.114
                grey = grey.reshape(SKETCH[1], 4, SKETCH[0], 4).mean(axis=(1, 3))
            finally:
                gdi32.SelectObject(ctypes.c_void_p(memory), ctypes.c_void_p(old))
                gdi32.DeleteObject(ctypes.c_void_p(bitmap))
                gdi32.DeleteDC(ctypes.c_void_p(memory))
                user32.ReleaseDC(None, ctypes.c_void_p(screen))
        return grey
    except Exception:
        log.debug("Couldn't sketch the screen", exc_info=True)
        return None


_mss_tls = threading.local()


def _sct():
    """Thread-local mss handle reused across captures (avoids GDI setup/teardown per frame)."""
    sct = getattr(_mss_tls, "sct", None)
    if sct is None:
        import mss

        sct = _mss_tls.sct = mss.MSS()
    return sct


def grab_place(which: str = "active") -> tuple[int, int, int, int] | None:
    """The screen you're using (`grab`'s "active" or "window"): left, top, width, height."""
    try:
        with per_monitor_dpi():
            monitors = _monitors()
            if not monitors:
                return None
            if which == "window":
                point = foreground_center() or front_window().center or mouse_point()
            else:
                point = _active_point()
            monitor = pick_monitor(monitors, point)
            return monitor["left"], monitor["top"], monitor["width"], monitor["height"]
    except Exception:
        log.debug("Couldn't tell which screen is in use", exc_info=True)
        return None


def grab(
    which: str = "active",
    window: FrontWindow | None = None,
    point: tuple[int, int] | None = None,
) -> Image.Image:
    """A picture of the screen you're using ("active": follows your mouse AND foreground window
    switches across monitors; "window": prefers the current foreground window), or of all of
    them ("all"), or the monitor holding `point`. Its info says where it is ("monitor": left,
    top, width, height) and where the pointer is in it ("pointer")."""
    with per_monitor_dpi():  # real pixels: window places match the screens
        sct = _sct()
        mouse = mouse_point()
        if which == "all":
            monitor = sct.monitors[0]
        elif point is not None:
            monitor = pick_monitor(sct.monitors[1:], point)
        elif which == "window":
            target = (
                (window.center if window is not None else None)
                or foreground_center()
                or front_window().center
                or mouse
            )
            monitor = pick_monitor(sct.monitors[1:], target)
        else:
            monitor = pick_monitor(sct.monitors[1:], _active_point(window))
        shot = sct.grab(monitor)
        image = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    place = (monitor["left"], monitor["top"], monitor["width"], monitor["height"])
    image.info["monitor"] = place
    if mouse is not None:
        x, y = mouse[0] - place[0], mouse[1] - place[1]
        if 0 <= x < place[2] and 0 <= y < place[3]:
            image.info["pointer"] = (x, y)
    return image


def capture_screen(grab=grab, which: str = "active", point: tuple[int, int] | None = None) -> bytes:
    """A picture of the screen you're using for the AI (`picture`: JPEG, long side <=
    MAX_SIDE px, with the pointer)."""
    try:
        img = grab(which, point=point) if point is not None else grab(which)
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

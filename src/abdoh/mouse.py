"""The mouse, moved and clicked by Abdoh (the phone as a remote control, ABDOH_EPIC_12.md story
160). Windows only, through SendInput, like desk.py's keyboard.

Points are the screens' real pixels, as mss gives the monitors (Abdoh's process is DPI-aware:
mss makes it so). Each call makes its thread per-monitor DPI-aware while it runs, so
SetCursorPos takes those same pixels on every screen, whatever its Windows scaling.
"""

import sys

from abdoh.commands.actions import ActionError

LEFT, RIGHT = "left", "right"
_DOWN = {LEFT: 0x0002, RIGHT: 0x0008}  # MOUSEEVENTF_LEFTDOWN, RIGHTDOWN
_UP = {LEFT: 0x0004, RIGHT: 0x0010}  # ... UP
WHEEL, HWHEEL = 0x0800, 0x1000
WHEEL_STEP = 120  # one notch of the wheel
PER_MONITOR_AWARE_V2 = -4  # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2


def _user32():
    if sys.platform != "win32":
        raise ActionError("The mouse can only be used on Windows for now.")
    import ctypes

    return ctypes.WinDLL("user32", use_last_error=True)


class _Aware:
    """This thread per-monitor DPI-aware while inside (Windows 10 1607 and later)."""

    def __enter__(self):
        import ctypes

        self._old = None
        setter = getattr(_user32(), "SetThreadDpiAwarenessContext", None)
        if setter is not None:
            setter.restype = ctypes.c_void_p
            setter.argtypes = [ctypes.c_void_p]
            self._old = setter(ctypes.c_void_p(PER_MONITOR_AWARE_V2))
            self._setter = setter
        return self

    def __exit__(self, *exc):
        import ctypes

        if self._old:
            self._setter(ctypes.c_void_p(self._old))


def _send(flags: int, data: int = 0) -> None:
    import ctypes
    from ctypes import wintypes

    class MouseInput(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG),
            ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class KeyboardInput(ctypes.Structure):  # only here so the union has Windows' size
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class Union(ctypes.Union):
        _fields_ = [("mi", MouseInput), ("ki", KeyboardInput)]

    class Input(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", Union)]

    event = Input()
    event.type = 0  # INPUT_MOUSE
    event.u.mi = MouseInput(0, 0, data & 0xFFFFFFFF, flags, 0, 0)
    if _user32().SendInput(1, ctypes.byref(event), ctypes.sizeof(Input)) != 1:
        raise ActionError("The mouse couldn't be used here.")


class Mouse:
    """The real mouse. Tests use a fake with the same methods."""

    def move(self, x: int, y: int) -> None:
        with _Aware():
            if not _user32().SetCursorPos(int(x), int(y)):
                raise ActionError("The mouse couldn't be moved there.")

    def position(self) -> tuple[int, int]:
        import ctypes
        from ctypes import wintypes

        point = wintypes.POINT()
        with _Aware():
            _user32().GetCursorPos(ctypes.byref(point))
        return point.x, point.y

    def press(self, button: str = LEFT) -> None:
        _send(_DOWN[button])

    def release(self, button: str = LEFT) -> None:
        _send(_UP[button])

    def click(self, button: str = LEFT, times: int = 1) -> None:
        for _ in range(times):
            _send(_DOWN[button])
            _send(_UP[button])

    def scroll(self, down: float = 0.0, right: float = 0.0) -> None:
        """`down` and `right` in notches of the wheel (fractions are fine: a touchpad's)."""
        if down:
            _send(WHEEL, -round(down * WHEEL_STEP))
        if right:
            _send(HWHEEL, round(right * WHEEL_STEP))

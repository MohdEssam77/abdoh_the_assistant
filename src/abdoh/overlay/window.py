"""The overlay's windows on Windows (story 266): one per monitor, made when something is drawn
there.

Each is a layered window (per-pixel alpha, UpdateLayeredWindowIndirect) that is:
- click-through (WS_EX_TRANSPARENT): every click goes to the app under it;
- always on top, never focused (WS_EX_NOACTIVATE), not in the taskbar or Alt+Tab
  (WS_EX_TOOLWINDOW);
- left out of screen captures (SetWindowDisplayAffinity WDA_EXCLUDEFROMCAPTURE, Windows 10
  2004 and later): Abdoh's own pictures of the screen never show its ink, so the AI doesn't
  see its own marks, and the user's screenshots stay clean.

Its pixels live in a DIB section that numpy writes into directly (premultiplied BGRA); only the
part that changed is sent to the screen. Everything runs on the overlay's own thread
(overlay/__init__.py), which is per-monitor DPI-aware, so a window's pixels are the screen's.
"""

from __future__ import annotations

import ctypes
import logging
import sys
from ctypes import wintypes

import numpy as np

log = logging.getLogger(__name__)

WS_POPUP = 0x80000000
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
EX_STYLE = WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
WDA_EXCLUDEFROMCAPTURE = 0x11
SW_HIDE, SW_SHOWNOACTIVATE = 0, 4
HWND_TOPMOST = -1
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE, SWP_SHOWWINDOW = 0x1, 0x2, 0x10, 0x40
ULW_ALPHA = 2
PM_REMOVE = 1
VK_LBUTTON, VK_RBUTTON, VK_ESCAPE = 0x01, 0x02, 0x1B
SM_SWAPBUTTON = 23
CLASS_NAME = "AbdohOverlay"

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM,
                             wintypes.LPARAM)  # fmt: skip


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT), ("style", wintypes.UINT), ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR),
        ("hIconSm", wintypes.HICON),
    ]  # fmt: skip


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
        ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD), ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", ctypes.c_long), ("biYPelsPerMeter", ctypes.c_long),
        ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD),
    ]  # fmt: skip


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [
        ("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
        ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte),
    ]  # fmt: skip


class UPDATELAYEREDWINDOWINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD), ("hdcDst", wintypes.HDC),
        ("pptDst", ctypes.POINTER(wintypes.POINT)), ("psize", ctypes.POINTER(wintypes.SIZE)),
        ("hdcSrc", wintypes.HDC), ("pptSrc", ctypes.POINTER(wintypes.POINT)),
        ("crKey", wintypes.DWORD), ("pblend", ctypes.POINTER(BLENDFUNCTION)),
        ("dwFlags", wintypes.DWORD), ("prcDirty", ctypes.POINTER(wintypes.RECT)),
    ]  # fmt: skip


def _api():
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.DefWindowProcW.restype = LRESULT
    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM,
                                      wintypes.LPARAM]  # fmt: skip
    user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
    user32.RegisterClassExW.restype = wintypes.ATOM
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.CreateWindowExW.argtypes = [
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU,
        wintypes.HINSTANCE, wintypes.LPVOID,
    ]  # fmt: skip
    user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int, wintypes.UINT]  # fmt: skip
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.UpdateLayeredWindowIndirect.argtypes = [
        wintypes.HWND, ctypes.POINTER(UPDATELAYEREDWINDOWINFO)]  # fmt: skip
    user32.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT,
                                    wintypes.UINT, wintypes.UINT]  # fmt: skip
    user32.GetAsyncKeyState.restype = ctypes.c_short
    user32.GetDC.restype = wintypes.HDC
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi32.CreateDIBSection.restype = wintypes.HBITMAP
    gdi32.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.POINTER(BITMAPINFOHEADER),
                                       wintypes.UINT, ctypes.POINTER(ctypes.c_void_p),
                                       wintypes.HANDLE, wintypes.DWORD]  # fmt: skip
    gdi32.SelectObject.restype = wintypes.HGDIOBJ
    gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    gdi32.DeleteDC.argtypes = [wintypes.HDC]
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE
    return user32, gdi32, kernel32


class Win32Screen:
    """One monitor's overlay window: `buffer` is its pixels (premultiplied BGRA, rows top
    down); `show(dirty)` sends the part that changed."""

    def __init__(self, api, cls_atom, rect: tuple[int, int, int, int], hidden: bool = True):
        self.user32, self.gdi32, kernel32 = api
        self.rect = rect
        left, top, width, height = rect
        self.hwnd = self.user32.CreateWindowExW(
            EX_STYLE, CLASS_NAME, "Abdoh overlay", WS_POPUP, left, top, width, height,
            None, None, kernel32.GetModuleHandleW(None), None,
        )  # fmt: skip
        if not self.hwnd:
            raise OSError(ctypes.get_last_error(), "CreateWindowExW failed")
        if hidden and not self.user32.SetWindowDisplayAffinity(self.hwnd, WDA_EXCLUDEFROMCAPTURE):
            log.debug("The overlay can't be left out of screen captures here")
        header = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), width, -height, 1, 32, 0)
        self.dc = self.gdi32.CreateCompatibleDC(None)
        bits = ctypes.c_void_p()
        self.bitmap = self.gdi32.CreateDIBSection(self.dc, ctypes.byref(header), 0,
                                                  ctypes.byref(bits), None, 0)  # fmt: skip
        if not self.bitmap:
            raise OSError(ctypes.get_last_error(), "CreateDIBSection failed")
        self.old = self.gdi32.SelectObject(self.dc, self.bitmap)
        raw = (ctypes.c_uint8 * (width * height * 4)).from_address(bits.value)
        self.buffer = np.ctypeslib.as_array(raw).reshape(height, width, 4)
        self.buffer[:] = 0
        self.visible = False
        self._first = True

    def show(self, dirty: tuple[int, int, int, int] | None) -> None:
        left, top, width, height = self.rect
        blend = BLENDFUNCTION(0, 0, 255, 1)  # AC_SRC_OVER, per-pixel alpha
        info = UPDATELAYEREDWINDOWINFO()
        info.cbSize = ctypes.sizeof(UPDATELAYEREDWINDOWINFO)
        info.pptDst = ctypes.pointer(wintypes.POINT(left, top))
        info.psize = ctypes.pointer(wintypes.SIZE(width, height))
        info.hdcSrc = self.dc
        info.pptSrc = ctypes.pointer(wintypes.POINT(0, 0))
        info.pblend = ctypes.pointer(blend)
        info.dwFlags = ULW_ALPHA
        if dirty is not None and not self._first:
            info.prcDirty = ctypes.pointer(wintypes.RECT(*dirty))
        screen = self.user32.GetDC(None)
        info.hdcDst = screen
        try:
            if not self.user32.UpdateLayeredWindowIndirect(self.hwnd, ctypes.byref(info)):
                log.debug("UpdateLayeredWindowIndirect failed: %s", ctypes.get_last_error())
        finally:
            self.user32.ReleaseDC(None, screen)
        self._first = False
        if not self.visible:
            self.user32.ShowWindow(self.hwnd, SW_SHOWNOACTIVATE)
            self.visible = True
        self.user32.SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                                 SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)  # fmt: skip

    def hide(self) -> None:
        if self.visible:
            self.user32.ShowWindow(self.hwnd, SW_HIDE)
            self.visible = False

    def close(self) -> None:
        try:
            self.user32.DestroyWindow(self.hwnd)
            self.gdi32.SelectObject(self.dc, self.old)
            self.gdi32.DeleteObject(self.bitmap)
            self.gdi32.DeleteDC(self.dc)
        except Exception:
            log.debug("Couldn't tidy an overlay window", exc_info=True)


class Win32Backend:
    """The overlay's Windows parts, used only from the overlay's thread: windows per monitor,
    the monitors, the mouse and the keys."""

    def __init__(self, hidden_from_capture: bool = True):
        if sys.platform != "win32":
            raise OSError("The overlay is only on Windows for now.")
        ctypes.windll.user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))  # per monitor
        self.api = _api()
        user32, _, kernel32 = self.api
        self._proc = WNDPROC(lambda h, m, w, p: user32.DefWindowProcW(h, m, w, p))
        cls = WNDCLASSEXW()
        cls.cbSize = ctypes.sizeof(WNDCLASSEXW)
        cls.lpfnWndProc = self._proc
        cls.hInstance = kernel32.GetModuleHandleW(None)
        cls.lpszClassName = CLASS_NAME
        self.atom = user32.RegisterClassExW(ctypes.byref(cls))  # 0 if it's already there: fine
        self.hidden = hidden_from_capture
        self._swapped = bool(user32.GetSystemMetrics(SM_SWAPBUTTON))

    def monitors(self) -> list[tuple[int, int, int, int]]:
        import mss

        with mss.MSS() as sct:
            return [(m["left"], m["top"], m["width"], m["height"]) for m in sct.monitors[1:]]

    def screen(self, rect) -> Win32Screen:
        return Win32Screen(self.api, self.atom, rect, self.hidden)

    def pump(self) -> None:
        user32 = self.api[0]
        msg = wintypes.MSG()
        while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_REMOVE):
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    def mouse(self) -> tuple[int, int] | None:
        point = wintypes.POINT()
        if self.api[0].GetCursorPos(ctypes.byref(point)):
            return point.x, point.y
        return None

    def pressed(self, what: str) -> bool:
        """Is the mouse's main button (`click`) or Esc (`escape`) down now?"""
        key = {"click": VK_RBUTTON if self._swapped else VK_LBUTTON, "escape": VK_ESCAPE}[what]
        return bool(self.api[0].GetAsyncKeyState(key) & 0x8000)


def put(buffer: np.ndarray, left: int, top: int, image) -> tuple[int, int, int, int] | None:
    """Lay an RGBA picture over the window's pixels (premultiplied BGRA) at left, top; the
    box it covered, or None when it's off the window."""
    height, width = buffer.shape[:2]
    x0, y0 = max(0, left), max(0, top)
    x1, y1 = min(width, left + image.width), min(height, top + image.height)
    if x1 <= x0 or y1 <= y0:
        return None
    if (x1 - x0, y1 - y0) != image.size:
        image = image.crop((x0 - left, y0 - top, x1 - left, y1 - top))
    # Pillow makes the window's kind of pixels itself, many times faster than numpy's floats
    src = np.frombuffer(image.convert("RGBA").tobytes("raw", "BGRa"), np.uint8)
    src = src.reshape(y1 - y0, x1 - x0, 4)
    dst = buffer[y0:y1, x0:x1]
    under = dst.any(axis=(1, 2))  # the rows where something's drawn already
    dst[~under] = src[~under]
    if under.any():
        top_px = src[under].astype(np.uint16)
        rest = dst[under] * (255 - top_px[..., 3:4])
        dst[under] = (top_px + (rest + 127) // 255).clip(0, 255)
    return x0, y0, x1, y1

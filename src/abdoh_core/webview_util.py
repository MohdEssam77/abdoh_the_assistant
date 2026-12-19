"""Shared desktop WebView2 helpers: cache busting, theme detection, DWM titlebar, focus check."""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
import sys
from pathlib import Path

log = logging.getLogger(__name__)

WEBVIEW2_CLIENT = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"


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


def apply_window_theme(window, dark: bool, title: str = "Abdoh") -> None:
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
            hwnd = ctypes.windll.user32.FindWindowW(None, title)
        if not hwnd:
            return
        value = ctypes.c_int(1 if dark else 0)
        dwm = ctypes.windll.dwmapi.DwmSetWindowAttribute
        # 20 = DWMWA_USE_IMMERSIVE_DARK_MODE (Win10 20H1+/Win11); 19 = older Win10 builds
        if dwm(ctypes.c_void_p(hwnd), 20, ctypes.byref(value), ctypes.sizeof(value)) != 0:
            dwm(ctypes.c_void_p(hwnd), 19, ctypes.byref(value), ctypes.sizeof(value))
    except Exception:
        log.debug("Couldn't update the window titlebar theme", exc_info=True)

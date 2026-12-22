"""System tray icon for standalone Codoh.

Shows Codoh's status color at a glance (idle indigo, working blue, waiting-approval amber,
error red) and provides quick controls: Show Codoh, Voice notices, Start at login, Quit Codoh.
"""

from __future__ import annotations

import logging
import threading

from PIL import Image

from abdoh_core import autostart as core_autostart
from abdoh_core.events import Bus
from codoh import logo
from codoh.ui import autostart_config

log = logging.getLogger(__name__)

TITLE_MAX = 127

STATUS_LABELS = {
    "idle": "Ready",
    "working": "Working…",
    "waiting": "Waiting for your input",
    "error": "Error",
}


def status_key(status: str) -> str:
    """Normalize a status string into one of: idle, working, waiting, error."""
    lower = str(status or "").strip().lower()
    if lower in logo.STATUS_COLORS:
        return lower
    if lower.startswith("error") or "failed" in lower:
        return "error"
    if "wait" in lower or "approv" in lower or "question" in lower:
        return "waiting"
    if "work" in lower or "run" in lower or "think" in lower:
        return "working"
    return "idle"


def status_color(status: str) -> tuple[int, int, int]:
    """RGB color for the given Codoh status."""
    return logo.STATUS_COLORS[status_key(status)]


def icon_image(status: str = "idle", size: int = 64) -> Image.Image:
    """Render Codoh's </> tile tinted for ``status``."""
    return logo.status_tile(status_key(status), size=size)


class CodohTray:
    """Standalone system tray icon for Codoh."""

    def __init__(
        self,
        bus: Bus,
        *,
        autostart_cfg=None,
        autostart_mod=core_autostart,
        voice_on: bool = True,
        pystray_mod=None,
    ) -> None:
        if pystray_mod is None:
            import pystray as pystray_mod

        self.bus = bus
        self._autostart = autostart_mod
        self._autostart_cfg = autostart_cfg if autostart_cfg is not None else autostart_config()
        self.status = "idle"
        self.detail = ""
        self.voice_on = bool(voice_on)
        self.starts_at_login = False

        item, menu = pystray_mod.MenuItem, pystray_mod.Menu
        self.icon = pystray_mod.Icon(
            "codoh",
            icon_image(self.status),
            "Codoh",
            menu(
                item("Show Codoh", lambda: self.bus.emit("show"), default=True),
                item("Open without mods", lambda: self.bus.emit("safe_mode")),
                item(
                    "Voice notices",
                    self.toggle_voice,
                    checked=lambda _item: self.voice_on,
                ),
                item(
                    "Start at login",
                    self.toggle_login,
                    checked=lambda _item: self.starts_at_login,
                ),
                menu.SEPARATOR,
                item("Quit Codoh", lambda: self.bus.request("quit")),
            ),
        )

    def start(self) -> None:
        threading.Thread(target=self.icon.run, name="codoh-tray", daemon=True).start()
        threading.Thread(target=self._check_login, name="codoh-autostart", daemon=True).start()

    def stop(self) -> None:
        try:
            self.icon.stop()
        except Exception:
            log.debug("Couldn't stop Codoh tray icon", exc_info=True)

    # ----- menu actions -----

    def toggle_voice(self) -> None:
        self.bus.request("voice", not self.voice_on)

    def toggle_login(self) -> None:
        wanted = not self.starts_at_login
        threading.Thread(target=self._set_login, args=(wanted,), daemon=True).start()

    def _set_login(self, wanted: bool) -> None:
        try:
            if wanted:
                self._autostart.install(self._autostart_cfg)
            else:
                self._autostart.uninstall(self._autostart_cfg)
            self.starts_at_login = wanted
        except Exception:
            log.exception("Couldn't change Codoh start at login")
        try:
            self.icon.update_menu()
        except Exception:
            pass

    def _check_login(self) -> None:
        try:
            self.starts_at_login = bool(self._autostart.is_installed(self._autostart_cfg))
            self.icon.update_menu()
        except Exception:
            log.debug("Couldn't check Codoh start at login", exc_info=True)

    # ----- visual updates -----

    def notify(self, text: str) -> None:
        """Show a native OS notification from Codoh's tray icon."""
        try:
            self.icon.notify(str(text), "Codoh")
        except Exception:
            log.debug("Couldn't show a Codoh tray notification", exc_info=True)

    def show_status(self, status: str, detail: str = "") -> None:
        key = status_key(status)
        if key == self.status and detail == self.detail:
            return
        self.status = key
        self.detail = str(detail or "")
        self.icon.icon = icon_image(key)
        self._update_title()

    def show_voice(self, on: bool) -> None:
        self.voice_on = bool(on)
        try:
            self.icon.update_menu()
        except Exception:
            pass

    def _update_title(self) -> None:
        label = self.detail or STATUS_LABELS.get(self.status, "Ready")
        title = f"Codoh: {label}"
        self.icon.title = title if len(title) <= TITLE_MAX else title[: TITLE_MAX - 1] + "…"

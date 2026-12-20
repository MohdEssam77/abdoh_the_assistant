"""A Start Menu shortcut for Abdoh, with its own icon (Windows)."""

import subprocess
import sys
from pathlib import Path

from abdoh.autostart import launch_command
from abdoh.config import DEFAULT_APP_DIR
from abdoh_core import shortcut as _core
from abdoh_core.shortcut import NO_WINDOW  # noqa: F401

STATE_DIR = Path.home() / ".abdoh"
ICON = STATE_DIR / "abdoh.ico"
DESCRIPTION = "Abdoh, your voice assistant"


def start_menu_shortcut() -> Path:
    return _core.start_menu_shortcut("Abdoh")


def make_icon(path: Path | None = None) -> Path:
    from abdoh.logo import tile

    target = ICON if path is None else Path(path)
    return _core.make_icon(tile, target)


def create_shortcut(
    path: Path, command: list[str], workdir: Path, icon: Path, run=subprocess.run
) -> Path:
    return _core.create_shortcut(path, command, workdir, icon, run=run, description=DESCRIPTION)


def install(login: bool = False, autostart=None, run=subprocess.run) -> list[str]:
    """Add Abdoh to the Start Menu (and optionally start it at login). Returns what was done."""
    if autostart is None:
        from abdoh import autostart
    if sys.platform != "win32":
        done = ["The Start Menu shortcut is Windows-only."]
    else:
        command = launch_command(show=True)
        lnk = create_shortcut(start_menu_shortcut(), command, DEFAULT_APP_DIR, make_icon(), run)
        done = [f"Added Abdoh to the Start Menu ({lnk})."]
    if login:
        done.append(autostart.install())
    return done


def uninstall(autostart=None) -> list[str]:
    if autostart is None:
        from abdoh import autostart
    done = []
    lnk = start_menu_shortcut()
    if lnk.exists():
        lnk.unlink()
        done.append("Removed the Start Menu shortcut.")
    done.append(autostart.uninstall())
    return done

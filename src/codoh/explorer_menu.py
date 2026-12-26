""" "Open in Codoh" in Explorer, on a folder and on the empty space inside one (ABDOH_EPIC_27.md,
story 370): two entries of this Windows user, so no admin rights. Off until you switch it on.
Windows 11 shows it under "Show more options"; the top menu is only for apps with a signed package.
installer/codoh.iss offers the same entries, and removes them.
"""

from __future__ import annotations

import subprocess
import sys

CLASSES = r"Software\Classes"
PLACES = (r"Directory\shell\Codoh", r"Directory\Background\shell\Codoh")
TITLE = "Open in Codoh"


def _registry():
    if sys.platform != "win32":
        return None
    import winreg

    return winreg


def command() -> tuple[str, str]:
    """(what Windows runs, where its icon is). %V is the folder."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" open "%V"', f'"{sys.executable}",0'
    from abdoh_core.autostart import python_for_background

    python = python_for_background()
    return f'{subprocess.list2cmdline([python, "-m", "codoh", "open"])} "%V"', ""


def is_on(reg=None) -> bool | None:
    """None: this isn't Windows."""
    reg = reg or _registry()
    if reg is None:
        return None
    try:
        for place in PLACES:
            with reg.OpenKey(reg.HKEY_CURRENT_USER, rf"{CLASSES}\{place}\command"):
                pass
    except OSError:
        return False
    return True


def switch(on: bool, reg=None) -> None:
    """Into the menu, or out of it. OSError when Windows doesn't let it."""
    reg = reg or _registry()
    if reg is None:
        raise OSError("That's only on Windows.")
    run, icon = command()
    for place in PLACES:
        path = rf"{CLASSES}\{place}"
        if not on:
            for key in (rf"{path}\command", path):
                try:
                    reg.DeleteKey(reg.HKEY_CURRENT_USER, key)
                except FileNotFoundError:
                    pass
            continue
        with reg.CreateKey(reg.HKEY_CURRENT_USER, path) as key:
            reg.SetValueEx(key, "", 0, reg.REG_SZ, TITLE)
            reg.SetValueEx(key, "MultiSelectModel", 0, reg.REG_SZ, "Single")
            if icon:
                reg.SetValueEx(key, "Icon", 0, reg.REG_SZ, icon)
        with reg.CreateKey(reg.HKEY_CURRENT_USER, rf"{path}\command") as key:
            reg.SetValueEx(key, "", 0, reg.REG_SZ, run)

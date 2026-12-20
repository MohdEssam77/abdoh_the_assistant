"""Parameterized Windows Start Menu shortcut and .ico writer."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable
from pathlib import Path

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# Values are passed in environment variables, so paths with spaces or quotes are safe.
_SCRIPT = (
    "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:ABDOH_LNK); "
    "$s.TargetPath = $env:ABDOH_TARGET; $s.Arguments = $env:ABDOH_ARGS; "
    "$s.WorkingDirectory = $env:ABDOH_DIR; $s.IconLocation = $env:ABDOH_ICON; "
    "$s.Description = $env:ABDOH_DESC; $s.Save()"
)


def start_menu_shortcut(name: str = "Abdoh") -> Path:
    programs = (
        Path(os.environ.get("APPDATA", Path.home())) / "Microsoft/Windows/Start Menu/Programs"
    )
    return programs / f"{name}.lnk"


def make_icon(tile_fn: Callable[[int], object], path: Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tile_fn(256).save(target, sizes=[(16, 16), (32, 32), (48, 48), (256, 256)])
    return target


def create_shortcut(
    path: Path,
    command: list[str],
    workdir: Path,
    icon: Path,
    run=subprocess.run,
    description: str = "",
) -> Path:
    env = {
        **os.environ,
        "ABDOH_LNK": str(path),
        "ABDOH_TARGET": command[0],
        "ABDOH_ARGS": subprocess.list2cmdline(command[1:]),
        "ABDOH_DIR": str(workdir),
        "ABDOH_ICON": str(icon),
        "ABDOH_DESC": description,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _SCRIPT],
        env=env,
        check=True,
        capture_output=True,
        creationflags=NO_WINDOW,
    )
    return path

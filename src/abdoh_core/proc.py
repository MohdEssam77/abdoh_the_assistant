"""Shared subprocess, user-folder, and Claude Code CLI discovery helpers."""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

log = logging.getLogger(__name__)

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # no console flash when run by pythonw

# Your main folders, and their names in Windows' "User Shell Folders" registry key (they can
# live elsewhere than your home folder, e.g. in OneDrive).
_KNOWN_FOLDERS = {
    "Desktop": "Desktop",
    "Documents": "Personal",
    "Downloads": "{374DE290-123F-4565-9164-39C4925E467B}",
    "Pictures": "My Pictures",
}

# Credentials that would make Claude Code bill an API account instead of your subscription,
# and the marker Claude Code sets for its own child processes.
_STRIPPED_ENV = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDECODE")

# A command may run this long (Claude Code's own limit is 2 minutes, at most 10).
COMMAND_LIMITS = {"BASH_DEFAULT_TIMEOUT_MS": "600000", "BASH_MAX_TIMEOUT_MS": "1800000"}

FAILED = "Claude couldn't answer that right now."
NOT_SIGNED_IN = (
    "Claude Code isn't signed in. Open Claude Code and sign in with your Claude account."
)
LIMIT = "You've reached your Claude usage limit for now."


def _exe_name() -> str:
    return "claude.exe" if sys.platform == "win32" else "claude"


def _version(dirname: str) -> tuple[int, ...]:
    """'anthropic.claude-code-2.1.325-win32-x64' -> (2, 1, 325)."""
    m = re.search(r"claude-code-(\d+(?:\.\d+)*)", dirname)
    return tuple(int(x) for x in m.group(1).split(".")) if m else ()


def editor_binaries(home: Path) -> list[Path]:
    """Claude Code binaries bundled with the VS Code (or similar) extension, newest first."""
    found = []
    for editor in (".vscode", ".vscode-insiders", ".cursor", ".windsurf"):
        for ext in (home / editor / "extensions").glob("anthropic.claude-code-*"):
            exe = ext / "resources" / "native-binary" / _exe_name()
            if exe.is_file():
                found.append((_version(ext.name), exe))
    return [exe for _, exe in sorted(found, reverse=True)]


def find_claude_code(configured: str = "", home: Path | None = None, which=shutil.which):
    """Path to Claude Code: config, PATH, ~/.local/bin, then an editor extension's copy."""
    home = home or Path.home()
    if configured:
        path = Path(configured).expanduser()
        if path.is_file():
            return path
        log.warning("claude.code_path not found: %s", path)
        return None
    on_path = which("claude")
    if on_path:
        return Path(on_path)
    local = home / ".local" / "bin" / _exe_name()
    if local.is_file():
        return local
    bundled = editor_binaries(home)
    return bundled[0] if bundled else None


def child_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in _STRIPPED_ENV}
    for key, value in COMMAND_LIMITS.items():
        env.setdefault(key, value)
    return env


def _shell_folder(name: str) -> str | None:
    """Where Windows keeps one of your folders (from the registry), or None."""
    if sys.platform != "win32":
        return None
    import winreg

    key = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            value, _ = winreg.QueryValueEx(k, name)
    except OSError:
        return None
    return os.path.expandvars(value) if isinstance(value, str) and value else None


def user_folders(home: Path | None = None, lookup=_shell_folder) -> dict[str, Path]:
    """Your Desktop, Documents, Downloads and Pictures folders, wherever they really are."""
    home = home or Path.home()
    return {name: Path(lookup(key) or home / name) for name, key in _KNOWN_FOLDERS.items()}


def auth_status(exe: Path, run=subprocess.run) -> dict | None:
    """`claude auth status` as a dict (loggedIn, authMethod, subscriptionType, ...)."""
    try:
        out = run(
            [str(exe), "auth", "status"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            env=child_env(),
            creationflags=NO_WINDOW,
        ).stdout
        start = out.find("{")
        return json.JSONDecoder().raw_decode(out[start:])[0] if start >= 0 else None
    except (OSError, subprocess.SubprocessError, ValueError):
        log.warning("Couldn't check Claude Code's sign-in", exc_info=True)
        return None


def describe_status(info: dict | None) -> str:
    if not info:
        return "Claude Code (couldn't check sign-in)"
    if not info.get("loggedIn"):
        return "Claude Code (not signed in)"
    if info.get("authMethod") == "claude.ai":
        plan = info.get("subscriptionType") or info.get("planTier") or "Claude"
        return f"{plan.capitalize()} subscription (Claude Code)"
    return "Claude Code"


def _clock(epoch_seconds) -> str:
    t = datetime.fromtimestamp(float(epoch_seconds))
    minutes = f":{t.minute:02d}" if t.minute else ""
    return f"{t.hour % 12 or 12}{minutes} {'AM' if t.hour < 12 else 'PM'}"


def limit_message(resets_at=None) -> str:
    try:
        return f"{LIMIT} It resets at {_clock(resets_at)}." if resets_at else LIMIT
    except (TypeError, ValueError, OverflowError, OSError):
        return LIMIT


def error_message(detail: str) -> str:
    """A speakable message for an error Claude Code reported."""
    d = detail.lower()
    if any(w in d for w in ("login", "log in", "sign in", "logged in", "authenticat", "api key")):
        return NOT_SIGNED_IN
    if "limit" in d:
        return LIMIT
    return FAILED

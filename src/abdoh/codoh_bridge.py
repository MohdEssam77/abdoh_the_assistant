"""Optional authenticated localhost IPC client from Abdoh to standalone Codoh.

Talks strictly through ``abdoh_core.ipc.LocalBridgeClient("codoh")`` and never imports ``codoh``.
Handles binary discovery for launching Codoh when installed, live status/ping, active chat brief,
full status report, voice actions (``ACTION codoh:``), and focusing/launching Codoh.
"""

from __future__ import annotations

import importlib.util
import logging
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from abdoh_core.ipc import LocalBridgeClient
from abdoh_core.proc import NO_WINDOW

log = logging.getLogger(__name__)

PING_TIMEOUT = 1.5
BRIEF_TIMEOUT = 1.5
ACTION_TIMEOUT = 15.0

OFFLINE_ACT_MSG = "Codoh isn't running right now. Say 'open Codoh' to launch it."
OFFLINE_REPORT_TEMPLATE = (
    "Codoh isn't running right now. The user's request was: \"{request}\". "
    "Say so in one short sentence and offer to open Codoh. Don't ask for Codoh's state again."
)

# Short summary phrases for silent ACTION codoh turns in Abdoh's transcript.
DONE_WORDS: dict[str, str] = {
    "new": "started a Codoh chat",
    "create": "made the folder and a Codoh chat",
    "open": "opened the folder in Codoh",
    "send": "told Codoh",
    "set": "changed Codoh's settings",
    "allow": "allowed it in Codoh",
    "always": "allowed it in Codoh for this chat",
    "deny": "said no to Codoh",
    "answer": "answered Codoh",
    "stop": "stopped Codoh",
    "skip": "skipped the step in Codoh",
    "limit": "told Codoh what to do when the limit resets",
    "chat": "opened that chat in Codoh",
    "rename": "renamed the chat in Codoh",
    "setting": "changed Codoh's settings",
    "layout": "arranged Codoh's window",
    "pin": "pinned it in Codoh",
    "mute": "muted it in Codoh",
    "unmute": "unmuted it in Codoh",
    "beside": "put two chats side by side in Codoh",
    "unpin": "unpinned it in Codoh",
    "to": "told that agent in Codoh",
    "cloud": "did it in Codoh's cloud task",
    "customize": "asked Codoh to change itself",
}


def done_words(arg: str) -> str:
    verb = str(arg or "").split("|")[0].strip().lower()
    return DONE_WORDS.get(verb, "Codoh")


def find_codoh_command() -> list[str] | None:
    """Locate standalone Codoh launch command without importing the ``codoh`` package."""
    if sys.platform == "win32":
        local_app = os.environ.get("LOCALAPPDATA")
        if local_app:
            candidate = Path(local_app) / "Programs" / "Codoh" / "Codoh.exe"
            if candidate.is_file():
                return [str(candidate), "run", "--show"]
    exe = shutil.which("codoh")
    if exe:
        return [exe, "run", "--show"]
    if not getattr(sys, "frozen", False):
        try:
            if importlib.util.find_spec("codoh") is not None:
                return [sys.executable, "-m", "codoh", "run", "--show"]
        except (ImportError, ValueError):
            pass
    return None


class CodohBridge:
    """Abdoh -> Codoh IPC connector client."""

    def __init__(
        self,
        directory: Path | None = None,
        *,
        client: LocalBridgeClient | None = None,
        command_finder: Callable[[], list[str] | None] | None = None,
        popen=subprocess.Popen,
    ) -> None:
        self.directory = Path(directory) if directory is not None else None
        self._client = (
            client if client is not None else LocalBridgeClient("codoh", directory=self.directory)
        )
        self._find_command = command_finder if command_finder is not None else find_codoh_command
        self._popen = popen

    def _command(self) -> list[str] | None:
        try:
            cmd = self._find_command()
            return list(cmd) if cmd else None
        except Exception:
            log.debug("Couldn't probe installed Codoh executable", exc_info=True)
            return None

    def installed(self) -> bool:
        """True if Codoh.exe, ``codoh`` CLI, or ``python -m codoh`` is available."""
        return self._command() is not None

    def connected(self, timeout: float = PING_TIMEOUT) -> bool:
        """True if a live Codoh IPC server responds to ``GET /ipc/ping``."""
        pong = self._client.get("/ipc/ping", timeout=timeout)
        return isinstance(pong, dict) and bool(pong.get("ok"))

    def available_for_prompt(self) -> bool:
        """True when Abdoh should include Codoh instructions in its system prompt."""
        return self._client.available() or self.installed()

    def status(self, timeout: float = PING_TIMEOUT) -> dict:
        """Return connector state for Abdoh Settings and diagnostics."""
        cmd = self._command()
        record = self._client.info()
        running = False
        version = record.version if record is not None else ""
        running_chats = 0
        waiting_chats = 0
        if record is not None:
            pong = self._client.get("/ipc/ping", timeout=timeout)
            if isinstance(pong, dict) and pong.get("ok"):
                running = True
                version = str(pong.get("version") or version)
                running_chats = int(pong.get("running") or 0)
                waiting_chats = int(pong.get("waiting") or 0)
        return {
            "installed": cmd is not None,
            "running": running,
            "connected": running,
            "version": version,
            "running_chats": running_chats,
            "waiting_chats": waiting_chats,
            "exe": cmd[0] if cmd else "",
        }

    def brief(self, timeout: float = BRIEF_TIMEOUT) -> str:
        """Return Codoh's short active-chat brief if connected, else ``""``."""
        if not self._client.available():
            return ""
        resp = self._client.get("/ipc/brief", timeout=timeout)
        if isinstance(resp, dict) and resp.get("ok"):
            return str(resp.get("brief") or "")
        return ""

    def report(self, request: str, timeout: float = ACTION_TIMEOUT) -> str:
        """Query Codoh for a full status report, degrading cleanly when Codoh is offline."""
        resp = self._client.get(
            "/ipc/report",
            params={"request": str(request or "")},
            timeout=timeout,
        )
        if isinstance(resp, dict) and resp.get("ok"):
            return str(resp.get("report") or "")
        return OFFLINE_REPORT_TEMPLATE.format(request=str(request or ""))

    def act(self, arg: str, by_phone: bool = False, timeout: float = ACTION_TIMEOUT) -> dict:
        """Send an ``ACTION codoh:`` command to Codoh via ``POST /ipc/act``."""
        resp = self._client.post(
            "/ipc/act",
            {"arg": str(arg or ""), "by_phone": bool(by_phone)},
            timeout=timeout,
        )
        if isinstance(resp, dict) and resp.get("ok"):
            return {
                "ok": True,
                "said": str(resp.get("said") or ""),
                "chat": str(resp.get("chat") or ""),
                "show": bool(resp.get("show", False)),
            }
        return {
            "ok": False,
            "said": OFFLINE_ACT_MSG,
            "chat": "",
            "show": False,
        }

    def open_app(self, chat: str = "", timeout: float = PING_TIMEOUT) -> bool:
        """Focus running Codoh via ``POST /ipc/open``; if offline but installed, launch detached."""
        resp = self._client.post(
            "/ipc/open",
            {"chat": str(chat or "")},
            timeout=timeout,
        )
        if isinstance(resp, dict) and resp.get("ok"):
            return True
        cmd = self._command()
        if not cmd:
            return False
        try:
            self._popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=NO_WINDOW,
            )
            return True
        except OSError as e:
            log.warning("Couldn't launch Codoh (%s): %s", cmd[0], e)
            return False

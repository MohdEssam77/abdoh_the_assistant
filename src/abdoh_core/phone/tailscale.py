"""Tailscale: how the phone reaches Abdoh or Codoh over a private tailnet.

Tailscale puts your phone and this computer in one private network (a "tailnet").
`tailscale serve` shares a local phone page (on 127.0.0.1 only) in that network over HTTPS, at
https://<this computer>.<tailnet>.ts.net (for port 443) or
https://<this computer>.<tailnet>.ts.net:<https_port> (for e.g. port 8443).

Parameterizing `https_port` allows Abdoh (:443) and Codoh (:8443) to run simultaneously on the
same machine without cross-detecting or unsharing each other's rules.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)

DOWNLOAD = "https://tailscale.com/download"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
TIMEOUT = 10.0
SHARE_SECONDS = 15.0
_LINK = re.compile(r"https://login\.tailscale\.com/\S+")
NOT_RUNNING = "Tailscale isn't running. Open Tailscale and sign in."
TOO_SLOW = "Tailscale didn't answer. Open Tailscale, check it's on, and try again."


def find(which=shutil.which, is_file=Path.is_file) -> str | None:
    """tailscale.exe: on PATH, or where its installer puts it."""
    found = which("tailscale")
    if found:
        return found
    places = (os.environ.get("ProgramFiles"), os.environ.get("ProgramW6432"), r"C:\Program Files")
    for base in places:
        if base:
            path = Path(base) / "Tailscale" / "tailscale.exe"
            if is_file(path):
                return str(path)
    return None


def _run(args: list[str], timeout: float = TIMEOUT) -> subprocess.CompletedProcess:
    return subprocess.run(
        args,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        creationflags=NO_WINDOW,
        stdin=subprocess.DEVNULL,
    )


def _proxies(data) -> list[str]:
    """Every 'Proxy' target in `tailscale serve status --json`, wherever it is."""
    found = []
    if isinstance(data, dict):
        for key, value in data.items():
            if key == "Proxy" and isinstance(value, str):
                found.append(value)
            else:
                found += _proxies(value)
    elif isinstance(data, list):
        for value in data:
            found += _proxies(value)
    return found


def _proxies_for_port(data, https_port: int) -> list[str]:
    """Extract Proxy targets scoped to `https_port` from `tailscale serve status --json`.

    When `data` has standard `Web` or `TCP` port-keyed sections, only entries matching
    `https_port` are inspected so `:443` and `:8443` never cross-detect. For simplified
    dicts without `Web`/`TCP` sections (legacy test mocks), falls back to `_proxies(data)`.
    """
    if not isinstance(data, dict):
        return []
    web = data.get("Web")
    tcp = data.get("TCP")
    has_scoped = isinstance(web, dict) or isinstance(tcp, dict)
    if not has_scoped:
        return _proxies(data)
    found: list[str] = []
    port_suffix = f":{https_port}"
    if isinstance(web, dict):
        for host_port, entry in web.items():
            key = str(host_port)
            if key.endswith(port_suffix) or (https_port == 443 and ":" not in key):
                found.extend(_proxies(entry))
    if isinstance(tcp, dict):
        entry = tcp.get(str(https_port))
        if entry is not None:
            found.extend(_proxies(entry))
    return found


def _format_address(name: str, https_port: int) -> str:
    if not name:
        return ""
    if https_port == 443:
        return f"https://{name}"
    return f"https://{name}:{https_port}"


class Tailscale:
    def __init__(
        self,
        exe: str | None = None,
        run=_run,
        popen=subprocess.Popen,
        find=find,
        clock=time.monotonic,
        https_port: int = 443,
    ):
        self._exe = exe
        self._run = run
        self._popen = popen
        self._find = find
        self._clock = clock
        self.https_port = int(https_port)

    def exe(self) -> str | None:
        if self._exe is None:
            self._exe = self._find()
        return self._exe

    def state(self, port: int) -> dict:
        """What the Settings card shows: {installed, running, signed_in, address, https,
        https_port, shared, error}."""
        state = {
            "installed": False,
            "running": False,
            "signed_in": False,
            "address": "",
            "https": False,
            "https_port": self.https_port,
            "shared": False,
            "error": "",
        }
        exe = self.exe()
        if exe is None:
            return state
        state["installed"] = True
        try:
            done = self._run([exe, "status", "--json"])
            data = json.loads(done.stdout or "{}")
        except subprocess.TimeoutExpired:
            return {**state, "error": TOO_SLOW}
        except (OSError, ValueError):
            log.info("Couldn't read Tailscale's status", exc_info=True)
            return {**state, "error": NOT_RUNNING}
        if not isinstance(data, dict):
            return {**state, "error": NOT_RUNNING}
        backend = str(data.get("BackendState") or "")
        me = data.get("Self") if isinstance(data.get("Self"), dict) else {}
        name = str(me.get("DNSName") or "").rstrip(".")
        state.update(
            running=backend == "Running",
            signed_in=backend in ("Running", "Stopped", "Starting"),
            address=_format_address(name, self.https_port) if backend == "Running" else "",
            https=bool(data.get("CertDomains")),
        )
        if state["running"]:
            state["shared"] = self.shared(port)
        elif backend == "Stopped":
            state["error"] = "Tailscale is off. Turn it on in the Tailscale app."
        elif not state["signed_in"]:
            state["error"] = NOT_RUNNING
        return state

    def peers(self) -> list[dict]:
        """The other computers in the tailnet (not phones): {name, address, online}."""
        exe = self.exe()
        if exe is None:
            return []
        try:
            data = json.loads(self._run([exe, "status", "--json"]).stdout or "{}")
        except (OSError, ValueError, subprocess.TimeoutExpired):
            log.info("Couldn't read who's in the tailnet", exc_info=True)
            return []
        peers = data.get("Peer") if isinstance(data, dict) else None
        found = []
        for peer in (peers or {}).values() if isinstance(peers, dict) else ():
            name = str(peer.get("DNSName") or "").rstrip(".")
            if name and str(peer.get("OS") or "").lower() in ("windows", "macos", "linux"):
                shown = str(peer.get("HostName") or "") or name.split(".")[0]
                found.append({"name": shown, "address": _format_address(name, self.https_port),
                              "online": bool(peer.get("Online"))})  # fmt: skip
        return sorted(found, key=lambda p: (not p["online"], p["name"].lower()))

    def shared(self, port: int) -> bool:
        """Is the phone page shared in the tailnet on `self.https_port` to 127.0.0.1:<port>?"""
        exe = self.exe()
        if exe is None:
            return False
        try:
            done = self._run([exe, "serve", "status", "--json"])
            data = json.loads(done.stdout or "{}")
        except (OSError, ValueError, subprocess.TimeoutExpired):
            log.info("Couldn't read what Tailscale shares", exc_info=True)
            return False
        targets = (f"127.0.0.1:{port}", f"localhost:{port}")
        return any(
            proxy.rstrip("/").endswith(targets)
            for proxy in _proxies_for_port(data, self.https_port)
        )

    def share(self, port: int, wait: float = SHARE_SECONDS) -> dict:
        """Share the phone page in the tailnet on `self.https_port`. {"ok": True}, or
        {"ok": False, "link": ...} when HTTPS must be allowed for the tailnet first, or
        {"ok": False, "error": ...}."""
        exe = self.exe()
        if exe is None:
            return {"ok": False, "error": "Tailscale isn't installed."}
        args = [exe, "serve", "--bg", f"--https={self.https_port}", f"http://127.0.0.1:{port}"]
        try:
            proc = self._popen(
                args,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=NO_WINDOW,
            )
        except OSError as e:
            log.warning("Couldn't run tailscale serve: %s", e)
            return {"ok": False, "error": NOT_RUNNING}
        lines: queue.Queue = queue.Queue()

        def read() -> None:
            try:
                for line in proc.stdout:
                    lines.put(line)
            finally:
                lines.put(None)

        threading.Thread(target=read, name="abdoh-tailscale", daemon=True).start()
        said: list[str] = []
        deadline = self._clock() + wait
        while True:
            try:
                line = lines.get(timeout=max(0.0, deadline - self._clock()))
            except queue.Empty:
                proc.kill()
                log.warning("tailscale serve took too long: %s", " ".join(said)[-300:])
                return {"ok": False, "error": TOO_SLOW}
            if line is None:
                break
            said.append(line.strip())
            link = _LINK.search(line)
            if link:  # HTTPS isn't allowed yet: it waits for you to allow it there
                proc.kill()
                log.info("Tailscale asks to allow HTTPS for the tailnet first")
                return {"ok": False, "link": link.group(0).rstrip(".,)")}
        code = proc.wait(timeout=5)
        if code == 0:
            log.info("The phone page is shared in your Tailscale network (:%d)", self.https_port)
            return {"ok": True}
        message = next((s for s in reversed(said) if s), "") or NOT_RUNNING
        log.warning("tailscale serve failed (%s): %s", code, message)
        return {"ok": False, "error": f"Tailscale said: {message}"}

    def unshare(self) -> bool:
        """Stop sharing this app's phone page (only `self.https_port`: other ports stay)."""
        exe = self.exe()
        if exe is None:
            return False
        try:
            done = self._run([exe, "serve", f"--https={self.https_port}", "off"])
        except (OSError, subprocess.TimeoutExpired):
            log.info("Couldn't stop sharing the phone page", exc_info=True)
            return False
        return done.returncode == 0

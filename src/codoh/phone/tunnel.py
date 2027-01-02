"""A public address for the phone page, through a Cloudflare quick tunnel (`cloudflared`): for a
phone that can't join your Tailscale network. Anyone with the address reaches the sign-in page;
only a paired phone gets further (abdoh_core/phone: pairing codes, one token per phone). The
address is another one each time, and a phone is paired with one address, so it's paired again.
"""

from __future__ import annotations

import logging
import re
import shutil
import subprocess
import threading

from abdoh_core.proc import NO_WINDOW

log = logging.getLogger(__name__)

SECONDS = 30
PAGE = "https://developers.cloudflare.com/tunnel/downloads/"
NOT_THERE = "cloudflared isn't installed. Get it from Cloudflare, then try again."
NO_ADDRESS = "Cloudflare gave no address. Is the internet there? Try again in a moment."
# api.trycloudflare.com is where it asks for one: in its errors
_URL_RE = re.compile(r"https://(?!api\.)[a-z0-9-]+\.trycloudflare\.com", re.I)


class QuickTunnel:
    def __init__(self, *, which=shutil.which, popen=subprocess.Popen) -> None:
        self._which, self._popen = which, popen
        self._lock = threading.RLock()
        self._starting = threading.Lock()
        self._proc = None
        self._url = ""

    def status(self) -> dict:
        with self._lock:
            on = self._proc is not None and self._proc.poll() is None and bool(self._url)
            return {"installed": bool(self._which("cloudflared")), "running": on,
                    "url": self._url if on else "", "page": PAGE}  # fmt: skip

    def start(self, port: int, *, wait_seconds: float = SECONDS) -> dict:
        """{ok, url}. One that runs already is kept."""
        with self._starting:
            if (now := self.status())["running"]:
                return {"ok": True, **now}
            exe = self._which("cloudflared")
            if not exe:
                return {"ok": False, "error": NOT_THERE, **now}
            self.stop()
            try:
                proc = self._popen(
                    [exe, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{int(port)}"],
                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    encoding="utf-8", errors="replace", creationflags=NO_WINDOW)  # fmt: skip
            except OSError as e:
                return {"ok": False, "error": str(e), **now}
            with self._lock:
                self._proc = proc
            said = threading.Event()
            threading.Thread(target=self._read, args=(proc, said), name="codoh-tunnel",
                             daemon=True).start()  # fmt: skip
            said.wait(wait_seconds)
            now = self.status()
            if not now["running"]:
                self.stop()
                return {"ok": False, "error": NO_ADDRESS, **self.status()}
            return {"ok": True, **now}

    def _read(self, proc, said: threading.Event) -> None:
        """Its output to the end, or it stops when the pipe is full."""
        try:
            for line in proc.stdout:
                found = _URL_RE.search(line)
                with self._lock:
                    if found and not self._url and proc is self._proc:
                        self._url = found.group(0)
                        said.set()
        except (OSError, ValueError):
            log.debug("Codoh: cloudflared's output ended", exc_info=True)
        said.set()

    def stop(self) -> dict:
        with self._lock:
            proc, self._proc, self._url = self._proc, None, ""
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(3)
            except subprocess.TimeoutExpired:
                proc.kill()
            except OSError:
                pass
        return {"ok": True, **self.status()}

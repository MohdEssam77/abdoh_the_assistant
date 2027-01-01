"""Optional zero-config Cloudflare Quick Tunnel (``cloudflared``) & mobile preview port links.

Provides a one-click HTTPS relay alternative to Tailscale for pairing Codoh's Phone PWA from
anywhere without VPN setup, plus helpers listing live dev-server preview URLs for mobile access.
"""

from __future__ import annotations

import logging
import re
import shutil
import subprocess
import threading
import time

from abdoh_core.proc import NO_WINDOW

log = logging.getLogger(__name__)

_URL_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com", re.I)


class QuickTunnel:
    """Manages an optional ``cloudflared tunnel --url`` process lazily on demand."""

    def __init__(self, *, which=shutil.which, popen=subprocess.Popen) -> None:
        self._which = which
        self._popen = popen
        self._lock = threading.RLock()
        self._proc = None
        self._url = ""
        self._error = ""
        self._port = 0

    def status(self) -> dict:
        with self._lock:
            running = self._proc is not None and self._proc.poll() is None
            return {
                "installed": bool(self._which("cloudflared")),
                "running": running,
                "url": self._url if running else "",
                "port": self._port if running else 0,
                "error": self._error,
            }

    def start(self, local_port: int, *, wait_seconds: float = 10.0) -> dict:
        exe = self._which("cloudflared")
        if not exe:
            return {
                "ok": False,
                "error": "cloudflared isn't installed. Install it from developers.cloudflare.com.",
                "status": self.status(),
            }
        self.stop()
        ready = threading.Event()
        with self._lock:
            self._port = int(local_port)
            self._url = ""
            self._error = ""
            try:
                proc = self._popen(
                    [exe, "tunnel", "--url", f"http://127.0.0.1:{self._port}", "--no-autoupdate"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=NO_WINDOW,
                )
            except OSError as exc:
                self._error = str(exc)
                return {"ok": False, "error": str(exc), "status": self.status()}
            self._proc = proc

        def _watch() -> None:
            try:
                assert proc.stdout is not None
                for line in proc.stdout:
                    m = _URL_RE.search(line)
                    if m:
                        with self._lock:
                            self._url = m.group(0)
                        ready.set()
            except Exception:
                log.debug("cloudflared reader stopped", exc_info=True)
            finally:
                ready.set()

        threading.Thread(target=_watch, name="codoh-tunnel", daemon=True).start()
        ready.wait(timeout=max(0.1, float(wait_seconds)))
        st = self.status()
        if not st["url"]:
            return {
                "ok": False,
                "error": "Tunnel started, waiting for public URL (check network).",
                "status": st,
            }
        return {"ok": True, "url": st["url"], "status": st}

    def stop(self) -> dict:
        with self._lock:
            proc = self._proc
            self._proc = None
            self._url = ""
            self._port = 0
        if proc is not None:
            try:
                proc.terminate()
                deadline = time.monotonic() + 2.0
                while proc.poll() is None and time.monotonic() < deadline:
                    time.sleep(0.05)
                if proc.poll() is None:
                    proc.kill()
            except OSError:
                pass
        return {"ok": True, "status": self.status()}


def active_previews(manager) -> list[dict]:
    """Collect running dev-server preview URLs across open Codoh terminals for mobile forwarding."""
    found: list[dict] = []
    seen: set[str] = set()
    terms = getattr(manager, "terminals", None)
    sessions = getattr(terms, "_sessions", {}) if terms is not None else {}
    for chat_id, tabs in list(sessions.items()):
        for tab in list(tabs.values()):
            addr = str(getattr(tab, "address", "") or "").strip()
            if addr and addr not in seen:
                seen.add(addr)
                found.append(
                    {
                        "chat_id": chat_id,
                        "name": str(getattr(tab, "name", "") or "dev"),
                        "url": addr,
                        "running": bool(getattr(tab, "running", False)),
                    }
                )
    return found

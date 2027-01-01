"""Headless server mode (``codoh serve``) — zero GUI, zero pywebview, zero audio imports.

Runs Codoh's full coding engine, Phone/Web HTTP server, and authenticated ``/mcp`` JSON-RPC
endpoint cleanly on a Linux VPS, Mac Mini, or background Windows server.
"""

from __future__ import annotations

import logging
import signal
import threading

from codoh.config import CodohConfig
from codoh.engine.manager import CodohManager
from codoh.ipc_server import CodohIpcServer
from codoh.phone.hub import CodohPhoneHub
from codoh.phone.server import CodohPhoneServer

log = logging.getLogger(__name__)


class HeadlessServer:
    """Lifecycle wrapper for running Codoh completely headlessly."""

    def __init__(
        self,
        cfg: CodohConfig,
        *,
        host: str = "127.0.0.1",
        port: int | None = None,
    ) -> None:
        self.cfg = cfg
        self.host = str(host or "127.0.0.1")
        if port is not None:
            self.cfg.phone_port = int(port)
        self.manager = CodohManager(self.cfg)
        self.hub = CodohPhoneHub()
        self.phone = CodohPhoneServer(self.cfg, self.manager, self.hub)
        self.ipc = CodohIpcServer(self.cfg, self.manager)
        self._stop = threading.Event()
        self._running = False

    @property
    def running(self) -> bool:
        return self._running

    def start(self) -> dict:
        if self._running:
            return self.status()
        ipc_rec = self.ipc.start()
        self.phone.start()
        self._running = True
        log.info(
            "Codoh headless server listening (phone=http://%s:%d, mcp=http://127.0.0.1:%d/mcp)",
            self.host,
            self.cfg.phone_port,
            ipc_rec.port if ipc_rec else 0,
        )
        return self.status()

    def status(self) -> dict:
        return {
            "ok": True,
            "running": self._running,
            "host": self.host,
            "phone_port": int(self.cfg.phone_port),
            "ipc_port": int(self.ipc.port),
            "mcp_url": f"http://127.0.0.1:{self.ipc.port}/mcp" if self.ipc.port else "",
        }

    def stop(self) -> None:
        self._stop.set()
        self._running = False
        try:
            self.phone.stop()
        except Exception:
            pass
        try:
            self.ipc.stop()
        except Exception:
            pass
        self.manager.close_all()

    def serve_forever(self) -> int:
        self.start()
        for sig in (getattr(signal, "SIGINT", None), getattr(signal, "SIGTERM", None)):
            if sig is not None:
                try:
                    signal.signal(sig, lambda *_: self._stop.set())
                except ValueError:
                    pass
        try:
            while not self._stop.wait(timeout=0.5):
                pass
        finally:
            self.stop()
        return 0

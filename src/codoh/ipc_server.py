"""Codoh's authenticated localhost IPC server for Abdoh queries, voice actions, and focus.

Exposes:
- ``GET /ipc/ping`` -> ``{ok, app, version, running, waiting}``
- ``GET /ipc/brief`` -> ``{ok, brief}``
- ``GET /ipc/report?request=...`` -> ``{ok, report}``
- ``POST /ipc/act`` (``{"arg": str, "by_phone": bool}``) -> ``{ok, said, chat, show}``
- ``POST /ipc/open`` (``{"chat": str}``) -> ``{ok, chat}``
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

from abdoh_core.ipc import LocalBridgeServer
from codoh import __version__
from codoh.engine.mcp import CodohMcpServer
from codoh.engine.report import report as build_report
from codoh.engine.voice import act as run_voice_act

log = logging.getLogger(__name__)


class CodohIpcServer:
    """Localhost IPC bridge server hosted by standalone Codoh."""

    def __init__(
        self,
        cfg,
        manager,
        bus=None,
        *,
        directory: Path | None = None,
        act_fn: Callable | None = None,
        report_fn: Callable | None = None,
    ) -> None:
        self.cfg = cfg
        self.manager = manager
        self.bus = bus
        self.directory = Path(directory) if directory is not None else None
        self._act = act_fn or run_voice_act
        self._report = report_fn or build_report
        self._mcp = CodohMcpServer(manager)
        self._running = False
        self._server = LocalBridgeServer(
            "codoh",
            __version__,
            {
                ("GET", "/ipc/ping"): self._handle_ping,
                ("GET", "/ipc/brief"): self._handle_brief,
                ("GET", "/ipc/report"): self._handle_report,
                ("POST", "/ipc/act"): self._handle_act,
                ("POST", "/ipc/open"): self._handle_open,
                ("POST", "/mcp"): self._handle_mcp,
                ("POST", "/hooks/trigger"): self._handle_hook_trigger,
            },
            directory=self.directory,
        )

    @property
    def running(self) -> bool:
        return self._running

    @property
    def port(self) -> int:
        return int(self._server.port)

    def start(self):
        if self._running:
            return self._server.record
        record = self._server.start()
        self._running = True
        return record

    def stop(self) -> None:
        if not self._running and self._server.record is None:
            return
        self._running = False
        self._server.stop()

    def _chat_counts(self) -> tuple[int, int]:
        try:
            return self.manager.activity()
        except Exception:
            log.debug("Couldn't read Codoh chat counts for IPC ping", exc_info=True)
            return (0, 0)

    def _focus_window(self, chat: str = "") -> None:
        if self.bus is None:
            return
        self.bus.emit("show")
        if chat:
            self.bus.emit("codoh_open", str(chat))

    def _handle_ping(self) -> dict:
        running, waiting = self._chat_counts()
        return {
            "ok": True,
            "app": "codoh",
            "version": __version__,
            "running": running,
            "waiting": waiting,
        }

    def _handle_brief(self) -> dict:
        try:
            if hasattr(self.manager, "brief_for_abdoh"):
                text = self.manager.brief_for_abdoh()
            elif hasattr(self.manager, "brief"):
                text = self.manager.brief()
            else:
                text = ""
        except Exception:
            log.debug("Couldn't build Codoh brief for IPC", exc_info=True)
            text = ""
        return {"ok": True, "brief": str(text or "")}

    def _handle_report(self, params: dict) -> dict:
        request = str((params or {}).get("request") or "")
        text = self._report(self.manager, request)
        return {"ok": True, "report": str(text or "")}

    def _handle_act(self, payload: dict) -> dict:
        arg = str((payload or {}).get("arg") or "")
        by_phone = bool((payload or {}).get("by_phone", False))
        result = self._act(self.manager, arg, by_phone=by_phone)
        chat = str(getattr(result, "chat", "") or "")
        show = bool(getattr(result, "show", False))
        said = str(getattr(result, "said", "") or "")
        if show:
            self._focus_window(chat)
        return {"ok": True, "said": said, "chat": chat, "show": show}

    def _handle_open(self, payload: dict) -> dict:
        chat = str((payload or {}).get("chat") or "")
        self._focus_window(chat)
        return {"ok": True, "chat": chat}

    def _handle_mcp(self, payload: dict) -> dict | tuple[int, dict]:
        said = self._mcp.handle(payload)
        return (202, {}) if said is None else said  # a notification gets no answer

    def _handle_hook_trigger(self, payload: dict) -> dict:
        from codoh.engine import bots

        sig = str((payload or {}).get("_signature") or "")
        body = {k: v for k, v in (payload or {}).items() if k != "_signature"}
        return bots.handle_webhook_trigger(self.cfg.app_dir, self.manager, body, signature=sig)

    def __enter__(self) -> CodohIpcServer:
        self.start()
        return self

    def __exit__(self, *exc) -> None:
        self.stop()

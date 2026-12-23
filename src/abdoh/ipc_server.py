"""Abdoh's authenticated localhost IPC server for sibling speech handoff and mic-busy leases.

Exposes:
- ``GET /ipc/ping`` -> ``{ok, app, version, listening, paused, mic_leased, talking}``;
  ``talking``: Abdoh is talking or hearing you now, so Codoh waits before it speaks
- ``POST /ipc/speak`` (``{"text": str, "source": str}``) -> queues ``daemon.say_later(text)``;
  Codoh's notices are refused: Codoh says them itself (story 301)
- ``POST /ipc/mic`` (``{"busy": bool, "owner": str}``) -> tracks active mic leases with a
  180 s safety TTL and pauses/resumes wake-word listening without altering manual ``daemon.paused``
- ``POST /ipc/hold`` (``{"busy": bool}``) -> Codoh is saying a notice: the other apps pause or go
  quieter for it as for Abdoh's own words (``daemon.hold_others``), at most 90 s
- ``POST /ipc/speech`` (``{"kind": {...}, "warm": bool}``) -> ``{ok}``: is Abdoh's speech model
  loaded, and the one Codoh would load for itself?
- ``POST /ipc/hear`` (``{"kind": {...}, "audio": base64}``) -> ``{ok, text}``: Abdoh's speech model
  hears a recording for Codoh, so there's one copy of it in memory (codoh/abdohs_ears.py)
"""

from __future__ import annotations

import base64
import logging
import threading
import time
from pathlib import Path

from abdoh import __version__
from abdoh_core.ipc import LocalBridgeServer

log = logging.getLogger(__name__)

MIC_LEASE_TTL = 180.0
MAX_RECORDING = 16 * 1024 * 1024  # what /ipc/hear takes: over 6 minutes of sound as base64
HOLD_TTL = 90.0  # a notice is one sentence: a Codoh that never says it's done can't keep the music


class AbdohIpcServer:
    """Localhost IPC bridge server hosted by Abdoh."""

    def __init__(
        self,
        daemon,
        directory: Path | None = None,
        *,
        lease_ttl: float = MIC_LEASE_TTL,
        clock=time.monotonic,
    ) -> None:
        self.daemon = daemon
        self.directory = Path(directory) if directory is not None else None
        self.lease_ttl = max(0.05, float(lease_ttl))
        self._clock = clock
        self._lease_lock = threading.Lock()
        self._leases: dict[str, float] = {}
        self._timer: threading.Timer | None = None
        self.hold_ttl = HOLD_TTL
        self._hold_timer: threading.Timer | None = None
        self._running = False
        self._server = LocalBridgeServer(
            "abdoh",
            __version__,
            {
                ("GET", "/ipc/ping"): self._handle_ping,
                ("POST", "/ipc/speak"): self._handle_speak,
                ("POST", "/ipc/mic"): self._handle_mic,
                ("POST", "/ipc/hold"): self._handle_hold,
                ("POST", "/ipc/speech"): self._handle_speech,
                ("POST", "/ipc/hear"): self._handle_hear,
            },
            directory=self.directory,
            limits={"/ipc/hear": MAX_RECORDING},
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
        with self._lease_lock:
            self._cancel_timer_locked()
            self._leases.clear()
            self._end_hold_timer_locked()
        self._apply_mic_lease(False)
        if not self._running and self._server.record is None:
            return
        self._running = False
        self._server.stop()

    def _cancel_timer_locked(self) -> None:
        timer, self._timer = self._timer, None
        if timer is not None:
            timer.cancel()

    def _schedule_timer_locked(self) -> None:
        self._cancel_timer_locked()
        if not self._leases:
            return
        soonest = min(self._leases.values())
        delay = max(0.01, soonest - self._clock())
        timer = threading.Timer(delay, self.prune_leases)
        timer.name = "abdoh-ipc-mic-ttl"
        timer.daemon = True
        self._timer = timer
        timer.start()

    def _apply_mic_lease(self, busy: bool) -> None:
        setter = getattr(self.daemon, "set_mic_lease", None)
        if callable(setter):
            try:
                setter(bool(busy))
            except Exception:
                log.debug("Couldn't update daemon mic lease", exc_info=True)

    def prune_leases(self) -> bool:
        """Drop expired mic leases and sync daemon's wake-word pause flag. Returns True if busy."""
        now = self._clock()
        with self._lease_lock:
            expired = [owner for owner, exp in self._leases.items() if exp <= now]
            for owner in expired:
                self._leases.pop(owner, None)
                log.info("Expired stale mic lease for %s", owner)
            busy = bool(self._leases)
            self._schedule_timer_locked()
        self._apply_mic_lease(busy)
        return busy

    def _handle_ping(self) -> dict:
        self.prune_leases()
        paused = bool(getattr(self.daemon, "paused", False))
        leased = bool(getattr(self.daemon, "mic_leased", False))
        return {
            "ok": True,
            "app": "abdoh",
            "version": __version__,
            "listening": (not paused) and (not leased),
            "paused": paused,
            "mic_leased": leased,
            "talking": self._asked("talking"),
            "with_you": self._asked("with_you"),
        }

    def _asked(self, what: str) -> bool:
        try:
            return bool(getattr(self.daemon, what)())
        except Exception:
            return False

    def _handle_speak(self, payload: dict) -> dict:
        text = str((payload or {}).get("text") or "").strip()
        source = str((payload or {}).get("source") or "").strip().lower()
        if not text:
            return {"ok": True, "spoken": False, "reason": "empty"}
        if source == "codoh":  # an older Codoh: it falls back to its own voice
            return {"ok": False, "spoken": False, "why": "codoh speaks for itself"}
        self.daemon.say_later(text)
        return {"ok": True, "spoken": True}

    def _handle_mic(self, payload: dict) -> dict:
        busy = bool((payload or {}).get("busy", False))
        owner = str((payload or {}).get("owner") or "sibling").strip() or "sibling"
        now = self._clock()
        with self._lease_lock:
            for k in [k for k, exp in self._leases.items() if exp <= now]:
                self._leases.pop(k, None)
            if busy:
                self._leases[owner] = now + self.lease_ttl
            else:
                self._leases.pop(owner, None)
            active = bool(self._leases)
            owners = sorted(self._leases)
            self._schedule_timer_locked()
        self._apply_mic_lease(active)
        return {"ok": True, "busy": active, "owners": owners}

    def _end_hold_timer_locked(self) -> None:
        timer, self._hold_timer = self._hold_timer, None
        if timer is not None:
            timer.cancel()

    def _apply_hold(self, busy: bool) -> None:
        holder = getattr(self.daemon, "hold_others", None)
        if callable(holder):
            try:
                holder(bool(busy))
            except Exception:
                log.debug("Couldn't hold the other apps for Codoh", exc_info=True)

    def _handle_hold(self, payload: dict) -> dict:
        busy = bool((payload or {}).get("busy", False))
        with self._lease_lock:
            self._end_hold_timer_locked()
            if busy:
                timer = threading.Timer(self.hold_ttl, self._apply_hold, args=(False,))
                timer.name = "abdoh-ipc-hold-ttl"
                timer.daemon = True
                self._hold_timer = timer
                timer.start()
        self._apply_hold(busy)
        return {"ok": True, "busy": busy}

    def _model_for(self, payload: dict):
        """Abdoh's speech model, if it's loaded and hears what Codoh's own would."""
        model, wanted = getattr(self.daemon, "transcriber", None), (payload or {}).get("kind")
        if not isinstance(wanted, dict) or not hasattr(model, "does_for"):
            return None
        return model if model.does_for(wanted) else None

    def _handle_speech(self, payload: dict) -> dict:
        model = self._model_for(payload)
        if model is not None and payload.get("warm"):  # you're about to talk
            threading.Thread(target=model.keep_warm, name="abdoh-warm", daemon=True).start()
        return {"ok": model is not None}

    def _handle_hear(self, payload: dict) -> dict:
        model = self._model_for(payload)
        if model is None:  # another one was chosen meanwhile
            return {"ok": False, "error": "Abdoh has no speech model like that loaded."}
        audio = base64.b64decode(str(payload.get("audio") or ""), validate=True)
        return {"ok": True, "text": model.transcribe(audio)}

    def __enter__(self) -> AbdohIpcServer:
        self.start()
        return self

    def __exit__(self, *exc) -> None:
        self.stop()

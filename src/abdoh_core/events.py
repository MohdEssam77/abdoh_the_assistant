"""Thread-safe message passing between background daemon threads and the UI / phone hub."""

import logging
import queue
import threading
from collections.abc import Callable
from typing import Any

log = logging.getLogger(__name__)

Message = tuple[str, Any]
LISTENERS_ONLY = "phone_"  # events for listeners (e.g. phone hub) alone


class Bus:
    def __init__(self, ui_attached: bool = True):
        # Without a UI nobody drains to_ui, so events are dropped instead of piling up.
        self.ui_attached = ui_attached
        self.to_ui: queue.Queue[Message] = queue.Queue()
        self.to_daemon: queue.Queue[Message] = queue.Queue()
        self._listeners: list[Callable[[str, Any], None]] = []
        self._lock = threading.Lock()
        self._news = threading.Event()  # something was emitted or requested: see wait()

    def emit(self, kind: str, value: Any = None) -> None:
        """Daemon side: send an event to the UI (and to the listeners)."""
        if self.ui_attached and not kind.startswith(LISTENERS_ONLY):
            self.to_ui.put((kind, value))
            self._news.set()
        with self._lock:
            listeners = list(self._listeners)
        for listener in listeners:
            try:
                listener(kind, value)
            except Exception:
                log.exception("A listener couldn't take the event %r", kind)

    def listen(self, listener: Callable[[str, Any], None]) -> None:
        """Get every event from now on (called on the emitting thread: be quick)."""
        with self._lock:
            self._listeners.append(listener)

    def unlisten(self, listener: Callable[[str, Any], None]) -> None:
        with self._lock:
            if listener in self._listeners:
                self._listeners.remove(listener)

    def request(self, kind: str, value: Any = None) -> None:
        """UI side: ask the daemon to do something."""
        self.to_daemon.put((kind, value))
        self._news.set()

    def next_request(self, timeout: float) -> Message | None:
        try:
            return self.to_daemon.get(timeout=timeout)
        except queue.Empty:
            return None

    def wait(self, seconds: float) -> None:
        """UI side: until something is emitted or requested, `seconds` at most."""
        self._news.wait(seconds)
        self._news.clear()

    def wake(self) -> None:
        """End a wait() now."""
        self._news.set()

    def pending_events(self) -> list[Message]:
        events = []
        while True:
            try:
                events.append(self.to_ui.get_nowait())
            except queue.Empty:
                return events

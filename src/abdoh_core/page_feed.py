"""What a window's page still has to hear.

The page asks with a call that waits here until there is something: an event is on the page at
once, and a quiet app costs nothing (it used to ask several times a second, all day)."""

import threading

WAIT_MAX = 25.0  # seconds a call may wait; the page asks again then


class PageFeed:
    def __init__(self) -> None:
        self._lock = threading.Condition()
        self._pending: list[tuple[str, object]] = []
        self._turn = 0  # the latest call that waits: one from before ends
        self.closed = False  # the window is closing

    def _look(self) -> None:
        """Called with the lock held, before and after waiting: what only time changes."""

    def _push(self, kind: str, value=None) -> None:
        """One more for the page (called with the lock held)."""
        self._pending.append((kind, value))
        self._lock.notify_all()

    def drain(self) -> list[tuple[str, object]]:
        """What came since the last time, without waiting."""
        with self._lock:
            self._look()
            pending, self._pending = self._pending, []
            return pending

    def wait(self, seconds: float) -> list[tuple[str, object]] | None:
        """What came since the last time; when there's nothing it waits for it, `seconds` at
        most. None: the page that asked is gone (it was loaded again and the new one asks now,
        or the window closes), so there's nobody to answer."""
        with self._lock:
            self._turn += 1
            mine = self._turn
            self._lock.notify_all()
            self._look()
            self._lock.wait_for(
                lambda: self._pending or self.closed or self._turn != mine,
                min(max(float(seconds or 0), 0.0), WAIT_MAX),
            )
            if self.closed or self._turn != mine:
                return None
            return self.drain()

    def close(self) -> None:
        """The window closes: every call that waits ends."""
        with self._lock:
            self.closed = True
            self._lock.notify_all()

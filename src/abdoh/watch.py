"""Watching the user's screen while they do something (ACTION watch).

Claude starts a watch ("tell me if I'm doing this right") with a goal. Every few seconds the
daemon asks `look()` for a picture of the screen in use; it gives one only when the screen
changed since the last picture it gave (a small grey thumbnail is compared), so a still screen
costs nothing. Claude sees each picture with the goal and what Abdoh said so far, and speaks up
only when something's wrong, or also with suggestions when the user wants them (`suggest`:
Claude picks it from the request, and the user changes it by talking). The watch ends when the
user says so, when Claude says the task is done, or after `minutes` without a word from the user.
"""

import logging
import threading
import time
from collections.abc import Callable

log = logging.getLogger(__name__)

THUMB = (64, 36)  # the size screens are compared at
CHANGE = 1.5  # the mean difference (0-255) between thumbnails that counts as a change
# Live (story 269): the screen is checked about LIVE_POLL times a second, and a picture goes to
# the AI once a change has been still for SETTLE seconds: what you did, finished (a page done
# loading, a menu open), within about half a second.
LIVE_POLL = 0.15
SETTLE = 0.4
# ... but only while you're doing something: a check costs about 20 ms (Windows copies the
# screen out of its compositor), so with no mouse or key for ACTIVE seconds, once a second.
ACTIVE = 3.0
RESTING_POLL = 1.0
CELL = 12  # a sketch cell differing by this much (0-255) changed
NOTES = 6  # what Abdoh said during the watch, kept for Claude (the latest)
# Nothing changed for this long: send a picture anyway (the user may be stuck).
STILL_SECONDS = 45.0


def parse(arg: str) -> tuple[str, bool | None]:
    """ACTION watch's argument: "<goal> | suggestions" is (goal, True), "<goal> | mistakes" is
    (goal, False), and a goal alone is (goal, None): the kind isn't said."""
    goal, _, kind = (arg or "").partition("|")
    kind = kind.strip().lower()
    if not kind:
        return goal.strip(), None
    return goal.strip(), "suggest" in kind and not kind.startswith(("no ", "mistake"))


class Watch:
    """One watch at a time: its goal, what Abdoh said, and the last picture sent."""

    def __init__(
        self,
        grab: Callable | None = None,
        window: Callable | None = None,
        clock: Callable[[], float] = time.monotonic,
        sketch: Callable | None = None,
    ):
        from abdoh.claude.screen import front_window
        from abdoh.claude.screen import grab as grab_screen
        from abdoh.claude.screen import sketch as sketch_screen

        self._grab = grab or grab_screen
        # live checks use Windows' own tiny sketch of the screen (the real screen only)
        real = grab is None or grab is grab_screen
        self._sketch = sketch if sketch is not None else (sketch_screen if real else None)
        self._window = window or front_window
        self._clock = clock
        self._lock = threading.Lock()
        self.goal = ""
        self.suggest = False  # also speak up with suggestions, not only about mistakes
        self.notes: list[str] = []
        self.started = 0.0
        self.last_word = 0.0  # when the user last said something (or the watch started)
        self._thumb = None  # the last picture sent, small and grey
        self._sent_at = 0.0
        self._recent = None  # the last sketch checked (live: still moving?)
        self._steady_since = 0.0
        self.changed: tuple[int, int, int, int] | None = None  # in the last picture sent
        self._clicked = ""  # story 270: they clicked a mark ("Save"), not told to the AI yet
        self.generation = 0  # counts watches, so an old loop knows it's over

    @property
    def active(self) -> bool:
        return bool(self.goal)

    def start(self, goal: str, suggest: bool = False) -> None:
        with self._lock:
            self.goal = (goal or "").strip() or "what the user is doing"
            self.suggest = bool(suggest)
            self.notes = []
            self.started = self.last_word = self._clock()
            self._thumb = None
            self._sent_at = 0.0
            self._recent = None
            self.changed = None
            self._clicked = ""
            self.generation += 1
        log.info("Watching the screen%s: %s", " with suggestions" if suggest else "", self.goal)

    def change(self, goal: str = "", suggest: bool | None = None) -> None:
        """The same watch goes on, with a new goal or kind ("stop suggesting for now"): what was
        said and the time are kept."""
        with self._lock:
            if not self.goal:
                return
            self.goal = (goal or "").strip() or self.goal
            if suggest is not None:
                self.suggest = suggest
        log.info("Still watching%s: %s", " with suggestions" if self.suggest else "", self.goal)

    def stop(self) -> bool:
        """End the watch. False if none was on."""
        with self._lock:
            if not self.goal:
                return False
            self.goal = ""
            self.suggest = False
            self._thumb = None
            self.generation += 1
        log.info("Stopped watching the screen")
        return True

    def heard_user(self) -> None:
        self.last_word = self._clock()

    def note(self, said: str) -> None:
        """Something Abdoh said during the watch (Claude is reminded, so it doesn't repeat)."""
        if said:
            self.notes = [*self.notes, said][-NOTES:]

    def clicked(self, label: str) -> None:
        """They clicked where Abdoh marked (story 270): the next picture goes to the AI even if
        nothing seems to have changed, saying so, so it shows the next step."""
        with self._lock:
            if self.goal:
                self._clicked = (label or "").strip() or "it"

    def take_clicked(self) -> str:
        """What they clicked since the last picture ("" if nothing), once."""
        with self._lock:
            label, self._clicked = self._clicked, ""
        return label

    def quiet_for(self) -> float:
        return self._clock() - self.last_word

    def minutes(self) -> str:
        """How long it's been on, in words: "a minute", "4 minutes"."""
        whole = int((self._clock() - self.started) // 60)
        if whole < 1:
            return "less than a minute"
        return "a minute" if whole == 1 else f"{whole} minutes"

    def look(self, settle: float = 0.0):
        """(picture, window) when the screen changed since the last picture (or it's been still
        for a while), else None. `settle` (live): only once the change has been still that long,
        so the AI sees what you did, finished. Raises ScreenCaptureError if the screen can't be
        captured. `changed` is then where it changed, in the picture's pixels."""
        from abdoh.claude.screen import is_all_black, picture

        window = self._window()
        thumb = self._sketch(window) if settle > 0 and self._sketch is not None else None
        image = None
        if thumb is None:
            image = self._grab("active", window)
            if is_all_black(image):
                return None  # locked, or a protected window
            thumb = _thumbnail(image)
        elif float(thumb.max()) < 10:
            return None
        now = self._clock()
        with self._lock:
            if not self.goal:
                return None
            if settle > 0:
                if self._recent is None or difference(self._recent, thumb) >= CHANGE:
                    self._recent, self._steady_since = thumb, now  # still moving
                    if self._thumb is not None:
                        return None
                elif now - self._steady_since < settle and self._thumb is not None:
                    return None
            still = now - self._sent_at < STILL_SECONDS
            same = self._thumb is not None and difference(self._thumb, thumb) < CHANGE
            if same and still and not self._clicked:
                return None
            before, self._thumb, self._sent_at = self._thumb, thumb, now
        if image is None:
            image = self._grab("active", window)
            if is_all_black(image):
                return None
        data = picture(image)
        self.changed = _changed(before, thumb, image.size)
        return data, window


def wait_still(
    timeout: float = 2.5,
    sketch: Callable | None = None,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    settle: float = SETTLE,
    poll: float = LIVE_POLL,
    stop: threading.Event | None = None,
) -> bool:
    """Wait (at most `timeout` s) until the screen has been still for `settle` seconds: after a
    click, what it opened is drawn by the time the picture is taken (story 270). False if it
    never settled, the screen can't be sketched, or `stop` was set."""
    if sketch is None:
        from abdoh.claude.screen import front_window
        from abdoh.claude.screen import sketch as sketch_screen

        def sketch():
            return sketch_screen(front_window())

    end = clock() + timeout
    if stop is not None and stop.is_set():
        return False
    recent = sketch()
    if recent is None:
        return False
    since = clock()
    while clock() < end:
        if stop is not None and stop.is_set():
            return False
        sleep(poll)
        thumb = sketch()
        if thumb is None:
            return False
        now = clock()
        if difference(recent, thumb) >= CHANGE:
            recent, since = thumb, now
        elif now - since >= settle:
            return True
    return False


def _thumbnail(image):
    import numpy as np

    step = max(1, image.width // (THUMB[0] * 4))
    small = (image.reduce(step) if step > 1 else image).convert("L").resize(THUMB)
    return np.asarray(small, dtype=np.float32)


def _changed(before, after, size) -> tuple[int, int, int, int] | None:
    """Where two sketches differ, as a box in the picture's pixels (the picture is `size`
    shrunk to the AI's size), or None (the first picture, or a change everywhere)."""
    import numpy as np

    from abdoh.claude.screen import MAX_SIDE

    if before is None:
        return None
    cells = np.argwhere(np.abs(before - after) > CELL)
    if not len(cells) or len(cells) > 0.6 * after.size:
        return None
    (y0, x0), (y1, x1) = cells.min(axis=0), cells.max(axis=0) + 1
    scale = min(1.0, MAX_SIDE / max(size))
    w, h = size[0] * scale, size[1] * scale
    return (round(x0 * w / THUMB[0]), round(y0 * h / THUMB[1]),
            round(x1 * w / THUMB[0]), round(y1 * h / THUMB[1]))  # fmt: skip


def difference(a, b) -> float:
    """The mean difference of two thumbnails, 0 (the same) to 255."""
    import numpy as np

    return float(np.abs(a - b).mean())

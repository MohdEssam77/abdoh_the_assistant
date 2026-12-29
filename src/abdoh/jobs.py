"""Work that goes on in the background while Abdoh listens (ABDOH_EPIC_14.md, story 187).

On 2026-12-07 the owner asked for an analysis of what fills the SSD: Claude Code ran PowerShell
for two minutes, the reply hit its time limit, and Abdoh said "Claude took too long". Now a
reply that takes long becomes a **job**: Claude asks for it up front (`ACTION background: <the
work>`), or Abdoh moves a reply there when it has worked for a while with nothing new to say.
Abdoh goes back to listening (its AI starts a fresh conversation for new questions), and when the
job ends it says what came of it, puts it in the chat, and tells the phone.

`Jobs` is only the list: what's running, its latest step, stopping, and what the window and the
AI are told. `Daemon` runs them (daemon.py `_detach`, `_finish_in_background`).
"""

import logging
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field

log = logging.getLogger(__name__)

KEEP_DONE_SECONDS = 60.0  # a finished job stays in the list this long, then leaves by itself
TITLE_CHARS = 80


@dataclass
class Job:
    id: str
    title: str
    started: float  # time.time()
    phone: str = ""  # asked from this phone: it hears the result too
    status: str = "running"  # running, done, failed, stopped
    step: str = ""  # the latest thing it did ("Running a command")
    ended: float = 0.0
    stops: list[Callable[[], None]] = field(default_factory=list)
    handed: int = 0  # how often a site needed the user in between (daemon._hand_over)
    board: dict = field(default_factory=dict)  # what it put on the board: card -> text

    def view(self, now: float) -> dict:
        end = self.ended or now
        return {"id": self.id, "title": self.title, "status": self.status, "step": self.step,
                "seconds": round(end - self.started), "phone": self.phone}  # fmt: skip


def short_title(text: str) -> str:
    text = " ".join(str(text or "").split()).strip(" .")
    if len(text) <= TITLE_CHARS:
        return text or "your request"
    return text[: TITLE_CHARS - 1].rsplit(" ", 1)[0] + "…"


def minutes_text(seconds: float) -> str:
    minutes = round(seconds / 60)
    if minutes < 1:
        return "less than a minute"
    return f"{minutes} minute{'s' * (minutes != 1)}"


class Jobs:
    """`on_change(items)`: the list changed (the window shows it)."""

    MAX_RUNNING = 5

    def __init__(self, on_change: Callable[[list[dict]], None] = lambda items: None,
                 clock: Callable[[], float] = time.time,
                 later: Callable[[float, Callable[[], None]], None] | None = None):  # fmt: skip
        self._on_change = on_change
        self._clock = clock
        self._later = later or _in_a_while  # (seconds, do this)
        self._lock = threading.Lock()
        self._jobs: list[Job] = []

    def add(self, title: str, phone: str = "", stops: list[Callable[[], None]] = ()) -> Job:
        job = Job(secrets.token_hex(4), short_title(title), self._clock(), phone, stops=[*stops])
        with self._lock:
            self._jobs.append(job)
        log.info("Working in the background on: %s", job.title)
        self._changed()
        return job

    def step(self, job: Job, text: str) -> None:
        if job.status == "running" and text and text != job.step:
            job.step = str(text)[:120]
            self._changed()

    def finish(self, job: Job, status: str = "done") -> None:
        if job.status != "running":
            return
        job.status, job.ended = status, self._clock()
        log.info("Background work %s after %s: %s", status, minutes_text(job.ended - job.started),
                 job.title)  # fmt: skip
        self._changed()
        # Nobody has to press ×: the list is told again once this one is old enough to leave it.
        self._later(KEEP_DONE_SECONDS, lambda: self.remove(job.id))

    def running(self) -> list[Job]:
        with self._lock:
            return [j for j in self._jobs if j.status == "running"]

    def too_many(self) -> bool:
        return len(self.running()) >= self.MAX_RUNNING

    def find(self, words: str) -> list[Job]:
        """The running jobs `words` names: "all", a job's id, or words of its title (none: the
        latest)."""
        words = " ".join(str(words or "").lower().split())
        running = self.running()
        if words in ("", "it", "that", "this", "the job", "the work"):
            return running[-1:]
        if words in ("all", "everything", "all of them"):
            return running
        by_id = [j for j in running if j.id == words]
        if by_id:
            return by_id
        wanted = set(words.split()) - {"the", "a", "my", "of", "on", "for", "stop", "analysis"}
        scored = [(len(wanted & set(j.title.lower().split())), j) for j in running]
        best = max((s for s, _ in scored), default=0)
        if best == 0:
            return running[-1:] if len(running) == 1 else []
        return [j for s, j in scored if s == best][-1:]

    def stop(self, words: str) -> list[Job]:
        """Stop the jobs `words` names (see find). Returns them."""
        found = self.find(words)
        for job in found:
            for stop in job.stops:
                try:
                    stop()
                except Exception:
                    log.exception("Couldn't stop background work")
            self.finish(job, "stopped")
        return found

    def remove(self, job_id: str) -> bool:
        """Work that ended (done, failed or stopped) leaves the list: the window's ×, or its
        time is up.
        Running work isn't removed: it's stopped first."""
        with self._lock:
            kept = [j for j in self._jobs if j.id != job_id or j.status == "running"]
            removed = len(kept) != len(self._jobs)
            self._jobs = kept
        if removed:
            self._changed()
        return removed

    def items(self) -> list[dict]:
        """For the window: running jobs, and those that ended in the last minute."""
        now = self._clock()
        with self._lock:
            self._jobs = [j for j in self._jobs if j.status == "running"
                          or now - j.ended < KEEP_DONE_SECONDS]  # fmt: skip
            return [j.view(now) for j in self._jobs]

    def note(self) -> str:
        """For the AI's state line: what's going on in the background, or ""."""
        now = self._clock()
        running = self.running()
        if not running:
            return ""
        parts = []
        for job in running:
            step = f", now: {job.step.lower()}" if job.step else ""
            parts.append(f"{job.title} ({minutes_text(now - job.started)}{step})")
        return "working in the background on " + "; ".join(parts)

    def _changed(self) -> None:
        try:
            self._on_change(self.items())
        except Exception:
            log.exception("Couldn't show the background work")


def _in_a_while(seconds: float, do: Callable[[], None]) -> None:
    timer = threading.Timer(seconds, do)
    timer.name, timer.daemon = "abdoh-job-leaves", True
    timer.start()


# ----- reading a reply in a thread of its own -----

NOTHING = object()  # nothing new yet
END = object()  # the reply ended


class Pump:
    """Reads a reply's sentences (a generator) in a thread of its own, one each time `ask()`
    is called, so the thread that speaks can wait with a time limit and stop waiting (the reply
    then goes on in the background). Only one sentence is read ahead: Claude's actions run in
    the same order with the speaking as before. The generator is closed in its own thread."""

    def __init__(self, sentences, name: str = "abdoh-reply", local=None, over=None):
        import queue

        self._over = over  # called when nothing more is read (here or in the background)

        self._source = sentences  # closed at the end (a generator stops Claude then)
        self._sentences = iter(sentences)
        self._want: queue.Queue = queue.Queue()
        self._got: queue.Queue = queue.Queue()
        self._back: list = []  # read already, but not used: get() gives it again
        self._local = local  # a threading.local whose `job` is set when it's a job's
        self.job: Job | None = None
        self._thread = threading.Thread(target=self._run, name=name, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        try:
            while True:
                if self._want.get() == "close":
                    return
                if self._local is not None:
                    self._local.job = self.job
                try:
                    item = next(self._sentences)
                except StopIteration:
                    self._got.put(END)
                    return
                except BaseException as e:  # noqa: BLE001 - passed on to the speaking thread
                    self._got.put(e)
                    return
                self._got.put(item)
        finally:
            close = getattr(self._source, "close", None)
            if close is not None:
                try:
                    close()  # stops Claude if nobody wants the rest
                except Exception:
                    log.debug("Couldn't close a reply", exc_info=True)
            self._got.put(END)  # anyone still waiting: it's over
            if self._over is not None:
                self._over()

    def ask(self) -> None:
        """Read the next sentence."""
        self._want.put("next")

    def get(self, timeout: float | None):
        """The sentence asked for, an exception the reply raised, END, or NOTHING after
        `timeout` seconds."""
        import queue

        if self._back:
            return self._back.pop(0)
        try:
            return self._got.get(timeout=timeout)
        except queue.Empty:
            return NOTHING

    def give_back(self, item) -> None:
        """`item` was read ahead and nobody used it: the next get() gives it again."""
        self._back.append(item)

    def close(self, wait: float = 0.0) -> None:
        """Nobody wants the rest: closed once the sentence being read is there; waits up to
        `wait` seconds for that."""
        self._want.put("close")
        if wait > 0:
            self._thread.join(wait)

    def done(self) -> bool:
        return not self._thread.is_alive()

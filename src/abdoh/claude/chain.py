"""Automatic: your AI accounts in your order, and the next one answers when one can't.

`ChainBrain` holds the accounts that are there, in `claude.order` (your Claude account, your
ChatGPT plan, then the pay-per-use keys), each brain made when it's first needed. A request
goes to the first account that isn't resting. When that one fails before saying anything, with
a problem another account doesn't share (a used-up limit, no credit, a rejected key, it can't
be reached, it's signed out, busy, or its model can't answer), the next one answers the same
request after one sentence about it ("Claude's limit is used up until 8 PM, so your ChatGPT
plan answers for now"), and the failed one rests (abdoh.claude.health.REST_SECONDS). After its
rest it's asked first again. Nothing switches in the middle of an answer.

The problems are kept in abdoh.claude.health, which the AI card shows too.
"""

import logging
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from datetime import datetime

from abdoh.claude import health
from abdoh.claude.brain import (
    BUSY,
    CREDIT,
    KEY,
    LIMIT,
    MODEL,
    SIGNED_OUT,
    UNREACHABLE,
    Brain,
    BrainError,
    enter_apart,
)

log = logging.getLogger(__name__)

# Who answers, in a sentence ("..., so your ChatGPT plan answers for now")
WHO = {
    health.CODE: "Claude", health.CHATGPT: "your ChatGPT plan", health.GEMINI: "Gemini",
    health.API: "your Claude API key", health.OPENROUTER: "OpenRouter",
    health.GEMINI_KEY: "your Gemini API key",
}  # fmt: skip
SERVICE = {
    health.CODE: "Claude", health.CHATGPT: "ChatGPT", health.GEMINI: "Gemini",
    health.API: "Anthropic", health.OPENROUTER: "OpenRouter", health.GEMINI_KEY: "Google",
}  # fmt: skip
KEY_NAME = {
    health.API: "your Claude API key", health.OPENROUTER: "your OpenRouter key",
    health.GEMINI_KEY: "your Gemini API key",
}  # fmt: skip
ALL_FAILED = "Your other AI accounts couldn't answer either."


def clock(epoch: float) -> str:
    """'8:50 PM'."""
    t = datetime.fromtimestamp(epoch)
    minutes = f":{t.minute:02d}" if t.minute else ""
    return f"{t.hour % 12 or 12}{minutes} {'AM' if t.hour < 12 else 'PM'}"


def why(account: str, kind: str, until: float = 0.0, now: float = 0.0) -> str:
    """What's wrong with an account, in a few words ("Claude's limit is used up until 8 PM")."""
    service = SERVICE.get(account, account)
    if kind == LIMIT:
        owner = "Claude" if account in (health.CODE, health.API) else WHO.get(account, service)
        when = f"until {clock(until)}" if until and until > now else "for now"
        return f"{owner}'s limit is used up {when}"
    if kind == CREDIT:
        return f"{KEY_NAME.get(account, WHO.get(account, service))} has no credit left"
    if kind == KEY:
        key = KEY_NAME.get(account) or f"{service}'s key"
        return f"{key} was rejected"
    if kind == UNREACHABLE:
        return f"I can't reach {service}"
    if kind == SIGNED_OUT:
        return f"{health.NAMES.get(account, service)} isn't signed in"
    if kind == BUSY:
        return f"{service} is busy"
    if kind == MODEL:
        return f"{service}'s model can't answer this"
    return f"{service} couldn't answer"


def _sentence(reasons: list[str]) -> str:
    text = reasons[0] if len(reasons) == 1 else ", ".join(reasons[:-1]) + " and " + reasons[-1]
    return text[:1].upper() + text[1:]


class ChainBrain(Brain):
    """Several AI accounts behind one brain: the first that can answers."""

    def __init__(
        self,
        accounts: list[str],
        make: Callable[[str], Brain | None],
        now: Callable[[], float] = time.time,
    ):
        if not accounts:
            raise ValueError("a chain needs an account")
        self.accounts = list(accounts)
        self._make = make
        self._links: dict[str, Brain | None] = {}
        self._now = now
        self._lock = threading.Lock()
        self._on_activity = None
        self._on_step = None
        self._state = None
        self._answering = self.accounts[0]
        # (account, back): another account answers now; back: one before it in the order
        self.on_switch: Callable[[str, bool], None] | None = None
        self._apart_tls = threading.local()

    # ----- what the daemon sets on a brain goes to every account -----

    def _each(self) -> list[Brain]:
        with self._lock:
            return [b for b in self._links.values() if b is not None]

    @property
    def on_activity(self):
        return self._on_activity

    @on_activity.setter
    def on_activity(self, value) -> None:
        self._on_activity = value
        for brain in self._each():
            brain.on_activity = value

    @property
    def on_step(self):
        return self._on_step

    @on_step.setter
    def on_step(self, value) -> None:
        self._on_step = value
        for brain in self._each():
            brain.on_step = value

    @property
    def state(self):
        return self._state

    @state.setter
    def state(self, value) -> None:
        self._state = value
        for brain in self._each():
            brain.state = value

    # ----- the accounts -----

    def link(self, account: str) -> Brain | None:
        """The account's brain, made the first time (None: it isn't there anymore)."""
        with self._lock:
            if account in self._links:
                return self._links[account]
        try:
            brain = self._make(account)
        except Exception:
            log.exception("Couldn't make the brain of %s", account)
            brain = None
        if brain is not None:
            brain.on_activity = self._on_activity
            brain.on_step = self._on_step
            brain.state = self._state
        with self._lock:
            if account in self._links:  # made meanwhile, by another thread
                if brain is not None:
                    brain.close()
                return self._links[account]
            self._links[account] = brain
        return brain

    def _order(self) -> list[str]:
        """The accounts to ask, in order: the ones not resting (all of them when every one
        rests: one may be back)."""
        free = [a for a in self.accounts if not health.resting(a, self._now)]
        return free or list(self.accounts)

    def _current(self) -> str:
        for account in self._order():
            if self.link(account) is not None:
                self._settle(account)
                return account
        return self.accounts[0]

    def _settle(self, account: str) -> None:
        """`account` answers now: tell the window when that changed."""
        with self._lock:
            before, self._answering = self._answering, account
        if before == account:
            return
        back = self.accounts.index(account) < self.accounts.index(before)
        log.info("%s answers now%s", WHO.get(account, account), " again" if back else "")
        notify = self.on_switch
        if notify is not None:
            try:
                notify(account, back)
            except Exception:
                log.debug("Couldn't tell about the switch", exc_info=True)

    @property
    def current(self) -> Brain | None:
        return self.link(self._current())

    @property
    def account_id(self) -> str:
        return self._current()

    @property
    def name(self) -> str:
        brain = self.current
        return brain.name if brain is not None else "AI"

    @property
    def remembers(self) -> bool:
        return getattr(self.current, "remembers", False)

    @property
    def fresh(self) -> bool:
        return getattr(self.current, "fresh", False)

    def _rest(self, account: str, error: BrainError) -> None:
        until = health.rest_until(error.kind, error.resets_at, self._now)
        health.failed(account, error.kind, str(error), until, self._now, error.resets_at)
        if error.kind in health.REST_SECONDS:
            log.info("%s rests: %s", WHO.get(account, account), error.kind)

    # ----- asking -----

    def _ensure_apart(self, brain: Brain) -> None:
        active = getattr(self._apart_tls, "active", None)
        if active is None:
            return
        seconds, raw, stack, entered = active
        if id(brain) in entered:
            return
        entered.add(id(brain))
        stack.enter_context(enter_apart(brain, seconds, raw=raw))

    def stream(self, prompt: str, image_png: bytes | None = None) -> Iterator[str]:
        failed: list[tuple[str, BrainError]] = []
        for account in self._order():
            brain = self.link(account)
            if brain is None:
                continue
            self._ensure_apart(brain)
            said = False
            inner = brain.stream(prompt, image_png)
            try:
                for chunk in inner:
                    if not said:
                        said = True
                        health.worked(account)
                        self._settle(account)
                        if failed:
                            yield self._switched(failed, account) + "\n"
                    yield chunk
                if not said:
                    health.worked(account)
                    self._settle(account)
                return
            except BrainError as e:
                self._rest(account, e)
                if said or e.kind not in health.REST_SECONDS:
                    raise
                failed.append((account, e))
            finally:
                inner.close()  # stops it if the reply was interrupted
        if not failed:
            raise BrainError("No AI account can answer: connect one in Settings, AI.")
        first = failed[0][1]
        if len(failed) == 1:
            raise first
        raise BrainError(
            f"{first} {ALL_FAILED}", limit=first.limit, resets_at=first.resets_at, kind=first.kind
        )

    def _switched(self, failed: list[tuple[str, BrainError]], account: str) -> str:
        now = self._now()
        reasons = [why(a, e.kind, e.resets_at or 0.0, now) for a, e in failed]
        sentence = f"{_sentence(reasons)}, so {WHO.get(account, account)} answers for now."
        log.info("Switched: %s", sentence)
        return sentence

    # ----- what the window shows -----

    def ai(self) -> str:
        brain = self.current
        return brain.ai() if brain is not None else "AI"

    def label(self) -> str:
        brain = self.current
        return brain.label() if brain is not None else "AI"

    def status(self) -> str:
        """e.g. "your plan (gpt-5.1), while Claude's limit is used up until 8 PM"."""
        account = self._current()
        brain = self.link(account)
        text = brain.status() if brain is not None else ""
        first = self.accounts[0]
        problem = health.resting(first, self._now) if account != first else None
        if problem:
            text += f", while {why(first, problem['kind'], problem['resets_at'], self._now())}"
        return text

    def until(self) -> float:
        """When the first account is asked again, while another answers for it (0 otherwise)."""
        problem = health.resting(self.accounts[0], self._now)
        return problem["until"] if problem and self._current() != self.accounts[0] else 0.0

    def same_setup(self, other) -> bool:
        """Same accounts, and the ones holding a conversation (Claude Code) would start it the
        same way. Then `adopt` takes the new settings for the others."""
        if not isinstance(other, ChainBrain) or other.accounts != self.accounts:
            return False
        with self._lock:
            kept = [(a, b) for a, b in self._links.items() if b is not None and b.remembers]
        for account, brain in kept:
            theirs = other.link(account)
            if theirs is None or not brain.same_setup(theirs):
                return False
        return True

    def adopt(self, other: "ChainBrain") -> None:
        """Keep this chain (and its open conversation), with the accounts made from `other`'s
        settings from now on: the ones without a conversation are made again when needed."""
        self._make = other._make
        with self._lock:
            dropped = [b for b in self._links.values() if b is not None and not b.remembers]
            self._links = {a: b for a, b in self._links.items() if b is not None and b.remembers}
        for brain in dropped:
            brain.close()

    def stop_now(self) -> None:
        """Stop the reply being worked on right away (whichever account is answering)."""
        for brain in self._each():
            stop = getattr(brain, "stop_now", None)
            if stop is not None:
                stop()

    @contextmanager
    def apart(self, seconds: float, *, raw: bool = False):
        """Each account (including any created lazily on fallback) asks this thread's questions
        in a conversation of its own."""
        prev = getattr(self._apart_tls, "active", None)
        with ExitStack() as stack:
            entered: set[int] = set()
            self._apart_tls.active = (seconds, bool(raw), stack, entered)
            try:
                for brain in self._each():
                    self._ensure_apart(brain)
                yield
            finally:
                self._apart_tls.active = prev

    def detach(self, seconds: float):
        """The reply being worked on goes on in the background (story 187): whichever
        account is answering lets it go. A function that stops it, or None."""
        for brain in self._each():
            detach = getattr(brain, "detach", None)
            stop = detach(seconds) if detach is not None else None
            if stop is not None:
                return stop
        return None

    def warm_up(self) -> None:
        warm = getattr(self.current, "warm_up", None)
        if warm:
            warm()

    def close(self) -> None:
        for brain in self._each():
            brain.close()

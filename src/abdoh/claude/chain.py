"""Automatic: your AI accounts in your order, and the next one answers when one can't.

`ChainBrain` holds the accounts that are there, in `claude.order` (your Claude account, your
ChatGPT plan, then the pay-per-use keys), each brain made when it's first needed. A request
goes to the first account that isn't resting. When that one fails before saying anything, with
a problem another account doesn't share (a used-up limit, no credit, a rejected key, it can't
be reached, it's signed out, busy, or its model can't answer), the next one answers the same
request after one sentence about it ("Claude's limit is used up until 8 PM, so your ChatGPT
plan answers until then"), and the failed one rests (abdoh.claude.health.REST_SECONDS). After
its rest it's asked first again, and Abdoh goes back to it by itself (`look_again`, every half
minute): at the time its limit resets, or once a tiny question shows that it works again.
Nothing switches in the middle of an answer. A question asked apart (a routine's check, a
browser step) gets the answer alone: its reader isn't the user.

The problems are kept in abdoh.claude.health, which the AI card shows too.
"""

import logging
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager

from abdoh.claude.brain import (
    Brain,
    BrainError,
    enter_apart,
)
from abdoh_core.ai import health
from abdoh_core.ai.chain_util import ALL_FAILED, KEY_NAME, SERVICE, WHO, clock, why  # noqa: F401

log = logging.getLogger(__name__)

# An account that didn't say when it works again is tried after its rest with a tiny question,
# at most this often; one whose limit lasts longer than an hour, each hour (it may be lifted
# early: a bigger plan). A refusal costs nothing.
TRY_SECONDS = 10 * 60.0
TRY_LONG_SECONDS = 60 * 60.0
TRY_WAIT = 60.0  # how long the tiny question may take
TINY = "Reply with just the word OK."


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
        # Accounts with a conversation of their own that another one's answer isn't in: they're
        # told today's conversation when they answer again (`fresh`).
        self._missed: set[str] = set()
        self._unsure: set[str] = set()  # failed, and didn't say when they work again
        self._tried: dict[str, float] = {}  # when one was last tried (look_again)
        self._trying = False
        # Today's conversation, for an AI that takes over in the middle of a request (the
        # router's: it left it out of the prompt when the one before knew it).
        self.catch_up: Callable[[], str] | None = None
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
                if account not in self._unsure and not health.resting(account, self._now):
                    self._settle(account)  # else its next answer shows whether it's back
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
        """It needs to be told today's conversation: it starts a new one of its own, or another
        account answered since."""
        account = self._current()
        return account in self._missed or getattr(self.link(account), "fresh", False)

    # ----- back to the first one -----

    def look_again(self, used: bool = True) -> None:
        """Back to an account before the one answering now, as soon as it can answer again
        (called every half minute). Until 2026-12-23 only the next question found out: the
        window went on showing the second AI hours after the first one's limit had reset.
        `used`: Abdoh was used lately, so finding out before the next question is worth it."""
        with self._lock:
            before = self.accounts[: self.accounts.index(self._answering)]
        for account in before:
            if self.link(account) is None:
                continue
            problem = health.resting(account, self._now)
            if problem is None and account not in self._unsure:
                self._settle(account)  # its limit reset: the window hears who answers now
                return
            if used and not self._trying and self._worth_a_try(account, problem):
                self._tried[account], self._trying = self._now(), True
                threading.Thread(target=self._try, args=(account,), name="abdoh-ai-back",
                                 daemon=True).start()  # fmt: skip

    def _worth_a_try(self, account: str, problem: dict | None) -> bool:
        now, tried = self._now(), self._tried.get(account, 0.0)
        if problem is None:  # its rest is over
            return now - tried >= TRY_SECONDS
        long = problem["kind"] == "limit" and problem["resets_at"] - now > TRY_LONG_SECONDS
        return long and now - max(tried, problem["at"]) >= TRY_LONG_SECONDS

    def _try(self, account: str) -> None:
        """Does it answer again? A tiny question, apart from every conversation."""
        try:
            brain = self.link(account)
            with enter_apart(brain, TRY_WAIT, raw=True):
                for _ in brain.stream(TINY):
                    pass
            log.info("%s was tried: it answers again", WHO.get(account, account))
            self._works(account)
        except BrainError as e:
            if e.kind == "limit" or not health.resting(account, self._now):
                self._rest(account, e)  # (offline for a moment doesn't end a limit of days)
        except Exception:
            log.debug("Couldn't try %s", account, exc_info=True)
        finally:
            self._trying = False

    def _rest(self, account: str, error: BrainError) -> None:
        until = health.rest_until(error.kind, error.resets_at, self._now)
        health.failed(account, error.kind, str(error), until, self._now, error.resets_at)
        known = error.kind == "limit" and (error.resets_at or 0.0) > self._now()
        (self._unsure.discard if known else self._unsure.add)(account)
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
        apart = getattr(self._apart_tls, "active", None) is not None
        for account in self._order():
            brain = self.link(account)
            if brain is None:
                continue
            self._ensure_apart(brain)
            if not apart and (failed or account in self._missed):
                prompt = self._caught_up(prompt)
            said = False
            inner = brain.stream(prompt, image_png)
            try:
                for chunk in inner:
                    if not said:
                        said = True
                        self._works(account)
                        if not apart:
                            self._told(account)
                        if failed:
                            sentence = self._switched(failed, account)
                            if not apart:
                                yield sentence + "\n"
                    yield chunk
                if not said:
                    self._works(account)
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

    def _works(self, account: str) -> None:
        health.worked(account)
        self._unsure.discard(account)
        self._settle(account)

    def _caught_up(self, prompt: str) -> str:
        """The request for the account that takes over: it doesn't know the conversation the one
        before kept itself, so today's goes along (once)."""
        try:
            note = self.catch_up() if self.catch_up is not None else ""
        except Exception:
            log.exception("Couldn't tell the next AI today's conversation")
            note = ""
        return prompt if not note or note in prompt else note + prompt

    def _told(self, account: str) -> None:
        """`account` answers the user: the others that keep a conversation miss this part."""
        with self._lock:
            self._missed = {a for a, b in self._links.items()
                            if a != account and b is not None and b.remembers}  # fmt: skip

    def _switched(self, failed: list[tuple[str, BrainError]], account: str) -> str:
        now = self._now()
        reasons = [why(a, e.kind, e.resets_at or 0.0, now) for a, e in failed]
        known = len(failed) == 1 and (failed[0][1].resets_at or 0.0) > now  # it goes back then
        until = "until then" if known else "for now"
        sentence = f"{_sentence(reasons)}, so {WHO.get(account, account)} answers {until}."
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

    def forget(self) -> None:
        for brain in self._each():
            brain.forget()

    def warm_up(self) -> None:
        warm = getattr(self.current, "warm_up", None)
        if warm:
            warm()

    def close(self) -> None:
        for brain in self._each():
            brain.close()

"""On a voice call the chat's own agent answers: a copy of its session, which knows everything it
read, did and said, while the agent itself goes on with the work undisturbed.

The copy is Fork's (story 310): Claude Code's `--fork-session`, Codex's thread/fork, Antigravity's
session/fork. It starts as the call does and stays for the call, so an answer's first words come
in about a second (a new one-shot AI for each question took 3 to 4). It only talks: it isn't
saved, it may read but every change is refused, and what the user wants done it hands to Codoh as
ACTION lines (codoh/engine/voice.py). With each question it's told what the agent did since.

`CallBrain` (codoh/engine/calls.py) goes back to the quick AI when a chat has no session to copy
(a new chat, the cloud, agents side by side, OpenRouter) or the copy fails.
"""

from __future__ import annotations

import logging
import queue
import re
import threading
from collections.abc import Callable, Iterator

from codoh.engine import call_context, reactions, side, voice
from codoh.engine.calls import IN_THE_ROOM, is_ignore, status_words

log = logging.getLogger(__name__)

EFFORT = "low"  # a call wants a quick answer; another effort keeps the session's prompt cache
FIRST_SECONDS = 25.0  # until its first words (it may read a file first)
MORE_SECONDS = 45.0  # between one sentence and the next
STOP_SECONDS = 3.0  # until a reply you talked over has stopped
IDLE_SECONDS = 180.0  # nobody talked for this long: it's closed (the next question starts it)
NEWS_CHARS = 6_000  # what the agent did since the last question
MOST_SAID = 900  # characters: a call answer is short
STALE = 15  # this many steps and messages in the chat since: the next question gets a newer copy
NO_CHANGES = (
    "You're on a voice call: don't change or run anything yourself. If the user wants it done, "
    "end your answer with the line `ACTION: send | <what to do>` and the agent at work does it."
)
ASK_ALOUD = "You're on a voice call: ask it in your own words, in one short sentence."

CALLED = "The user called."
TOLD = "Codoh told the user something out loud, and they may answer it."
INTRO = """({how} This is a copy of your session, only for talking with them by voice: the \
original goes on with the work and doesn't hear this. Speak the way people talk, in the user's \
language: at most two short sentences unless they ask for more; no Markdown, lists, code or whole \
file paths. You know this chat: answer from it, at once. When you must read something first, say \
so in a few words before you do. Change nothing and start no work here: the original does it. A \
step that looks interrupted here isn't: the original goes on with it.
{wishes}
With send, put in what you agreed on by voice: the original didn't hear it.){talk}"""

_ACTION = re.compile(r"^[\s`*]*ACTION\s*:\s*(.+?)[\s`*]*$", re.I)
_SAME_LINE = re.compile(r"(?<=[.!?…])\s+(ACTION\s*:)")
_MAYBE = re.compile(r"^[\s`*]*(?:A(?:C(?:T(?:I(?:O(?:N.*)?)?)?)?)?)?$", re.I | re.S)
_END = re.compile(r"(?<=[^\d\s][.!?…])\s+")


class Answer:
    """One answer being written: its sentences as they come, its ACTION lines when it's over."""

    def __init__(self, act: Callable[[str], str]):
        self.act = act
        self.over = threading.Event()  # the agent stopped writing
        self.ok = True
        self.dropped = False  # you talked over it: what it still wanted to do isn't done
        self.ignored = False  # what was heard wasn't meant for it
        self.said = 0
        self._line = ""  # the line being written
        self._out: queue.Queue = queue.Queue()
        self._actions: list[str] = []

    def _say(self, text: str) -> None:
        words = voice.unpathed(reactions.without(text)).strip()
        if is_ignore(words):
            self.ignored = True
            return
        if words and self.said < MOST_SAID:
            self.said += len(words)
            self._out.put(words)

    def feed(self, delta: str) -> None:
        self._line += delta
        while "\n" in self._line:
            line, self._line = self._line.split("\n", 1)
            self._whole(line)
        if not _MAYBE.match(self._line):  # not a line that may turn out to be an ACTION
            *done, rest = _END.split(self._line)
            for sentence in done:
                self._say(sentence)
            self._line = rest

    def _whole(self, line: str) -> None:
        said, _, action = _SAME_LINE.sub(r"\n\1", line).partition("\n")  # "Okay. ACTION: allow"
        for part in (said, action):
            if found := _ACTION.match(part):
                self._actions.append(found.group(1))
                continue
            for sentence in _END.split(part):
                self._say(sentence)

    def finish(self, ok: bool) -> None:
        if self.over.is_set():
            return
        self.ok = ok
        if ok:
            self._whole(self._line)
        self.over.set()
        if ok and self._actions and not self.dropped:
            # beside the agent's reader: telling the chat something may ask an AI first
            threading.Thread(target=self._do, name="codoh-call-acts", daemon=True).start()
        else:
            self._out.put(None)

    def _do(self) -> None:
        for action in self._actions:
            try:
                self._say(self.act(action))
            except Exception:
                log.exception("A call action failed: %r", action)
                self._say("Something went wrong in Codoh.")
        self._out.put(None)

    def sentences(self) -> Iterator[str]:
        wait = FIRST_SECONDS
        while True:
            try:
                sentence = self._out.get(timeout=wait)
            except queue.Empty:
                self.ok = False
                return
            if sentence is None:
                return
            yield sentence
            wait = MORE_SECONDS


class CallAgent:
    """The copy of one chat's agent, for one call. Raises RuntimeError when it can't start.
    (boxes.py has another kind of it, for what's written in the chat's boxes.)"""

    effort = EFFORT
    no_changes = NO_CHANGES
    ask_back = ASK_ALOUD

    def __init__(
        self,
        manager,
        chat,
        session: str,
        talk: str = "",
        in_the_room: bool = False,
        *,
        account: str = "",
        model: str = "",
        effort: str = "",
    ):
        from abdoh_core.ai.agents import agent_for

        self.manager = manager
        self.chat = chat
        self.of = self.source(chat)
        self.talk = talk  # the call so far, for a newer copy
        self.in_the_room = in_the_room  # what's heard may not be meant for it (IN_THE_ROOM)
        self._aloud: list[str] = []  # what Codoh said by itself since the last question
        self._told = chat.rev  # what changed in the chat after this is told
        self._items = len(chat.items)
        self._started = self._asked = False
        self._lock = threading.Lock()
        self._answer: Answer | None = None
        self._idle: threading.Timer | None = None
        data = chat.data
        use_account = account or data["account"]
        use_model = model if (account or model) else data.get("model", "")
        use_agent = agent_for(use_account, use_model) if (account or model) else data["agent"]
        use_effort = effort or self.effort
        same_runner = use_account == data["account"] and use_agent == data["agent"]
        self._copied = bool(session and same_runner)
        self.choice = (use_account, use_model, use_effort)
        self.proc = manager._start_via_runner(
            agent=use_agent,
            account=use_account,
            model=use_model,
            target=chat.execution_target(),
            mode="ask" if use_agent == "claude" else "plan",
            effort=use_effort,
            session_id=session if self._copied else "",
            on_event=self._on_event,
        )
        self.proc.fork = self._copied
        self.proc.aside = True

    @staticmethod
    def source(chat) -> tuple:
        """Which session of which chat it copies: another one needs another copy."""
        data = chat.data
        session = data["sessions"].get(chat.key, {}).get("session", "")
        return (data["id"], chat.key, data.get("model", ""), session)

    def warm(self) -> None:
        """Start it before the first question."""
        start = getattr(self.proc, "warm", None)
        if callable(start):
            start()
            self._started = True
        self._rest()

    def stale(self) -> bool:
        return len(self.chat.items) - self._items > STALE

    def alive(self) -> bool:
        return self.proc is not None and (not self._started or self.proc.alive())

    # ----- a question -----

    def told(self, text: str) -> None:
        """Codoh said this on the call by itself (a chat is done, or asks)."""
        self._aloud.append(text)

    def ask(self, words: str, act: Callable[[str], str]) -> Answer:
        """The answer, being written; its ACTION lines go to `act`, which says what went wrong
        with one ("" when it worked)."""
        before = self._answer
        if before is not None and not before.over.is_set():  # you talked over it
            before.dropped = True
            self.proc.interrupt()
            if not before.over.wait(STOP_SECONDS):
                raise RuntimeError("The agent didn't stop its last answer.")
        answer = self._answer = Answer(act)
        self.proc.send(self._prompt(words))
        self._started = self._asked = True
        self._rest()
        return answer

    def _prompt(self, words: str) -> str:
        with self.chat.lock:
            told, self._told = self._told, self.chat.rev
            news = call_context.since(self.chat, told, NEWS_CHARS)
            now = call_context.now(self.chat, self.manager.seconds_of(self.chat))
        parts = []
        if not self._asked:
            talk = f"\n\nThe call so far:\n{self.talk}" if self.talk else ""
            how = TOLD if self.in_the_room else CALLED
            parts.append(INTRO.format(how=how, wishes=voice.wishes(self.manager), talk=talk))
        if news:
            parts.append(f"(What the original did since:\n{news})")
        parts.append(f"({now} All of Codoh: {status_words(self.manager.state())})")
        if self._aloud:
            said, self._aloud = " ".join(self._aloud), []
            parts.append(f"(Codoh told them out loud meanwhile: {said})")
        if self.in_the_room:
            parts.append(IN_THE_ROOM)
        parts.append(f"The user says: {words}")
        return "\n\n".join(parts)

    def _on_event(self, event: dict) -> None:
        kind = event.get("type")
        answer = self._answer
        if kind == "approval":
            self._may(event)
        elif answer is None:
            return
        elif kind == "text":
            answer.feed(str(event.get("delta") or ""))
        elif kind == "done":
            answer.finish(bool(event.get("ok", True)) and not event.get("error"))

    def _may(self, event: dict) -> None:
        tool, asked = event.get("tool", ""), event.get("id", "")
        if tool == voice.QUESTION:
            self.proc.answer(asked, False, note=self.ask_back)
        elif side.may_do(tool, event.get("input")):
            self.proc.answer(asked, True, data=event.get("input"))
        else:
            self.proc.answer(asked, False, note=self.no_changes)

    # ----- its end -----

    def _rest(self) -> None:
        """Closed by itself when nobody talks any more (a phone that went away)."""
        timer = threading.Timer(IDLE_SECONDS, self.close)
        timer.name, timer.daemon = "codoh-call-idle", True
        with self._lock:
            before, self._idle = self._idle, timer
        if before is not None:
            before.cancel()
        timer.start()

    def close(self) -> None:
        with self._lock:
            idle, self._idle = self._idle, None
            proc, self.proc = self.proc, None
            answer = self._answer
        if idle is not None:
            idle.cancel()
        if answer is not None:
            answer.dropped = True
            answer.finish(False)
        if proc is not None:
            try:
                proc.close()
            except Exception:
                log.debug("Couldn't close a call's agent", exc_info=True)

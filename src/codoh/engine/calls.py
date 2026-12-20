"""What Codoh says on a voice call.

Quick things are answered without asking an AI at all (hang up, stop, allow, "what's going on?"),
so they come back at once. Everything else goes to the orchestrator AI with the state of Codoh and
the last few turns, and it answers in a sentence or two and may add `ACTION:` lines to do something
in Codoh (the same actions Abdoh's voice uses: send, allow, deny, stop, skip, set, answer).
"""

from __future__ import annotations

import logging
import re
from collections import deque
from collections.abc import Callable, Iterator

from abdoh_core.audio.call import Reply
from codoh.engine import voice

log = logging.getLogger(__name__)

ASK_SECONDS = 14.0
HISTORY = 8  # turns kept for the AI
VERBS = ("send", "allow", "always", "deny", "stop", "skip", "set", "answer", "to")
SPOKEN_MAX = 320  # characters: a call answer is short

HANG_UP = re.compile(
    r"^(ok(ay)?[, ]+)?(hang up|end (the |this )?call|goodbye|good bye|bye( bye)?|"
    r"that'?s all( for now)?|talk (to you )?later)\W*$"
)
# The whole question, so "add a status bar" or "what's going on with the login bug" go to the AI.
STATUS = re.compile(
    r"^(ok(ay)?[, ]+|so[, ]+|hey[, ]+)?"
    r"(what('?s| is| are| you)? (codoh |it |they |you )?(doing|going on|up to|working on)|"
    r"(what'?s (the |your )?)?status|what'?s left|(is )?anything waiting( for me)?|"
    r"how'?s it going)( right now| now| at the moment)?\W*$"
)
STOP = re.compile(
    r"^(please )?(stop|cancel|abort)( it| that| this| everything| codoh| working| the run)?\W*$"
)
ALLOW = re.compile(
    r"^(yes[, ]+)?(please )?(allow|approve|go ahead|do it|yes|yeah|sure|okay|ok)( it| that)?\W*$"
)
ALWAYS = re.compile(r"^(yes[, ]+)?always allow( it| that| this)?\W*$")
DENY = re.compile(
    r"^(no[, ]+)?(please )?(deny|don'?t|do not|reject|no|nope)( it| that| do that)?\W*$"
)


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "").lower().replace("’", "'")).strip()


def status_words(state: dict) -> str:
    """What Codoh is doing, in a sentence or two."""
    chats = [c for c in (state.get("chats") or []) if c.get("running") or c.get("waiting")]
    if not chats:
        return "Nothing is running in Codoh right now."
    waiting = [c for c in chats if c.get("waiting")]
    working = [c for c in chats if c.get("running") and not c.get("waiting")]
    parts = []
    if working:
        names = " and ".join(f'"{c.get("title") or "a new chat"}"' for c in working[:2])
        more = f", and {len(working) - 2} more" if len(working) > 2 else ""
        parts.append(f"Working on {names}{more}.")
    if waiting:
        names = " and ".join(f'"{c.get("title") or "a new chat"}"' for c in waiting[:2])
        parts.append(f"{names} {'is' if len(waiting) == 1 else 'are'} waiting for you.")
    return " ".join(parts)


def sentences(text: str) -> Iterator[str]:
    """Short pieces to speak one at a time."""
    for piece in re.split(r"(?<=[.!?])\s+", str(text or "").strip()):
        if piece.strip():
            yield piece.strip()


class CallBrain:
    """`respond(text)` for a CallEngine."""

    def __init__(self, manager, ask: Callable[..., str]):
        self.manager = manager
        self.ask = ask
        self.turns: deque[tuple[str, str]] = deque(maxlen=HISTORY)

    # ----- a turn -----

    def respond(self, text: str) -> Reply:
        said = _clean(text)
        reply = self._quick(said) or self._ask_ai(text)
        self.turns.append(("You", str(text)))
        self.turns.append(("Codoh", reply.text))
        return reply

    def _quick(self, said: str) -> Reply | None:
        if HANG_UP.match(said):
            return self._reply("Okay, talk to you later.", hang_up=True)
        if STATUS.match(said):
            return self._reply(status_words(self._state()))
        if ALWAYS.match(said):
            return self._do("always")
        if STOP.match(said):
            return self._do("stop", "Stopped.")
        if ALLOW.match(said) and self._waiting():
            return self._do("allow", "Allowed.")
        if DENY.match(said) and self._waiting():
            return self._do("deny", "Okay, I said no.")
        return None

    @staticmethod
    def _reply(words: str, hang_up: bool = False) -> Reply:
        return Reply(list(sentences(words)), hang_up=hang_up, text=words)

    def _state(self) -> dict:
        try:
            return self.manager.state()
        except Exception:
            log.debug("Couldn't read Codoh's state for a call", exc_info=True)
            return {}

    def _waiting(self) -> bool:
        return any(c.get("waiting") for c in self._state().get("chats") or [])

    def _do(self, verb: str, said: str = "") -> Reply:
        result = voice.act(self.manager, verb)
        return self._reply(result.said or said or "Done.")

    # ----- everything else -----

    def _prompt(self, text: str) -> str:
        brief = ""
        try:
            brief = self.manager.brief_for_abdoh()
        except Exception:
            log.debug("Couldn't brief the call", exc_info=True)
        talk = "\n".join(f"{who}: {words}" for who, words in self.turns)
        return (
            "You are Codoh, a coding assistant, talking with the user on a voice call. Speak the "
            "way people talk: at most two short sentences, no markdown, no lists, no code, no "
            "file paths read out in full.\n"
            f"What Codoh is doing: {status_words(self._state())}\n"
            f"{brief}\n"
            "To make something happen in Codoh, add a last line `ACTION: <verb> | <details>` with "
            "the verb send (details: what to tell the coding agent in the chat the user is looking "
            "at), allow, deny, stop, skip, set (details: a model or mode) or answer (details: the "
            "answer to its question). Only do what the user asked for, and say in your sentence "
            "what you are doing. Otherwise write no ACTION line.\n\n"
            f"{talk}\nYou: {text}\nCodoh:"
        )

    def _ask_ai(self, text: str) -> Reply:
        try:
            raw = str(self.ask(self._prompt(text), seconds=ASK_SECONDS) or "")
        except Exception:
            log.exception("The call's AI failed")
            raw = ""
        words, actions = [], []
        for line in raw.splitlines():
            match = re.match(r"\s*ACTION:\s*(.+)", line, re.I)
            if match:
                actions.append(match.group(1).strip())
            elif line.strip():
                words.append(line.strip())
        spoken = voice.spoken(" ".join(words), SPOKEN_MAX).strip()
        problems = []
        for action in actions:
            verb = action.split("|", 1)[0].strip().lower().replace(" ", "_")
            if verb not in VERBS:
                continue
            try:
                result = voice.act(self.manager, action)
            except Exception:
                log.exception("A call action failed: %r", action)
                result = voice.Result("Something went wrong in Codoh.")
            if result.said:
                problems.append(result.said)
        if problems:
            spoken = f"{spoken} {' '.join(problems)}".strip()
        if not spoken:
            spoken = "Sorry, I didn't get an answer. Try again?" if not raw.strip() else "Done."
        return self._reply(spoken)

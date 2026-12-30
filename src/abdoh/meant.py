"""Who are you talking to? While Abdoh listens without its name (in a lesson, while it watches or
controls your screen, right after an answer), it also hears what you say to others.

The AI decides, from what it means and not from words in a list. This keeps what it needs for
that: what the two of you are doing, what was heard just before, and whom that was for. Talk with
someone else goes on for a few sentences, so once one wasn't for Abdoh, nothing that follows is
taken for a command by its words alone, and a small quick model looks first (`question`): the big
one, with its picture of the screen, isn't asked about your phone call."""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

KEPT = 4  # what was heard last, for the AI
CHARS = 90  # ... each
ELSEWHERE_SECONDS = 60.0  # after something that wasn't for Abdoh: you may still be talking to them
WITH_YOU_SECONDS = 45.0  # after an answer: what follows is probably for Abdoh too
FORGET_SECONDS = 600.0
QUICK_SECONDS = 4.0  # the quick look; without an answer by then the AI itself decides
QUICK_RESTS = 600.0  # ... for this long, without waiting for it again

NOTE = (
    "(Heard without your name, so decide first whom it was said to. {doing}{lately} It's for you "
    "if it fits what you two are doing (an instruction, a question, an answer, a correction, "
    "thinking aloud about it) or asks for what only an assistant would do. It isn't if it's about "
    "something else and said to a person, on the phone, or by a video. How it's worded doesn't "
    "decide: people give each other orders too. If only a part is for you, do that part and don't "
    "mention the rest; if they say that something before was for you, answer that. {doubt} "
    "If it isn't for you, write only the line ACTION ignore: not for me.)\n"
)
QUIET = "In doubt, it isn't for you."
YOURS = "In doubt, it's for you: you were just talking."
FITS = "In doubt, it's for you only if it fits what you're doing."

QUESTION = (
    "A voice assistant listens while its user may also be talking to someone else in the room or "
    'on the phone. {doing}{lately}\nNow it heard: "{text}"\nIs that said to the assistant? It is '
    "if it's a request or an answer to it, or about what they are doing together. Reply with one "
    "word: yes, no or unsure."
)


@dataclass
class Heard:
    text: str
    mine: bool  # it was for Abdoh
    at: float


def _clip(text: str) -> str:
    text = " ".join(str(text or "").split()).replace('"', "'")
    return text if len(text) <= CHARS else text[:CHARS].rstrip() + " …"


class Talk:
    """What was heard lately, and whether it was for Abdoh."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._heard: deque[Heard] = deque(maxlen=KEPT)

    def add(self, text: str, mine: bool) -> None:
        if str(text or "").strip():
            self._heard.append(Heard(str(text).strip(), mine, self._clock()))

    def was_mine(self, text: str) -> None:
        """You said so: it was for Abdoh after all, so you aren't talking to someone else."""
        for heard in self._heard:
            if heard.text == str(text or "").strip():
                heard.mine = True
        if self._heard:
            self._heard[-1].at = self._clock()

    def _last(self, seconds: float) -> Heard | None:
        last = self._heard[-1] if self._heard else None
        return last if last is not None and self._clock() - last.at <= seconds else None

    def elsewhere(self) -> bool:
        """You were just talking to someone else, and may still be."""
        last = self._last(ELSEWHERE_SECONDS)
        return last is not None and not last.mine

    def with_you(self) -> bool:
        last = self._last(WITH_YOU_SECONDS)
        return last is not None and last.mine

    def _lately(self) -> str:
        now = self._clock()
        rows = [
            f'"{_clip(h.text)}" {max(1, round(now - h.at))} s ago '
            f"({'for you' if h.mine else 'not for you'})"
            for h in self._heard
            if now - h.at <= FORGET_SECONDS
        ]
        return f" Heard before: {'; '.join(rows)}." if rows else ""

    def note(self, doing: str, style: str = "smart") -> str:
        """What the AI is told about words that came without its name ("" when all of it is for
        Abdoh, because you said so in Settings)."""
        if style == "all":
            return ""
        if style == "strict" or self.elsewhere():
            doubt = QUIET
        else:
            doubt = YOURS if self.with_you() else FITS
        return NOTE.format(doing=doing, lately=self._lately(), doubt=doubt)

    def question(self, text: str, doing: str) -> str:
        """For the quick look."""
        return QUESTION.format(doing=doing, lately=self._lately(), text=_clip(text))


def _word(verdict: str) -> str:
    return str(verdict or "").strip().strip(".\"'*").lower()


def says_no(verdict: str) -> bool:
    return _word(verdict) == "no"


def says_yes(verdict: str) -> bool:
    return _word(verdict) == "yes"

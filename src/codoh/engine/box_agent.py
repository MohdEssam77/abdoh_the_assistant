"""The copy of a chat's agent that answers in its boxes (boxes.py, "Reply here"): the one of a
voice call (call_agent.py), but it's read instead of heard, and one answers in all of them. Loaded
with the first question in a box.
"""

from __future__ import annotations

import threading
from collections.abc import Callable

from codoh.engine import attachments as codoh_attachments
from codoh.engine import call_context, reactions
from codoh.engine.boxes import about, said_in
from codoh.engine.call_agent import CallAgent

FIRST_SECONDS = 60.0  # until its first words (it may read a file first)
MOST_SECONDS = 170.0
INTRO = """(The user writes to you beside the chat — either in a small box right below a part of \
one of your answers, or in the Side panel (/side, /btw). This is a copy of your session, only for \
side questions: the original goes on with the work and doesn't hear this. Answer briefly, in the \
user's language; Markdown is fine. You may read what you need, but change and run nothing. When \
they want something done, say in a sentence what the original should do: the button “Do this” \
hands it over. A step that looks interrupted here isn't: the original goes on with it.)"""
NO_CHANGES = (
    "You only talk here: don't change or run anything. Say what the agent at work should do; "
    "the user hands it over with a button."
)
ASK_HERE = "Ask it in your own words, in your answer."


class BoxAgent(CallAgent):
    """The copy that answers in a chat's boxes, one question after the other."""

    effort = "medium"  # it's read, not heard: a little more thought than on a call
    no_changes = NO_CHANGES
    ask_back = ASK_HERE

    def __init__(
        self,
        manager,
        chat,
        session: str,
        *,
        account: str = "",
        model: str = "",
        effort: str = "",
    ):
        super().__init__(manager, chat, session, account=account, model=model, effort=effort)
        self._knows: dict[str, int] = {}  # box -> how much of its talk it heard
        self._last = ""
        self._show: Callable[[str], None] = lambda text: None
        self._text = ""
        self._began, self._over, self._ok = threading.Event(), threading.Event(), True

    def write(self, box: dict, at: int, show: Callable[[str], None]) -> str:
        """The answer to what's in `box` at `at`, shown as it comes. "" when there was none."""
        self._show, self._text, self._ok = show, "", True
        self._began.clear()
        self._over.clear()
        words, images = self._words(box, at)
        if images:
            self.proc.send(words, images=images)
        else:
            self.proc.send(words)
        self._started = self._asked = True
        self._rest()
        if not (self._began.wait(FIRST_SECONDS) and self._over.wait(MOST_SECONDS)):
            self._ok = False
        self._rest()
        return reactions.without(self._text).strip() if self._ok else ""

    def _words(self, box: dict, at: int) -> tuple[str, list[dict]]:
        from codoh.engine.manager import summary, who

        with self.chat.lock:
            told, self._told = self._told, self.chat.rev
            news = call_context.since(self.chat, told, 6_000, skip=("thread",))
            now = call_context.now(self.chat, self.manager.seconds_of(self.chat))
            knows = self._knows.get(box["id"])
            before = said_in(box["talk"][:at]) if knows is None else []
            entry = box["talk"][at]
            question = entry.get("text", "")
            attached = codoh_attachments.located(
                self.manager.store.root, self.chat.data["id"], self.chat.data["folder"],
                entry.get("attachments"),
            )  # fmt: skip
            self._knows[box["id"]] = at
            context = ""
            if not self._asked and not self._copied:
                fresh = int(self.chat.data.get("fresh_at", 0) or 0)
                context = summary(self.chat.items[fresh:], who(self.chat.by), chars=8_000)
        question_text, images = codoh_attachments.prepare_prompt(question, attached)
        parts = [] if self._asked else [INTRO]
        if context:
            parts.append(context.strip())
        if news:
            parts.append(f"(What the original did since:\n{news})")
        parts.append(f"({now})")
        if knows is None:
            parts.append(f"They write about {about(box)}")
        elif self._last != box["id"]:
            parts.append(f"(Back to {about(box, 200)})")
        self._last = box["id"]
        if before:
            lines = "\n".join(f"{'They' if w == 'user' else 'You'}: {t}" for w, t in before)
            parts.append(f"Said there before:\n{lines}")
        parts.append(f"The user writes: {question_text}")
        return "\n\n".join(parts), images

    def _on_event(self, event: dict) -> None:
        kind = event.get("type")
        if kind == "approval":
            self._began.set()
            self._may(event)
        elif kind == "text":
            self._text += str(event.get("delta") or "")
            shown = reactions.opening(self._text)[1]
            if shown and shown.strip():
                self._began.set()
                self._show(reactions.without(shown).strip())
        elif kind == "tool":
            self._began.set()  # it reads: that may take a moment
        elif kind == "done":
            self._ok = bool(event.get("ok", True)) and not event.get("error")
            self._began.set()
            self._over.set()

    def close(self) -> None:
        self._ok = False
        self._began.set()
        self._over.set()
        super().close()

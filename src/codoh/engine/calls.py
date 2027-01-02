"""What Codoh says on a voice call.

Quick things are answered without asking an AI at all (hang up, stop, allow, "what's going on?"),
so they come back at once. Everything else is answered by the chat's own agent: a copy of its
session, which knows all it did (codoh/engine/call_agent.py). Where there's none, the orchestrator
AI answers, with the chat the call is about (story 318B: the whole conversation, the code changes
and what runs, `call_context`) and the last few turns; it may `read` a file of the chat's folder.
Both answer in a sentence or two and may add `ACTION:` lines to do something in Codoh (the same
actions Abdoh's voice uses, codoh/engine/voice.py).

A call belongs to the chat it was started from; when the user opens another chat on the page
during the call, it follows that one and says so once.

After a spoken notice ("Codoh wants to run a command. Allow it?") Codoh hears your answer the same
way for a few seconds (`after`): only what's meant for it counts, and "thanks" is the end of it.
"""

from __future__ import annotations

import logging
import re
import threading
from collections import deque
from collections.abc import Callable, Iterator

from abdoh_core.audio.call import Reply
from codoh.engine import voice

log = logging.getLogger(__name__)

ASK_SECONDS = 14.0
HISTORY = 8  # turns kept for the AI
VERBS = ("send", "allow", "always", "deny", "stop", "skip", "set", "answer", "to", "limit",
         "chat", "new", "create", "open", "rename", "setting", "cloud", "customize",
         "layout", "pin", "unpin", "mute", "unmute", "beside")  # fmt: skip
READ = "read"  # a file of the chat's folder, read and answered from (story 318B)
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
ALLOW = re.compile(r"^(yes[, ]+)?(please )?(allow|approve|go ahead|do it)( it| that)?\W*$")
YES = re.compile(r"^(yes|yeah|yep|sure|okay|ok)( please)?\W*$")  # only to what was asked here
ALWAYS = re.compile(r"^(yes[, ]+)?always allow( it| that| this)?\W*$")
DENY = re.compile(r"^(no[, ]+)?(please )?(deny|don'?t|do not|reject)( it| that| do that)?\W*$")
NO = re.compile(r"^(no|nope)( thanks| thank you)?\W*$")
# After a spoken notice: heard, and nothing more to say.
ENOUGH = re.compile(
    r"^((ok(ay)?|all ?right|thank(s| you)( a lot| very much| so much)?|great|nice|cool|perfect|"
    r"good( job| work)?|well done|got it|i see|never ?mind|not now|later|nothing|no|nope|stop|"
    r"(be )?quiet|that'?s (all|it|fine|good|great)|codoh)\b[,.! ]*)+$"
)

# Codoh said something out loud and hears what comes next: it may be meant for someone else.
NOT_FOR_YOU = "IGNORE"
IN_THE_ROOM = (
    "(They aren't on a call: Codoh said its last words out loud, and this was heard in the room "
    "right after. If it clearly isn't meant for you (talk with someone else or with Abdoh, a "
    f"film, a scrap of words), answer exactly {NOT_FOR_YOU}.)"
)


def is_ignore(words: str) -> bool:
    return words.strip(" .!\"'*").upper() == NOT_FOR_YOU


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
    """`respond(text)` for a CallEngine. `chat()`: the chat the call is about now (the page's or
    the phone's open chat, else the one it started from). `by_phone`: the call is on the phone,
    which then hears what the chat needs and when it's done. `show(chat)`: another chat was
    opened on the call: the page shows it."""

    def __init__(
        self,
        manager,
        ask: Callable[..., str],
        chat: Callable[[], str] | None = None,
        by_phone: bool = False,
        show: Callable[[str], None] = lambda chat: None,
        after: str = "",
    ):
        self.manager = manager
        self.after = after  # a notice was said, and this hears what you answer: no call
        self.show = show
        self.ask = ask
        self.chat = chat or (lambda: str(getattr(manager, "viewing", "") or ""))
        self.by_phone = by_phone
        self.turns: deque[tuple[str, str]] = deque(maxlen=HISTORY)
        self._on = ""  # the chat of the last turn
        self._agent = None  # the copy of that chat's agent that answers (CallAgent)
        self._newer = None  # one that knows what the agent did since, for the next question
        self._no_agent: set = set()  # chats whose copy failed on this call
        self._starting = threading.Lock()
        self._over = False  # hung up: no copy starts any more
        self._kept: tuple = ((), "")  # (its key, its context): built again when it changed
        if after:
            self.told(after)

    # ----- a turn -----

    def respond(self, text: str) -> Reply:
        """The answer, its sentences as they come (`text` is "" while they still do)."""
        said = _clean(text)
        moved = self._moved()
        lead = [f"Now on {moved}."] if moved else []  # another chat was opened during the call
        reply = self._quick(said)
        if reply is None:
            answer = self._ask_agent(text)
            if answer is not None:
                return Reply(self._told(text, lead, answer))
            status = STATUS.match(said)
            reply = self._reply(status_words(self._state())) if status else self._ask_ai(text)
        words = " ".join([*lead, reply.text]).strip()
        self._remember(text, words)
        return Reply(list(sentences(words)), hang_up=reply.hang_up, text=words)

    def told(self, text: str) -> None:
        """Codoh said this by itself (a chat is done, or asks something): "it" may mean that."""
        self.turns.append(("Codoh", text))
        for agent in (self._agent, self._newer):
            if agent is not None:
                agent.told(text)

    def _remember(self, text: str, answer: str) -> None:
        self.turns.append(("You", str(text)))
        self.turns.append(("Codoh", answer))

    # ----- the chat's own agent -----

    def begin(self) -> None:
        """The call began: the chat's agent is made ready while you say your first words."""
        threading.Thread(target=self._ready, name="codoh-call-agent", daemon=True).start()

    def close(self) -> None:
        """The call is over."""
        with self._starting:
            self._over = True
            agents, self._agent, self._newer = (self._agent, self._newer), None, None
        for agent in agents:
            if agent is not None:
                agent.close()

    def _ready(self):
        """The copy of this chat's agent, started when it isn't yet (None: it can't be had)."""
        chat_id, make = self.chat(), getattr(self.manager, "call_agent", None)
        if not chat_id or make is None or chat_id in self._no_agent:
            return None
        with self._starting:
            if self._over:
                return None
            old, new = self._agent, self._newer
            if new is not None and new.alive() and self._is_of(new, chat_id):
                self._agent, self._newer = new, None
                if old is not None:
                    old.close()
            elif old is None or not old.alive() or not self._is_of(old, chat_id):
                if old is not None:
                    old.close()
                self._agent = self._start(chat_id)
            return self._agent

    def _is_of(self, agent, chat_id: str) -> bool:
        """It's a copy of the session this chat goes on in."""
        chat = self.manager._chat(chat_id)
        return chat is not None and agent.of == agent.source(chat)

    def _start(self, chat_id: str):
        try:
            agent = self.manager.call_agent(
                chat_id,
                talk="\n".join(f"{who}: {words}" for who, words in self.turns),
                in_the_room=bool(self.after),
            )
            if agent is not None:
                agent.warm()
            return agent
        except Exception:
            log.exception("The chat's agent couldn't be started for the call")
            return None

    def _renew(self) -> None:
        """The agent did a lot since: a copy that knows it all is ready for the next question."""
        newer = self._start(self.chat())
        with self._starting:  # hung up while it started: it goes again
            old, self._newer = (newer, None) if self._over else (self._newer, newer)
        if old is not None:
            old.close()

    def _ask_agent(self, text: str):
        agent = self._ready()
        if agent is None:
            return None
        if agent.stale() and self._newer is None:
            threading.Thread(target=self._renew, name="codoh-call-agent", daemon=True).start()
        try:
            return agent.ask(text, self._acted)
        except Exception as e:
            log.info("The chat's agent couldn't answer on the call: %s", e)
            self._give_up(agent)
            return None

    def _give_up(self, agent) -> None:
        if agent is None:  # you hung up
            return
        self._no_agent.add(agent.of[0])
        agent.close()

    def _acted(self, action: str) -> str:
        """One ACTION line done: what to say about it ("" when it worked)."""
        verb = voice.the_verb(action)
        if verb not in VERBS:
            log.warning("Not something a call can do: %s", action[:200])
            return "" if verb.startswith(READ) else voice.UNKNOWN
        return self._act(action).said

    def _told(self, text: str, lead: list[str], answer) -> Iterator[str]:
        """The agent's sentences as they come; the quick AI's when it had nothing to say."""
        said: list[str] = []
        try:
            for sentence in lead:
                said.append(sentence)
                yield sentence
            for sentence in answer.sentences():
                said.append(sentence)
                yield sentence
            if len(said) == len(lead) and not answer.dropped and not answer.ignored:
                if answer.ok:  # only an ACTION line, and it worked
                    rest = ["Done."]
                else:
                    self._give_up(self._agent)
                    rest = sentences(self._ask_ai(text).text)
                for sentence in rest:
                    said.append(sentence)
                    yield sentence
        finally:
            if said or not answer.ignored:
                self._remember(text, " ".join(said))

    def _moved(self) -> str:
        """The new chat's title when the call moved to another chat since the last turn."""
        now = self.chat()
        before, self._on = self._on, now
        if not before or not now or before == now:
            return ""
        found = self.manager._chat(now) if hasattr(self.manager, "_chat") else None
        title = (found.data.get("title") if found is not None else "") or "that chat"
        return f'"{title}"'

    def _context(self) -> str:
        """The chat the call is about, whole (call_context), or Codoh's brief without one."""
        chat_id = self.chat()
        key_of = getattr(self.manager, "call_key", None)
        build = getattr(self.manager, "call_context", None)
        if not chat_id or not callable(key_of) or not callable(build):
            return ""
        try:
            key = key_of(chat_id)
            if key and key == self._kept[0]:
                return self._kept[1]
            context = build(chat_id)
        except Exception:
            log.exception("Couldn't gather the chat for the call")
            return ""
        self._kept = (key, context)
        return context

    def _quick(self, said: str) -> Reply | None:
        if self.after and ENOUGH.match(said) and not self._asked_here():
            return self._reply("", hang_up=True)
        if HANG_UP.match(said):
            return self._reply("Okay, talk to you later.", hang_up=True)
        if ALWAYS.match(said):
            return self._do("always")
        if STOP.match(said):
            return self._do("stop", "Stopped.")
        yes = ALLOW.match(said) and self._waiting() or YES.match(said) and self._asked_here()
        no = DENY.match(said) and self._waiting() or NO.match(said) and self._asked_here()
        if not yes and not no:
            return None
        item = voice.waiting(self.manager, self.chat())[1] or {}
        if item.get("tool") == voice.QUESTION:  # "Delete the old one too?" "Yes."
            return self._do(f"answer | {said}", "Okay, I told it.")
        return self._do("allow", "Allowed.") if yes else self._do("deny", "Okay, I said no.")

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
        return bool(self.manager.asking())

    def _asked_here(self) -> bool:
        """The call's chat waits for a yes or no, or the one Codoh asked about out loud: another
        chat's command is never allowed by a "yes" that was meant for something else."""
        asking = self.manager.asking()
        return self.chat() in asking or self.manager.asked_aloud in asking

    def _act(self, arg: str) -> voice.Result:
        about = self.chat()
        result = voice.act(self.manager, arg, by_phone=self.by_phone, chat=about)
        if result.show and result.chat and result.chat != about and not result.said:
            self.show(result.chat)
        return result

    def _do(self, verb: str, said: str = "") -> Reply:
        result = self._act(verb)
        return self._reply(result.said or result.done or said or "Done.")

    # ----- everything else -----

    def _prompt(self, text: str, file: str = "") -> str:
        context = self._context()
        if not context:
            try:
                context = self.manager.brief_for_abdoh()
            except Exception:
                log.debug("Couldn't brief the call", exc_info=True)
        talk = "\n".join(f"{who}: {words}" for who, words in self.turns)
        about = (
            "The chat the user is calling from, with everything in it (the conversation, the "
            "agent's replies and steps, and the code changes). Answer from it; if something "
            "isn't in it, say so plainly instead of guessing:\n"
            if self.chat()
            else "What Codoh's open chat is doing:\n"
        )
        room = f"{IN_THE_ROOM}\n" if self.after else ""
        read_note = (
            f"The file you asked to read:\n{file}\n\n"
            if file
            else "If the user asks about a file of this folder that isn't above, write only the "
            "line `ACTION: read | <its path>` and you'll get it.\n"
        )
        return (
            "You are Codoh, a coding assistant, talking with the user on a voice call. Speak the "
            "way people talk: at most two short sentences, no markdown, no lists, no code, no "
            "file paths read out in full.\n"
            f"What Codoh is doing: {status_words(self._state())}\n\n"
            f"{about}{context}\n\n{read_note}"
            f"{voice.wishes(self.manager)}\n\n{talk}\n{room}You: {text}\nCodoh:"
        )

    def _ask_ai(self, text: str) -> Reply:
        raw = self._raw(self._prompt(text))
        wanted = re.search(r"^\s*ACTION:\s*read\s*\|\s*(.+?)\s*$", raw, re.I | re.M)
        if wanted:  # it needs a file of the chat's folder: once, then it answers
            raw = self._raw(self._prompt(text, file=self._read(wanted.group(1))))
            raw = re.sub(r"^\s*ACTION:\s*read\b.*$", "", raw, flags=re.I | re.M)
        words, actions = [], []
        for line in raw.splitlines():
            match = re.match(r"\s*ACTION:\s*(.+)", line, re.I)
            if match:
                actions.append(match.group(1).strip())
            elif line.strip():
                words.append(line.strip())
        spoken = voice.spoken(" ".join(words), SPOKEN_MAX).strip()
        if self.after and (is_ignore(spoken) or not raw.strip()):
            return self._reply("")  # not meant for Codoh, or no answer to it: nothing is said
        actions = [a for a in actions if not a.lower().startswith(READ)]
        problems = []
        for action in actions:
            said = self._acted(action)
            if said:
                problems.append(said)
        if problems:
            spoken = f"{spoken} {' '.join(problems)}".strip()
        if not spoken:
            spoken = "Sorry, I didn't get an answer. Try again?" if not raw.strip() else "Done."
        return self._reply(spoken)

    def _raw(self, prompt: str) -> str:
        try:
            return str(self.ask(prompt, seconds=ASK_SECONDS) or "")
        except Exception:
            log.exception("The call's AI failed")
            return ""

    def _read(self, path: str) -> str:
        from codoh.engine import call_context

        found = self.manager._chat(self.chat()) if hasattr(self.manager, "_chat") else None
        if found is None:
            return "There's no chat open, so no folder to read from."
        return call_context.read(found.data.get("folder", ""), path)

"""Wake-up calls, the daemon's side (ABDOH_EPIC_26.md, story 344B): setting one by voice, text,
the window or the phone; a round (here it rings, calls your name, plays music or sings, and speaks;
the phone rings like a call); what your answer means; and what Abdoh does once you're up. When to
call is wakeup.py's."""

from __future__ import annotations

import logging
import re
import threading
import time
from datetime import datetime, timedelta

from abdoh import song, wakeup_words
from abdoh.audio.echo_text import own_words
from abdoh.commands.actions import ActionError
from abdoh.system_skills import Question, is_no
from abdoh.wakeup import (
    CHECKING,
    FILE,
    MUSIC,
    NAME,
    RING,
    SING,
    WakeUp,
    WakeUpError,
    WakeUps,
    checked,
)
from abdoh_core import awake

log = logging.getLogger(__name__)

LOUDNESS = 40  # percent: a round is never quieter than this ...
LOUDER = 10  # ... and each one is this much louder than the one before
AGAIN_SECONDS = 180.0  # a call set again this soon after another ...
NEARLY = timedelta(minutes=2)  # ... for about the same time is that one, corrected
ABOUT = timedelta(minutes=5)  # "cancel the one at 8" means the one at 8:03
ASKED_SECONDS = 60.0  # a plain "yes" answers "Are you up?" this long
OVERHEARD_SECONDS = 25.0  # ... and this long when it may be anybody's
FULL = 100
MUSIC_SECONDS = 25.0  # a video needs this long at most until it's heard: else Abdoh rings
SOUND_SECONDS = 3.0  # a song may be quiet this long and still be playing
TRY_MUSIC_SECONDS = 12.0  # "Try it" plays this much of the music
CHEERFUL = "happy upbeat morning music"  # when you didn't say what to play
TRY = "try"  # the id of a wake-up that's only being tried
LOCK_SECONDS = 25.0  # a round waits this long for a conversation that's going on
STEP_SECONDS = 180.0  # one thing done once you're up may take this long on the phone
USUAL_QUESTION = (
    "What should I do once you're up? Play music, tell you the weather and your day, just talk, "
    "or nothing?"
)
WAY_QUESTION = "How should I wake you: ring, call your name, play music, or sing?"
NAME_QUESTION = "What should I call you?"
NAME_UNKNOWN = "I don't know your name yet: what is it?"
NEEDS_NET = "Music needs the internet: if it can't play, I ring instead."
NOT_ON_PHONE = "On the phone I ring and speak: the music or the song is only on the computer."
# Round after round, less gentle
NAME_CALLS = ("{0}? {0}!", "{0}! Wake up, {0}!", "{0}, come on, up you get!",
              "{0}! {0}! {0}!")  # fmt: skip
_MY_NAME = re.compile(
    r"(?:(?:their|the user's|my) (?:first )?name is|(?:they are|they're|the user is) called"
    r"|call (?:them|the user|me)) (?P<name>[^\W\d][\w'’-]*)",
    re.I,
)
AWAKE_QUESTION = "Shall I keep it awake until then?"
NOT_EMERGENCIES = "One thing, said once: I'm not made for emergencies, so don't rely on me alone."
IPHONE = (
    "If the app is closed, your phone gets a notification each time instead of ringing. On silent, "
    "or in a Sleep or Do Not Disturb mode, it may make no sound."
)
STILL_UP = "Are you still up?"
ARE_YOU_UP = Question("Are you up?")
TALK = "Good morning, I just got up. Talk with me for a moment."
_TALK = re.compile(r"(?:just )?(?:talk|chat)(?: (?:to|with) me)?(?: a (?:bit|little))?")
_DAY = re.compile(r"(?:tell me )?(?:the )?weather(?: and (?:my|the) day)?")
_MODE = re.compile(
    r"(?:(?:turn on|start|switch to|activate|go to) )?(?:the |my )?(?P<name>.+?) mode(?: on)?"
)
_ASKS_FIRST = re.compile(
    r"\b(?:shut ?down|restart|reboot|hibernate|send|message|text|delete|post)\b", re.I
)
_ENOUGH = re.compile(
    r"(?:what|which|who|when|where|why|how|cancel|delete|stop|remind|set|open|is|are|do|does)\b"
)
_WAKE = r"wake ?up(?: call| alarm)?s?|wakeup(?: call)?s?"
_LIST = re.compile(
    rf"(?:what|which|show|list|read|do i have)\b.*\b(?:{_WAKE})\b.*"
    r"|(?:when|what time) (?:will|do|are) you (?:wake|waking|call|calling) me(?: up)?(?: .*)?"
)
_SET_FOR = re.compile(r"what(?:s| is| have i| do i have) set for (?P<day>today|tomorrow)")
_CANCEL = re.compile(
    rf"(?:cancel|delete|remove|clear|turn off) (?:(?P<all>all)(?: of)? )?(?:my |the )*"
    rf"(?P<which>.*?) ?(?:{_WAKE})(?: (?:for|at) (?P<at>.+))?"
    r"|(?:do ?nt|do not|no need to) (?:wake|call) me(?: up)?(?P<skip> tomorrow| today)?"
    r"(?: anymore)?"
)
_SKIP = re.compile(
    rf"skip (?:the |my )?(?:(?:tomorrow|today)s? |next )?(?:{_WAKE})(?: (?:tomorrow|today))?"
)


class WakeCalls:
    def __init__(self, daemon, path=None, now=datetime.now, power=None, sleep=awake) -> None:
        self.daemon = daemon
        self._now = now
        self._sleep = sleep  # when this computer sleeps (abdoh_core.awake, or a fake)
        self.store = WakeUps(
            path or daemon.cfg.app_dir / FILE,
            self.ring,
            self._over,
            self._gave_up,
            lambda: daemon.bus.emit("wakeups", None),
            now=now,
            power=power,
        )
        self._asked = float("-inf")  # when "Are you up?" was asked last
        self._set_last = ("", float("-inf"))  # the call set last in words, and when
        self._doing_then = False  # what you wanted once you're up is being done
        self._asked_in: tuple | None = None  # the round it was asked in: once is enough
        self._rings_here = ""  # the call that rings (also) on this computer: it listens for it
        self._ringing = False  # this computer is making itself heard right now
        calling = self.store.calling()
        self._music = calling is not None and calling.how == MUSIC  # it plays for the call
        self._settled = threading.Event()  # clear: the music was started and isn't heard yet
        self._settled.set()
        self._trying: WakeUp | None = None
        self._sung: tuple | None = None  # (what, the song), made once
        self._told_call: dict | None = None  # the call as the window and the phones show it

    # ----- setting one -----

    def _phones(self) -> tuple[list[str], list[str]]:
        """The paired phones a call reaches, and of those the ones that also get it closed."""
        service = self.daemon.phone
        if service is None:
            return [], []
        try:
            phones = service.hub.reachable_phones()
            return phones, [p for p in phones if service.push.has(p)]
        except Exception:
            log.exception("Couldn't look for the phones")
            return [], []

    def _modes(self) -> list[str]:
        modes = getattr(self.daemon, "modes", None)
        return list(modes.names()) if modes is not None else []

    def check_steps(self, steps: list[str]) -> list[str]:
        """What to say about them now, not at 7 in the morning. Raises WakeUpError for one that
        can't be done."""
        notes = []
        cfg = getattr(self.daemon, "cfg", None)
        no_ai = getattr(getattr(cfg, "claude", None), "backend", "auto") == "off"
        for step in steps:
            said = wakeup_words.normalize(step)
            mode = _MODE.fullmatch(said)
            if mode and mode["name"] not in ("normal", "control"):
                names = self._modes()
                if mode["name"] not in [wakeup_words.normalize(n) for n in names]:
                    there = f" You have: {', '.join(names)}." if names else ""
                    raise WakeUpError(f"There's no mode called {mode['name']}.{there}")
            if no_ai and (_DAY.fullmatch(said) or _TALK.fullmatch(said)):
                raise WakeUpError("That needs an AI, and it's turned off in Settings.")
            if _ASKS_FIRST.search(step):
                notes.append(f"I'll still ask for your yes before “{step}”.")
        return notes

    def _checks(self, item: WakeUp) -> tuple[list[str], bool]:
        """What could keep this call from being heard, and whether the computer would sleep."""
        notes: list[str] = []
        phones, closed = self._phones()
        if item.where == "phone" and not phones:
            raise WakeUpError(
                "I can't reach a phone: pair one in Settings → Phone, with its notifications on."
            )
        if item.where != "computer" and phones:
            if not closed:
                notes.append("Your phone's notifications are off, so it only rings while the app "
                             "is open there.")  # fmt: skip
            elif item.where == "phone" or self.store.tell_once("phone"):
                notes.append(IPHONE)
        computer = getattr(self.daemon.router, "computer", None)
        battery = None
        try:
            battery = computer.battery() if computer is not None else None
        except Exception:
            log.debug("Couldn't read the battery", exc_info=True)
        plugged = battery is None or battery[1]
        wait = (item.when - self._now()).total_seconds()
        if not plugged and wait > 1800:
            notes.append("This computer runs on its battery now: plug it in.")
        if item.how in (MUSIC, SING) and item.where != "computer" and phones:
            if item.where == "phone" or self.store.tell_once("not on phone"):
                notes.append(NOT_ON_PHONE)
        if item.how == MUSIC and item.where != "phone" and self.store.tell_once("music"):
            notes.append(NEEDS_NET)
        after = self._sleep.sleep_after(plugged)
        sleeps = bool(after and wait > after and not item.awake)
        if sleeps:
            notes.append(f"This computer goes to sleep after {_length(after)} without use.")
        if item.where != "phone" and computer is not None:
            try:
                quiet = computer.muted() or computer.volume() < LOUDNESS
                if quiet:
                    notes.append("The sound is off or low: I'll turn it up for the call and back "
                                 "afterwards.")  # fmt: skip
            except ActionError:
                notes.append("I can't find any speakers on this computer right now.")
            except Exception:
                log.debug("Couldn't read the volume", exc_info=True)
        return notes, sleeps

    def set(self, fields: dict) -> str:
        """Set one: what to say, with the few questions there are the first time."""
        if self._doing_then:  # or it would call again and again
            raise WakeUpError("What I do once you're up can't set another wake-up call.")
        fields = self._named(fields)
        way = "how" in fields or bool(fields.get("text"))
        ask_way = not way and self.store.way is None
        if not way:
            fields = {**(self.store.way or {}), **fields}
        known = "then" in fields or bool(fields.get("text"))
        if not known and self.store.usual is not None:
            fields["then"] = self.store.usual
        try:
            asks = self.check_steps(fields.get("then") or [])
        except WakeUpError:
            if known:
                raise
            fields["then"], self.store.usual, asks = [], None, []  # the usual is gone: ask again
        ask_then = not known and self.store.usual is None
        # In words "7 in the morning" is right away tomorrow's; everything is checked first
        item = self.store.add(**fields)
        try:
            notes, sleeps = self._checks(item)
        except WakeUpError:
            self.store.cancel(item.id)
            raise
        before = self._instead_of(item)
        if known and "then" in fields and not item.text:
            self.store.remember_usual(item.then)
        if way and not item.text:
            self.store.remember_way(item)
        said = [f"Okay, I'll call you {self._when(item)} until you answer{_way_text(item)}"
                + (f": {item.text}." if item.text else ".")]  # fmt: skip
        if item.then:
            said.append(f"Once you're up: {'; '.join(item.then)}.")
        if before:
            said.append(before)
        said += asks + notes
        if self.store.tell_once("emergencies"):
            said.append(NOT_EMERGENCIES)
        ask_name = item.how == NAME and not self.name()
        questions = ([self._ask_awake] * sleeps + [self._ask_way] * ask_way
                     + [self._ask_name] * ask_name + [self._ask_then] * ask_then)  # fmt: skip
        return self._ask_next(" ".join(said), item.id, questions)

    def _instead_of(self, item: WakeUp) -> str:
        """One set a moment ago for about the same time was this one: it goes. What to say."""
        key, at = self._set_last
        self._set_last = (item.id, time.monotonic())
        last = next((i for i in self.store.all() if i.id == key), None)
        if last is None or time.monotonic() - at > AGAIN_SECONDS:
            return ""
        if (last.days, last.text) != (item.days, item.text) or abs(last.when - item.when) > NEARLY:
            return ""
        when = self._when(last)
        self.store.cancel(last.id)
        return "" if when == self._when(item) else f"That's instead of the one {when}."

    def _named(self, fields: dict) -> dict:
        """Without the name in it: that's kept for every call."""
        fields = dict(fields)
        name = str(fields.pop("name", "") or "").strip()
        if name:
            self.store.remember_name(name if name != name.lower() else name.title())
        return fields

    def name(self) -> str:
        """What to call you: as you said it here, or as Abdoh remembers you. "" = not known."""
        if self.store.name:
            return self.store.name
        from abdoh.memory import Memory, MemoryChangeError

        try:
            for entry in Memory(self.daemon.cfg.app_dir / "memory.yaml").entries():
                if entry.kind == "fact" and (found := _MY_NAME.match(entry.text)):
                    return found["name"]
        except (MemoryChangeError, OSError):
            log.debug("Couldn't look for your name", exc_info=True)
        return ""

    def _when(self, item: WakeUp) -> str:
        return wakeup_words.when_text(item.when, item.days, self._now())

    def _ask_next(self, said: str, key: str, questions: list) -> str:
        if not questions:
            return said
        return Question(f"{said} {questions[0](key, questions[1:])}".strip())

    def _ask_awake(self, key: str, more: list) -> str:
        def yes() -> str:
            try:
                self.store.change(key, awake=True)
            except WakeUpError as e:
                return str(e)
            return self._ask_next("Okay, it stays awake. Leave the lid open.", key, more)

        no = (is_no, lambda: self._ask_next("Okay.", key, more))
        self.daemon.router.ask_first(yes, AWAKE_QUESTION, (no,))
        return AWAKE_QUESTION

    def _ask_way(self, key: str, more: list) -> str:
        heard = []

        def answers(request: str) -> bool:
            heard[:] = [request]
            return self._answers(request)

        def keep() -> str:
            way = (
                {"how": RING} if self._no(heard[0]) else wakeup_words.read_way(heard[0], True) or {}
            )
            try:
                item = self.store.change(key, **{"how": RING, **self._named(way)})
            except WakeUpError as e:
                return str(e)
            self.store.remember_way(item)
            left = self._still_to_ask(more)
            ask = [self._ask_name] * (item.how == NAME and not self.name())
            said = _way_text(item).lstrip(", ") or "I'll ring"
            return self._ask_next(f"Okay: {said}.", key, [*ask, *left])

        self.daemon.router.ask_first(
            lambda: Question(self._ask_way(key, more)), WAY_QUESTION, ((answers, keep),)
        )
        return WAY_QUESTION

    def _words_said(self) -> str:
        return self.daemon.router.answer_words

    def _answers(self, request: str) -> bool:
        """It's about the question, not something else you want."""
        if wakeup_words.no_questions(self._words_said()):
            return True
        return bool(request) and not _ENOUGH.match(request)

    def _no(self, request: str) -> bool:
        said = self._words_said()
        return is_no(request) or wakeup_words.is_nothing(said) or wakeup_words.no_questions(said)

    def _still_to_ask(self, questions: list) -> list:
        """The questions that are left: none after "don't ask more questions", now or next time."""
        if not wakeup_words.no_questions(self._words_said()):
            return questions
        if self.store.usual is None:
            self.store.remember_usual([])
        return []

    def _ask_name(self, key: str, more: list, question: str = NAME_QUESTION) -> str:
        heard = []

        def answers(request: str) -> bool:
            heard[:] = [request, wakeup_words.name_in(self._words_said())]
            return self._answers(request) and (heard[1] is not None or self._no(request))

        def keep() -> str:
            left = self._still_to_ask(more)
            if self._no(heard[0]) or (not heard[1] and question == NAME_UNKNOWN):
                return self._ask_next("Okay, without a name.", key, left)
            if not heard[1]:  # "just call my name"
                return Question(self._ask_name(key, more, NAME_UNKNOWN))
            self._named({"name": heard[1]})
            return self._ask_next(f"Okay, {self.name()}.", key, left)

        self.daemon.router.ask_first(
            lambda: Question(self._ask_name(key, more, question)), question, ((answers, keep),)
        )
        return question

    def _ask_then(self, key: str, more: list) -> str:
        heard = []

        def answers(request: str) -> bool:
            heard[:] = [request]
            return self._answers(request)

        def keep() -> str:
            no = self._no(heard[0]) or wakeup_words.name_in(self._words_said()) == ""
            steps = [] if no else wakeup_words.steps_of(heard[0])  # ("just call my name")
            try:
                notes = self.check_steps(steps)
                self.store.change(key, then=steps)
            except WakeUpError as e:
                return Question(f"{e} {self._ask_then(key, more)}")
            self.store.remember_usual(steps)
            said = f"Okay: {'; '.join(steps)}." if steps else "Okay, just the call."
            return self._ask_next(" ".join([said, *notes]), key, self._still_to_ask(more))

        self.daemon.router.ask_first(
            lambda: Question(self._ask_then(key, more)), USUAL_QUESTION, ((answers, keep),)
        )
        return USUAL_QUESTION

    # ----- by voice or text, without an AI -----

    def request(self, request: str, original: str) -> str | None:
        """What was asked about wake-up calls (`request`: normalized), or None: not about them."""
        now = self._now()
        try:
            if (fields := wakeup_words.read_request(original, now)) is not None:
                return self.set(fields)
            if (way := wakeup_words.read_way_only(original)) is not None:
                return self._from_now(way)
            if _SKIP.fullmatch(request):
                return self._skip(self.store.all())
            if found := _CANCEL.fullmatch(request):
                return self._cancel_in_words(found)
        except WakeUpError as e:
            return str(e)
        if _LIST.fullmatch(request):
            return self.listed()
        if found := _SET_FOR.fullmatch(request):
            return self._set_for(found["day"], now)
        return None

    def _from_now(self, way: dict) -> str:
        """ "From now on wake me with music": the ones that are set, and those to come."""
        way = self._named(way)
        mine = [i for i in self.store.all() if not i.text]
        for item in mine:
            self.store.change(item.id, **way)
        like = WakeUp("", "", **{**(self.store.way or {}), **checked(way, self._now())})
        self.store.remember_way(like)
        said = f"Okay, that's how I'll wake you: {_way_text(like).lstrip(', ') or 'I ring'}."
        ask = [self._ask_name] * (like.how == NAME and not self.name())
        return self._ask_next(said, "", ask)

    def reminder(self, when: datetime, what: str) -> str:
        """ "Remind me to take my pills at 9, and don't let go"."""
        return self.set({"at": when, "text": what})

    def _find(self, words: str) -> list[WakeUp]:
        """The ones these words name: a time, a day, or what it's for."""
        items = self.store.all()
        said = wakeup_words.normalize(words)
        if not said or said in ("it", "that", "this", "all", "next", "the next one"):
            on = self.store.calling()
            return [on] if on is not None and said != "all" else items
        days, left = wakeup_words.read_days(said)
        at = wakeup_words.read_when(left, self._now()) if left else None
        if at is not None:
            clock = [i for i in items if (i.when.hour, i.when.minute) == (at.hour, at.minute)]
            return clock or [i for i in sorted(items, key=lambda i: _apart(i.when, at))
                             if _apart(i.when, at) <= ABOUT][:1]  # fmt: skip
        if days:
            return [i for i in items if i.days == days]
        wanted = set(said.split())
        return [i for i in items if wanted <= set(wakeup_words.normalize(i.text).split())]

    def _one(self, words: str) -> WakeUp:
        found = self._find(words)
        if not found:
            raise WakeUpError("There's no wake-up call like that." if self.store.all()
                              else "There's no wake-up call set.")  # fmt: skip
        if len(found) > 1:
            raise WakeUpError(f"Which one? {self._list(found)}.")
        return found[0]

    def _cancel_in_words(self, found) -> str | None:
        items = self.store.all()
        if not items:
            return "There's no wake-up call set."
        if found["skip"]:  # "don't wake me tomorrow": one that repeats goes on the day after
            return self._skip(items, found["skip"].strip())
        if found["all"]:
            count = self.store.cancel_all()
            return f"{count} wake-up call{'s' * (count != 1)} cancelled."
        item = self._one(found["at"] or found["which"] or "")
        said = self._when(item)
        self.store.cancel(item.id)
        return f"The wake-up call {said} is cancelled."

    def _skip(self, items: list[WakeUp], day: str = "") -> str:
        if not items:
            return "There's no wake-up call set."
        first = items[0]
        days = (first.when.date() - self._now().date()).days
        if day and days > (day == "tomorrow"):
            return f"There's none {day}. The next is {self._when(first)}."
        if not first.days:
            self.store.cancel(first.id)
            return "Okay, that wake-up call is cancelled."
        return self._skipped(self.store.skip(first.id))

    def _skipped(self, item: WakeUp) -> str:
        when = wakeup_words.when_text(item.when, [], self._now())
        return f"Okay, I'll skip that one. The next is {when}."

    def _list(self, items: list[WakeUp]) -> str:
        return "; ".join(self._when(i) + (f", {i.text}" if i.text else "") for i in items[:6])

    def listed(self) -> str:
        items = self.store.all()
        if not items:
            return "There's no wake-up call set."
        return f"I'll call you {self._list(items)}."

    def _set_for(self, day: str, now: datetime) -> str:
        from abdoh.desk import clock_text

        said = []
        for item in self.daemon.alarms():
            at = datetime.fromtimestamp(item["at"])
            if (at.date() - now.date()).days == (day == "tomorrow"):
                what = item["text"] or "wake-up call"
                said.append(f"{what} at {clock_text(at, at)}")
        return f"{day.capitalize()}: {'; '.join(said)}." if said else f"Nothing is set for {day}."

    # ----- the AI, the window and the phone -----

    def action(self, line: str) -> tuple[bool, str]:
        """ACTION wake_up: (done, what to say)."""
        verb, _, rest = line.strip().partition("|")
        verb = verb.strip().lower()
        try:
            if verb in ("cancel", "delete", "stop"):
                if rest.strip().lower() == "all":
                    self.store.cancel_all()
                else:
                    self.store.cancel(self._one(rest).id)
                return True, ""
            if verb == "skip":
                return True, self._skipped(self.store.skip(self._one(rest).id))
            if verb == "change":
                which, _, fields = rest.partition("|")
                item = self._one(which)
                given = self._named(wakeup_words.read_line(fields.strip(), self._now()))
                notes = self.check_steps(given.get("then") or [])
                self.store.change(item.id, **given)
                return True, " ".join(notes)
            return True, self.set(wakeup_words.read_line(line, self._now()))
        except WakeUpError as e:
            return False, str(e)

    def note(self) -> list[str]:
        """The wake-ups that are set, for the AI."""
        return [f"wake-up call {self._when(i)}" + (f' for "{i.text}"' if i.text else "")
                for i in self.store.all()[:20]]  # fmt: skip

    def view(self) -> dict:
        phones, _ = self._phones()
        return {"items": self.store.items(), "usual": self.store.usual, "phones": len(phones),
                "way": self.store.way, "name": self.name(), "trying": self._trying is not None,
                "calling": self._told_call}  # fmt: skip

    def save(self, key: str, fields: dict) -> dict:
        """From the window or the phone's form: {ok, said} or {ok: False, error}."""
        try:
            given = self._named(fields or {})
            if given.get("how") == NAME and not self.name():
                raise WakeUpError("Tell me what to call you.")
            if given.get("clock"):  # a time field: "07:00", the next one there is
                clock = datetime.strptime(str(given.pop("clock")), "%H:%M")
                given["at"] = wakeup_words.next_clock(clock, self._now())
            notes = self.check_steps(given.get("then") or [])
            if key:
                item = self.store.change(key, **given)
            else:
                item = self.store.add(**given)
            try:
                more, sleeps = self._checks(item)
            except WakeUpError:
                if not key:
                    self.store.cancel(item.id)
                raise
        except (WakeUpError, ValueError) as e:
            said = str(e) if isinstance(e, WakeUpError) else "Choose a time."
            return {"ok": False, "error": said}
        if "then" in given and not item.text:
            self.store.remember_usual(item.then)
        if "how" in given and not item.text:
            self.store.remember_way(item)
        if self.store.tell_once("emergencies"):
            more.append(NOT_EMERGENCIES)
        return {"ok": True, "id": item.id, "said": f"I'll call you {self._when(item)}.",
                "notes": notes + more, "sleeps": sleeps}  # fmt: skip

    def do(self, what: str, key: str = "", fields: dict | None = None, phone: str = "") -> dict:
        """The window's and the phone's buttons."""
        if what == "list":
            return {"ok": True, **self.view()}
        if what == "save":
            return self.save(key, fields or {})
        try:
            if what == "cancel":
                return {"ok": self.store.cancel(key)}
            if what == "skip":
                return {"ok": True, "said": self._skipped(self.store.skip(key))}
            if what == "try":
                return self.try_out(fields or {})
            if what == "quiet":
                return {"ok": self._stop_trying()}
            if what == "up":
                return {"ok": self.up(phone)}
            if what == "snooze":
                return {"ok": self.store.snooze()}
            if what == "hold" and self.store.calling() is not None:  # Answer, on the phone
                self.store.hold()
                self._asked = time.monotonic()
                self._over()
                return {"ok": True}
        except WakeUpError as e:
            return {"ok": False, "error": str(e)}
        return {"ok": False, "error": "It isn't calling any more."}

    # ----- a round -----

    def ring(self, item: WakeUp) -> None:
        """One round: every place at once. The phone first: it needs no waiting."""
        if self._stop_trying():  # the real one comes first
            ends = time.monotonic() + 5
            while self._trying is not None and time.monotonic() < ends:
                time.sleep(0.05)
        self._asked = time.monotonic() if item.state == CHECKING else float("-inf")
        text = self._words(item)
        call = {"id": item.id, "text": text, "snooze": item.snooze, "round": item.round,
                "check": item.state == CHECKING, "title": item.text or "Wake-up call"}  # fmt: skip
        self._told_call = call
        self.daemon.bus.emit("wake_call", call)
        if item.where != "computer":
            self.daemon.bus.emit("phone_wake", call)
        if item.round == 1:
            self.daemon.bus.emit("history", f"Abdoh: {text}")
        here = item.where != "phone" or not self._phones()[0]  # no phone after all: ring here
        self._rings_here = item.id if here else ""
        if here:
            self._here(item, self._words(item, aloud=True))

    def _words(self, item: WakeUp, aloud: bool = False) -> str:
        """What it says. `aloud`: without the answers in it, which the microphone would hear in
        Abdoh's own voice."""
        from abdoh.desk import clock_text

        now = self._now()
        if item.state == CHECKING:
            return STILL_UP
        answer = "Say “okay, done”" if item.text else "Say “I'm up”"
        answer += ", or “ten more minutes”." if item.snooze else "."
        if aloud:
            answer = "Tell me when you've finished" if item.text else "Tell me once you're awake"
            answer += ", or ask me for more time." if item.snooze else "."
        name = self.name() if item.how != RING else ""
        hello = "Good morning! " if 4 <= now.hour < 12 and not item.text else ""
        if name and item.how == NAME:
            nth = 0 if item.text else min(max(item.round, 1), len(NAME_CALLS)) - 1
            hello = f"{NAME_CALLS[nth].format(name)} {hello}"
        elif name:
            hello = hello.replace("!", f", {name}!") or f"{name}! "
        what = item.say or item.text or "Time to get up"
        what = what[:1].upper() + what[1:]
        end = "" if what[-1] in ".!?" else "."
        return f"{hello}It's {clock_text(now, now)}. {what}{end} {answer}"

    def _wanted(self, item: WakeUp) -> bool:
        """This round goes on: it wasn't answered or stopped meanwhile."""
        return self._trying is item if item.id == TRY else self.store.still(item)

    def _here(self, item: WakeUp, text: str) -> None:
        """A round on this computer, the way you chose. What can't be done rings instead."""
        how = RING if item.state == CHECKING else item.how
        sung = None
        if how == MUSIC:
            if not self._play(item):
                how = RING
            elif item.round <= 1:
                return  # the music alone first; from the second round on Abdoh speaks too
        elif how == NAME and not self.name():
            how = RING
        elif how == SING:
            sung = self._song(item)
            how = SING if sung is not None else RING
        ends = time.monotonic() + LOCK_SECONDS  # you're saying something: not over you
        while self.daemon._recording and time.monotonic() < ends:
            if self.daemon.stop_event.wait(0.1):
                return
        self._ring_here(item, text, how, sung)

    def _song(self, item: WakeUp) -> tuple | None:
        """The song in Abdoh's voice, or None: this voice can't be made to sing (the Windows
        voice, or one in the cloud)."""
        speaker = self.daemon.speaker
        prepare = getattr(speaker, "prepare", None)
        if not callable(prepare) or not callable(getattr(speaker, "play_prepared", None)):
            return None
        lines = song.verse(self.name(), item.say)
        if self._sung is None or self._sung[0] != lines:
            try:
                made = song.sing(lines, prepare)
            except Exception:
                log.exception("Couldn't make the song")
                made = None
            if made is None:
                return None
            self._sung = lines, made
        return self._sung[1]

    def _sounds(self, seconds: float = 0.0) -> bool:
        """Something plays on this computer (a song may be quiet for a moment)."""
        ends = time.monotonic() + seconds
        while True:
            try:
                if self.daemon.router.computer.others_sound():
                    return True
            except Exception:
                log.debug("Couldn't tell whether the music plays", exc_info=True)
                return False
            if time.monotonic() >= ends or self.daemon.stop_event.wait(0.3):
                return False

    def _play(self, item: WakeUp) -> bool:
        """The music plays, as loud as this round is: True once it's heard."""
        computer = getattr(self.daemon.router, "computer", None)
        if computer is None:
            return False
        if self._music:
            self.daemon._unduck_unless_listening()  # paused since the last round, for your answer
        self._louder(item)
        if self._music and self._sounds(SOUND_SECONDS):
            return True
        self._settled.clear()
        try:
            what = item.music or CHEERFUL
            if re.match(r"https?://", what):
                computer.open_url(what)
            elif computer.play_youtube(what):
                log.info("No video to wake you with")
                return False
            self._music = True
            ends = time.monotonic() + MUSIC_SECONDS
            while not (heard := self._sounds()) and time.monotonic() < ends:
                if self.daemon.stop_event.wait(0.3):
                    return False
            if not self._wanted(item):  # answered while it was loading: it's stopped now
                self._music = True
                self._stop_music()
                self._quieter()
                return True
            if not heard:
                log.info("The music isn't heard: ringing instead")
            return heard
        except Exception:
            log.warning("Couldn't play the music", exc_info=True)
            return False
        finally:
            self._settled.set()

    def _stop_music(self) -> None:
        """Pause what was played for the call. Play/Pause would start a silent player: only when
        it's heard, or when it's paused already for the conversation (then it stays paused)."""
        if not self._music:
            return
        self._music = False
        ducker = self.daemon.ducker
        try:
            if getattr(ducker, "paused_media", False) or self._sounds(0.6):
                self.daemon.router.computer.media("play_pause")
        except Exception:
            log.warning("Couldn't stop the music", exc_info=True)

    def _hush(self) -> None:
        """The music makes room for Abdoh's words and your answer."""
        ducker, cfg = self.daemon.ducker, self.daemon.cfg
        if ducker is None:
            return
        try:
            if getattr(ducker, "supports_actions", False):
                action = cfg.wake_media_action
                ducker.duck(cfg.duck_percent, call_action=cfg.wake_call_action,
                            media_action="duck" if action == "nothing" else action)  # fmt: skip
            else:
                ducker.duck(cfg.duck_percent)
        except Exception:
            log.exception("Couldn't lower the music")

    # ----- trying it -----

    def try_out(self, fields: dict) -> dict:
        """One round now, on this computer, to hear what it's like."""
        if self._trying is not None or self.calling():
            return {"ok": False, "error": "It's calling already."}
        fields = {k: v for k, v in fields.items() if k in ("how", "music", "say", "loud", "name")}
        given = checked(self._named(fields), self._now())
        item = WakeUp(TRY, self._now().isoformat(timespec="seconds"), round=1, **given)
        self._trying = item
        threading.Thread(target=self._try, args=(item,), daemon=True, name="abdoh-try").start()
        return {"ok": True}

    def _try(self, item: WakeUp) -> None:
        try:
            self._here(item, self._words(item, aloud=True))
            if self._music:
                ends = time.monotonic() + TRY_MUSIC_SECONDS
                while self._wanted(item) and time.monotonic() < ends:
                    if self.daemon.stop_event.wait(0.1):
                        break
        except Exception:
            log.exception("Couldn't try the wake-up call")
        finally:
            self._stop_music()
            self._quieter()
            self._trying = None

    def _stop_trying(self) -> bool:
        if self._trying is None:
            return False
        self._trying = WakeUp(TRY, "")  # another one: _wanted() says no
        if self._ringing:
            self.daemon._interrupted.set()
            self.daemon.speaker.stop()
        return True

    # ----- the ringing -----

    def _ring_here(self, item: WakeUp, text: str, how: str = RING, sung=None) -> None:
        daemon = self.daemon
        if not daemon._handle_lock.acquire(timeout=LOCK_SECONDS):
            log.info("A conversation is going on: this round only shows")
            return
        try:
            if not self._wanted(item):
                return
            daemon._interrupted.clear()
            daemon._floor.set()
            self._ringing = True
            self._louder(item)
            if how == RING and not self._alarm(item, 1 if item.state == CHECKING else 2):
                return
            if how == NAME:
                daemon.earcons.play("notice")
                daemon.stop_event.wait(daemon.ALARM_SECONDS)
            elif how == MUSIC:
                self._hush()
            elif how == SING:
                daemon._speak(" ".join(song.verse(self.name(), item.say)), sung, always=True)
            if not self._wanted(item):
                return
            always = how != RING or bool(item.say)  # you chose words: also with voice replies off
            said = daemon._speak(text, always=always)
            if always and not said and self._wanted(item):
                self._alarm(item, 2)  # no voice at all: never a silent call
        finally:
            self._ringing = False
            wanted = self._wanted(item)
            if how != MUSIC or not wanted:  # music stays loud until you're up
                self._quieter()
            daemon._handle_lock.release()
        listens = wanted and item.id != TRY and not daemon.listen_error
        if how != MUSIC or not listens:  # (the music comes back once you've had your turn)
            daemon._unduck_unless_listening()
        daemon._status_idle()
        if listens:
            daemon._listen_now.set()  # your answer, without the wake word
            if not self._wanted(item):  # you gave it over the last words
                daemon._listen_now.clear()

    def _alarm(self, item: WakeUp, times: int) -> bool:
        """The alarm sound, even when voice replies are off. False: stopped meanwhile."""
        for _ in range(times):
            self.daemon.earcons.play("alarm")
            self.daemon.stop_event.wait(self.daemon.ALARM_SECONDS)
            if not self._wanted(item):
                return False
        return True

    def _louder(self, item: WakeUp) -> None:
        """The speakers for this round. What they were before is kept until the call is quiet."""
        computer = getattr(self.daemon.router, "computer", None)
        if computer is None:
            return
        try:
            volume, muted, _ = self.store.louder or (computer.volume(), computer.muted(), 0)
            loud = min(FULL, max(0 if muted else volume, LOUDNESS) + LOUDER * (item.round - 1))
            loud = FULL if item.loud else loud
            self.store.keep_louder([volume, muted, loud])
            computer.set_volume(loud)
        except Exception:
            log.warning("Couldn't turn the sound up for the wake-up call", exc_info=True)

    def _quieter(self) -> None:
        """As loud as it was, unless you changed it meanwhile."""
        if self.store.louder is None:
            return
        computer = self.daemon.router.computer
        volume, muted, loud = self.store.louder
        self.store.keep_louder(None)
        try:
            if abs(computer.volume() - loud) <= 2:
                computer.set_volume(volume)
                if muted:
                    computer.set_muted(True)
        except Exception:
            log.warning("Couldn't put the volume back", exc_info=True)

    def _over(self) -> None:
        """The call is answered, snoozed or cancelled: every place stops ringing."""
        self._told_call = None
        self.daemon.bus.emit("wake_call", None)
        self.daemon.bus.emit("phone_wake", None)
        self.daemon._listen_now.clear()  # no more listening for an answer
        if self._ringing:
            self.daemon._interrupted.set()
            self.daemon.speaker.stop()
        self._stop_music()
        if not self._ringing:  # (a round that's on puts the volume back itself)
            self._quieter()

    def _gave_up(self, item: WakeUp, why: str) -> None:
        from abdoh.desk import clock_text

        what = f" ({item.text})" if item.text else ""
        at = clock_text(item.when, item.when)
        if why == "missed":
            text = f"I missed your {at} wake-up call{what}: this computer was asleep or I was off."
            self.daemon.say_later(text, sound="notice")
        else:
            text = f"I called you at {at}{what} for {item.give_up} minutes and got no answer."
            self.daemon.bus.emit("history", f"Abdoh: {text}")
        if item.where != "computer":
            self.daemon.bus.emit("phone_notify", {"title": "Abdoh", "text": text, "note": False})

    # ----- your answer -----

    def calling(self) -> bool:
        return self.store.calling() is not None

    def listens(self) -> bool:
        """This computer listens for your answer, all the time until there is one."""
        item = self.store.calling()
        return item is not None and item.id == self._rings_here

    def answers(self, text: str) -> bool:
        """What was heard while it calls clearly is an answer to it, whoever else is talking."""
        item = self.store.calling()
        if item is None:
            return False
        asked = time.monotonic() - self._asked < OVERHEARD_SECONDS
        meant, _ = wakeup_words.meant(text, asked, bool(item.text))
        clear = (wakeup_words.UP, wakeup_words.LATER) + (wakeup_words.NOT_UP,) * asked
        return meant in clear

    def answers_over(self, text: str) -> bool:
        """The same over Abdoh's own voice: not when it's your own words, which it says to wake
        you ("Stop sleeping!")."""
        item = self.store.calling()
        own = [t for t in (item.say, item.text) if t] if item is not None else []
        return self.answers(text) and not own_words(text, own)

    def heard(self, text: str, voice=False, phone="", woken=False, spoken=False) -> str | None:
        """Something was said or typed while it calls: the reply, or None (nothing's calling, or
        you're up and asked for something: that's answered as usual)."""
        from abdoh.brief import ASK

        item = self.store.calling()
        if item is None or text == ASK:
            return None
        asked = time.monotonic() - self._asked < ASKED_SECONDS
        meant, minutes = wakeup_words.meant(text, asked, bool(item.text))
        if meant == wakeup_words.UP:
            said = self._hello(item)  # (before it ends: then it isn't this call any more)
            self.up(phone, hello=False)
            return said
        if meant == wakeup_words.LATER:
            if self.store.snooze(minutes):
                return f"Okay, {minutes:g} more minute{'s' * (minutes != 1)}."
            self._asked = time.monotonic()
            return Question("You said no snooze. Are you up?")
        if meant == wakeup_words.NOT_UP:
            return "Okay, I'll call again in a moment."
        cancel = _CANCEL.fullmatch(wakeup_words.normalize(text.replace("’", "'")))
        if cancel and any(cancel.groupdict().values()):
            return None  # all of them, or another one: done as usual
        if cancel:
            self.store.cancel(item.id) if not item.days else self.store.skip(item.id)
            return "Okay, I stopped."
        words = len(text.split())
        if (not voice and not spoken) or (phone and words >= 2) or (woken and words >= 3):
            self.up(phone, hello=False)  # you type, or talk with Abdoh by name: you're up
            return None
        if voice and self._asked_in == (item.id, item.round):
            return ""  # the television, maybe: it listens on, and asks again next time
        self._asked, self._asked_in = time.monotonic(), (item.id, item.round)
        return ARE_YOU_UP

    def _hello(self, item: WakeUp) -> str:
        if item.state == CHECKING or item.text:
            return "Good."
        check = " I'll ask once more in five minutes." if item.check else ""
        return ("Good morning!" if 4 <= self._now().hour < 12 else "Good.") + check

    def up(self, phone: str = "", hello: bool = True) -> bool:
        """You're up: it stops everywhere, and does what you wanted then."""
        item = self.store.calling()
        if item is None:
            return False
        words = self._hello(item) if hello else ""
        steps = [s for each in self.store.answered() for s in each.then]
        if steps or (words and not phone):
            threading.Thread(target=self._then, args=(words, steps, phone), daemon=True,
                             name="abdoh-wake-up").start()  # fmt: skip
        return True

    def _then(self, words: str, steps: list[str], phone: str) -> None:
        if words and not phone:
            with self.daemon._handle_lock:  # first of all, before what comes next
                self.daemon._interrupted.clear()
                self.daemon.say(words)
        self._settled.wait(MUSIC_SECONDS)  # its music, still loading, isn't to stop what's next
        for step in steps:
            if wakeup_words.is_nothing(step):  # kept from an answer it didn't understand once
                continue
            said = wakeup_words.normalize(step)
            if _TALK.fullmatch(said):
                step = TALK
            elif _DAY.fullmatch(said):
                step = "Tell me the weather and what's on my calendar today"
            try:
                self._doing_then = True
                self._do_step(step, phone)
            except Exception:  # the others have their turn
                log.exception("Couldn't do %r after the wake-up call", step)
                self.daemon.say_later(f"I couldn't do this: {step}.")
            finally:
                self._doing_then = False

    def _do_step(self, step: str, phone: str) -> None:
        hub = getattr(self.daemon.phone, "hub", None)
        if not phone or hub is None:
            self.daemon.handle_text(step)
            return
        hub.ask(step, speak=True, phone=phone)  # as if you'd asked there: its answer goes there
        ends = time.monotonic() + STEP_SECONDS
        while hub.busy() and time.monotonic() < ends and not self.daemon.stop_event.wait(0.2):
            pass


def _apart(one: datetime, other: datetime) -> timedelta:
    """How far apart two times of the day are."""
    apart = timedelta(seconds=(one - other).total_seconds() % 86400)
    return min(apart, timedelta(days=1) - apart)


def _way_text(item: WakeUp) -> str:
    """How it wakes you, to go on a sentence: ", with jazz at full volume"."""
    music = "your link" if item.music.startswith("http") else item.music or "music"
    ways = {NAME: ", calling your name", SING: ", singing", MUSIC: f", with {music}"}
    said = ways.get(item.how, "")
    if item.loud:
        said = f"{said or ', ringing'} at full volume"
    return said + (f", saying “{item.say}”" if item.say else "")


def _length(seconds: int) -> str:
    minutes = max(1, round(seconds / 60))
    hours, left = divmod(minutes, 60)
    if hours and not left:
        return f"{hours} hour{'s' * (hours != 1)}"
    return f"{minutes} minute{'s' * (minutes != 1)}"

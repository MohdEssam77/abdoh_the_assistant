"""Wake-up calls, the daemon's side (ABDOH_EPIC_26.md, story 344B): setting one by voice, text,
the window or the phone; a round (ringing and speaking here, a call on the phone); what your
answer means; and what Abdoh does once you're up. When to call is wakeup.py's."""

from __future__ import annotations

import logging
import re
import threading
import time
from datetime import datetime

from abdoh import awake, wakeup_words
from abdoh.commands.actions import ActionError
from abdoh.system_skills import Question, is_no
from abdoh.wakeup import CHECKING, FILE, WakeUp, WakeUpError, WakeUps

log = logging.getLogger(__name__)

LOUDNESS = 40  # percent: a round is never quieter than this ...
LOUDER = 10  # ... and each one is this much louder than the one before
ASKED_SECONDS = 60.0  # a plain "yes" answers "Are you up?" this long
LOCK_SECONDS = 25.0  # a round waits this long for a conversation that's going on
STEP_SECONDS = 180.0  # one thing done once you're up may take this long on the phone
USUAL_QUESTION = (
    "What should I do once you're up? Play music, tell you the weather and your day, just talk, "
    "or nothing?"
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
        self._sleep = sleep  # when this computer sleeps (abdoh.awake, or a fake)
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
        self._ringing = False  # this computer is making itself heard right now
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
        """Set one: what to say, with the one or two questions there are."""
        fields = dict(fields)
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
        if known and "then" in fields and not item.text:
            self.store.remember_usual(item.then)
        said = [f"Okay, I'll call you {self._when(item)} until you answer"
                + (f": {item.text}." if item.text else ".")]  # fmt: skip
        if item.then:
            said.append(f"Once you're up: {'; '.join(item.then)}.")
        said += asks + notes
        if self.store.tell_once("emergencies"):
            said.append(NOT_EMERGENCIES)
        questions = [self._ask_awake] * sleeps + [self._ask_then] * ask_then
        return self._ask_next(" ".join(said), item.id, questions)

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

    def _ask_then(self, key: str, more: list) -> str:
        heard = []

        def answers(request: str) -> bool:
            heard[:] = [request]
            return bool(request) and not _ENOUGH.match(request)

        def keep() -> str:
            steps = wakeup_words.steps_of(heard[0]) if not is_no(heard[0]) else []
            try:
                notes = self.check_steps(steps)
                self.store.change(key, then=steps)
            except WakeUpError as e:
                return Question(f"{e} {self._ask_then(key, more)}")
            self.store.remember_usual(steps)
            said = f"Okay: {'; '.join(steps)}." if steps else "Okay, just the call."
            return self._ask_next(" ".join([said, *notes]), key, more)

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

    def reminder(self, when: datetime, what: str) -> str:
        """ "Remind me to take my pills at 9, and don't let go"."""
        return self.set({"at": when, "text": what})

    def _find(self, words: str) -> list[WakeUp]:
        """The ones these words name: a time, a day, or what it's for."""
        items = self.store.all()
        said = wakeup_words.normalize(words)
        if not said or said in ("it", "that", "this", "all", "next", "the next one"):
            return items
        days, left = wakeup_words.read_days(said)
        at = wakeup_words.read_when(left, self._now()) if left else None
        if at is not None:
            return [i for i in items if (i.when.hour, i.when.minute) == (at.hour, at.minute)]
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
                given = wakeup_words.read_line(fields.strip(), self._now())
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
                "calling": self._told_call}  # fmt: skip

    def save(self, key: str, fields: dict) -> dict:
        """From the window or the phone's form: {ok, said} or {ok: False, error}."""
        try:
            given = dict(fields or {})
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
        if item.where != "phone" or not self._phones()[0]:  # no phone after all: ring here
            self._ring_here(item, text)

    def _words(self, item: WakeUp) -> str:
        from abdoh.desk import clock_text

        now = self._now()
        if item.state == CHECKING:
            return STILL_UP
        answer = "Say “okay, done”" if item.text else "Say “I'm up”"
        answer += ", or “ten more minutes”." if item.snooze else "."
        hello = "Good morning! " if 4 <= now.hour < 12 and not item.text else ""
        what = item.text[:1].upper() + item.text[1:] if item.text else "Time to get up"
        return f"{hello}It's {clock_text(now, now)}. {what}. {answer}"

    def _ring_here(self, item: WakeUp, text: str) -> None:
        daemon = self.daemon
        if not daemon._handle_lock.acquire(timeout=LOCK_SECONDS):
            log.info("A conversation is going on: this round only shows")
            return
        back = None
        try:
            if not self.store.still(item):
                return
            daemon._interrupted.clear()
            daemon._floor.set()
            self._ringing = True
            back = self._louder(item.round)
            for _ in range(1 if item.state == CHECKING else 2):
                daemon.earcons.play("alarm")  # even when voice replies are off
                daemon.stop_event.wait(daemon.ALARM_SECONDS)
                if not self.store.still(item):
                    return
            daemon._speak(text.replace("“", "").replace("”", ""))
        finally:
            self._ringing = False
            self._quieter(back)
            daemon._handle_lock.release()
        daemon._unduck_unless_listening()
        daemon._status_idle()
        if self.store.still(item) and not daemon.listen_error:
            daemon._listen_now.set()  # your answer, without the wake word

    def _louder(self, number: int) -> tuple | None:
        """The speakers for this round: (their volume before, muted before, now)."""
        computer = getattr(self.daemon.router, "computer", None)
        if computer is None:
            return None
        try:
            volume, muted = computer.volume(), computer.muted()
            loud = min(100, max(0 if muted else volume, LOUDNESS) + LOUDER * (number - 1))
            computer.set_volume(loud)
            return volume, muted, loud
        except Exception:
            log.warning("Couldn't turn the sound up for the wake-up call", exc_info=True)
            return None

    def _quieter(self, before: tuple | None) -> None:
        """As loud as it was, unless you changed it meanwhile."""
        if before is None:
            return
        computer = self.daemon.router.computer
        volume, muted, loud = before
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
        if self._ringing:
            self.daemon._interrupted.set()
            self.daemon.speaker.stop()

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
        words = len(text.split())
        if (not voice and not spoken) or (phone and words >= 2) or (woken and words >= 3):
            self.up(phone, hello=False)  # you type, or talk with Abdoh by name: you're up
            return None
        self._asked = time.monotonic()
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
        for step in steps:
            said = wakeup_words.normalize(step)
            if _TALK.fullmatch(said):
                step = TALK
            elif _DAY.fullmatch(said):
                step = "Tell me the weather and what's on my calendar today"
            try:
                self._do_step(step, phone)
            except Exception:  # the others have their turn
                log.exception("Couldn't do %r after the wake-up call", step)
                self.daemon.say_later(f"I couldn't do this: {step}.")

    def _do_step(self, step: str, phone: str) -> None:
        hub = getattr(self.daemon.phone, "hub", None)
        if not phone or hub is None:
            self.daemon.handle_text(step)
            return
        hub.ask(step, speak=True, phone=phone)  # as if you'd asked there: its answer goes there
        ends = time.monotonic() + STEP_SECONDS
        while hub.busy() and time.monotonic() < ends and not self.daemon.stop_event.wait(0.2):
            pass


def _length(seconds: int) -> str:
    minutes = max(1, round(seconds / 60))
    hours, left = divmod(minutes, 60)
    if hours and not left:
        return f"{hours} hour{'s' * (hours != 1)}"
    return f"{minutes} minute{'s' * (minutes != 1)}"

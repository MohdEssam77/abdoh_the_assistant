"""Wake-up calls with the daemon (ABDOH_EPIC_26.md, story 344B): made-up clock, phone, speakers
and microphone. Nothing here makes a sound."""

import threading
import time
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from fakes import FakeMic, FakeTranscriber, FakeWakeWord, silent_block, tone_block

from abdoh.commands.actions import ActionError
from abdoh.commands.registry import CommandRegistry
from abdoh.config import Config
from abdoh.daemon import Daemon
from abdoh.router import Router
from abdoh.speech.tts import FakeSpeaker
from abdoh.system_skills import Question
from abdoh.wakeup_calls import (
    CHEERFUL,
    NAME_QUESTION,
    NAME_UNKNOWN,
    NOT_EMERGENCIES,
    STILL_UP,
    USUAL_QUESTION,
    WAY_QUESTION,
    WakeCalls,
)

TONE, QUIET = tone_block(), silent_block()
EVENING = datetime(2026, 12, 24, 22, 0)
SEVEN = datetime(2026, 12, 25, 7, 0)


class Computer:
    def __init__(self):
        self.level, self.off, self.levels = 20, True, []
        self.plugged, self.open_check = True, None
        self.now = lambda: EVENING
        self.played, self.pressed, self.works, self.sounds = [], [], True, False
        self.reminders = SimpleNamespace(add=lambda *a: None, items=lambda: [])
        self.timers = SimpleNamespace(items=lambda: [])

    def volume(self):
        if self.level is None:
            raise ActionError("no speakers")
        return self.level

    def muted(self):
        self.volume()
        return self.off

    def set_volume(self, percent):
        self.level, self.off = percent, False
        self.levels.append(percent)

    def set_muted(self, on):
        self.off = on

    def play_youtube(self, what):
        self.played.append(what)
        self.sounds = self.works
        return "" if self.works else "Here are the YouTube results."

    def open_url(self, url):
        self.play_youtube(url)

    def others_sound(self):
        return self.sounds

    def media(self, key):
        self.pressed.append(key)
        self.sounds = not self.sounds

    def battery(self):
        return 80, self.plugged


class Hub:
    def __init__(self):
        self.phones, self.asked = [], []

    def reachable_phones(self):
        return self.phones

    def here(self, phone):
        return True

    def ask(self, text, speak=False, phone=""):
        self.asked.append((text, phone))

    def busy(self):
        return False


class World:
    def __init__(self, tmp_path):
        self.now, self.sleeps, self.events = EVENING, 0, []
        cfg = Config()
        cfg.app_dir = tmp_path
        self.computer = Computer()
        self.router = Router(cfg, CommandRegistry(cfg.commands_path), computer=self.computer)
        self.daemon = Daemon(cfg, self.router, FakeSpeaker(), None, FakeWakeWord(10_000),
                             FakeTranscriber([]))  # fmt: skip
        self.daemon.ALARM_SECONDS = 0
        self.daemon.stop_event = threading.Event()
        self.daemon.bus.emit = lambda kind, value: self.events.append((kind, value))
        self.daemon.earcons = SimpleNamespace(
            play=lambda n: self.events.append(("sound", n)), stop_ticking=lambda: None,
            start_ticking=lambda *a: None)  # fmt: skip
        self.hub, self.push = Hub(), SimpleNamespace(has=lambda p: True)
        self.daemon.phone = SimpleNamespace(hub=self.hub, push=self.push)
        self.did = []
        self.calls = self.daemon.wake = self.computer.wake = WakeCalls(
            self.daemon,
            now=lambda: self.now,
            sleep=SimpleNamespace(sleep_after=lambda p: self.sleeps),
        )
        self.router.on_wake_up = self.calls.action
        self.store = self.calls.store
        self.store.told = ["emergencies", "phone", "music", "not on phone"]
        self.store.way = {}  # asked already

    def say(self, text, **how):
        return self.daemon.handle_text(text, voice=True, **how)

    def at(self, when):
        self.now = when
        self.store.tick()

    def of(self, kind):
        return [v for k, v in self.events if k == kind]

    def waits(self, there):
        ends = time.monotonic() + 5
        while not there() and time.monotonic() < ends:
            time.sleep(0.01)
        assert there()

    def steps(self):
        """What it does once you're up, instead of really asking the router."""
        real = self.daemon.handle_text

        def handle(text, *args, **how):
            if threading.current_thread().name == "abdoh-wake-up":
                self.did.append(text)
                if "fails" in text:
                    raise RuntimeError("it can't")
                return ""
            return real(text, *args, **how)

        self.daemon.handle_text = handle


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


def test_setting_one_asks_once_and_remembers(world):
    said = world.say("wake me up at 7")
    assert isinstance(said, Question) and said.startswith("Okay, I'll call you tomorrow at 7 AM")
    assert said.endswith(USUAL_QUESTION) and world.store.all()[0].when == SEVEN  # set already
    said = world.say("play some jazz and then tell me the weather")
    assert "play some jazz; tell me the weather" in said
    assert world.store.all()[0].then == ["play some jazz", "tell me the weather"]
    said = world.say("wake me up at 8 every weekday")
    assert not isinstance(said, Question) and "Once you're up: play some jazz" in said


def test_nothing_is_an_answer_too(world):
    world.say("wake me up at 7")
    assert world.say("nothing") == "Okay, just the call."
    assert world.store.usual == [] and not isinstance(world.say("wake me at 8"), Question)


def test_what_cant_be_done_is_said_now(world):
    world.daemon.modes = SimpleNamespace(names=lambda: ["Work"])
    assert "There's no mode called party" in world.say("wake me up at 7 and turn on party mode")
    assert world.store.all() == []
    world.say("wake me up at 7 and start work mode")
    assert world.store.all()[0].then == ["start work mode"]


def test_it_says_what_could_go_wrong(world):
    world.store.usual, world.store.told = [], []
    world.computer.plugged, world.sleeps, world.hub.phones = False, 3600, ["p1"]
    said = world.say("wake me up at 7")
    assert "plug it in" in said and "goes to sleep after 1 hour" in said
    assert "sound is off or low" in said and "notification" in said and NOT_EMERGENCIES in said
    assert said.endswith("Shall I keep it awake until then?")
    assert "stays awake" in world.say("yes") and world.store.all()[0].awake
    world.sleeps = 0
    said = world.say("wake me at 8")
    assert NOT_EMERGENCIES not in said  # once
    world.hub.phones, world.computer.level = [], None
    assert "can't find any speakers" in world.say("wake me at 9")
    assert "can't reach a phone" in world.say("wake me up at 10 on my phone")
    assert len(world.store.all()) == 3


def test_a_round_here_is_loud_enough_and_puts_the_volume_back(world):
    world.store.add(at=SEVEN)
    world.at(SEVEN)
    assert world.computer.levels == [40, 20] and world.computer.off
    assert world.of("sound") == ["alarm", "alarm"]
    assert world.daemon.speaker.said[-1].startswith("Good morning! It's 7 AM. Time to get up.")
    assert world.daemon._listen_now.is_set()  # your answer, without the wake word
    world.at(SEVEN + timedelta(minutes=2))
    assert world.computer.levels[2] == 50  # a little louder
    call = world.of("wake_call")[-1]
    assert (call["round"], call["snooze"]) == (2, True) and world.of("phone_wake")


def test_im_up_stops_it_everywhere_and_goes_on_with_the_rest(world):
    world.steps()
    world.store.add(at=SEVEN, then=["this fails", "play music", "just talk"])
    world.at(SEVEN)
    assert world.say("I'm up") == "Good morning!"
    assert world.of("wake_call")[-1] is None and world.of("phone_wake")[-1] is None
    world.waits(lambda: len(world.did) == 3)
    assert world.did[1] == "play music" and world.did[2].startswith("Good morning")
    assert world.daemon._later and "couldn't do this: this fails" in world.daemon._later[0][0]


def test_a_mumble_is_asked_about(world):
    world.store.add(at=SEVEN)
    world.at(SEVEN)
    said = world.say("mm hmm")
    assert isinstance(said, Question) and said == "Are you up?" and world.calls.calling()
    assert world.say("yes") == "Good morning!" and not world.calls.calling()


def test_snooze_and_no_snooze_in_words(world):
    world.store.add(at=SEVEN)
    world.at(SEVEN)
    assert world.say("ten more minutes") == "Okay, 10 more minutes."
    world.at(SEVEN + timedelta(minutes=10, seconds=1))
    world.store.change(world.store.all()[0].id, snooze=False)
    assert "no snooze" in world.say("ten more minutes") and world.calls.calling()


def test_the_check_afterwards(world):
    world.store.add(at=SEVEN, check=True)
    world.at(SEVEN)
    assert "once more" in world.say("I'm awake")
    world.at(SEVEN + timedelta(minutes=5, seconds=1))
    assert world.daemon.speaker.said[-1] == STILL_UP
    assert world.say("yes") == "Good." and world.store.all() == []


def test_on_the_phone(world):
    world.hub.phones = ["p1"]
    world.store.add(at=SEVEN, where="phone", then=["play music"])
    world.at(SEVEN)
    assert world.of("phone_wake") and not world.of("sound") and not world.computer.levels
    assert world.calls.do("hold", phone="p1")["ok"]  # Answer: it waits while you talk
    assert world.of("phone_wake")[-1] is None
    world.at(SEVEN + timedelta(seconds=50))
    assert len(world.of("phone_wake")) == 2
    assert world.daemon.handle_text("yes I am", phone="p1", spoken=True) == "Good morning!"
    world.waits(lambda: world.hub.asked == [("play music", "p1")])


def test_without_the_phone_it_rings_here(world):
    world.store.add(at=SEVEN, where="phone")
    world.at(SEVEN)
    assert world.of("sound")


def test_the_buttons_and_the_hotkey(world):
    world.store.add(at=SEVEN)
    world.at(SEVEN)
    world.daemon.push_to_talk()
    assert not world.calls.calling()
    world.store.add(at=SEVEN + timedelta(hours=1))
    world.at(SEVEN + timedelta(hours=1))
    world.daemon.handle_request("stop_speaking")
    assert not world.calls.calling()
    world.store.add(at=SEVEN + timedelta(hours=2))
    world.at(SEVEN + timedelta(hours=2))
    assert world.calls.do("snooze")["ok"] and not world.calls.do("up")["ok"]


def test_the_button_greets_first_then_does_the_rest(world):
    world.steps()
    world.store.add(at=SEVEN, then=["play music"])
    world.at(SEVEN)
    world.calls.do("up")
    world.waits(lambda: world.did)
    assert world.daemon.speaker.said[-1] == "Good morning!"


def test_the_button_stops_it_in_the_middle_of_a_round(world):
    world.store.add(at=SEVEN)
    world.daemon.earcons.play = lambda name: (world.events.append(("sound", name)),
                                              world.calls.do("up"))  # fmt: skip
    world.at(SEVEN)
    assert len(world.of("sound")) == 1 and not world.daemon._listen_now.is_set()
    assert world.computer.level == 20 and world.computer.off


def over_it(world, monkeypatch, heard):
    """This is heard over Abdoh's own voice: what the daemon makes of it."""
    monkeypatch.setattr("abdoh.daemon.INTERRUPTION_WAIT_SECONDS", 0.05)
    world.daemon.transcriber = FakeTranscriber([heard])
    world.daemon.voice_watch = SimpleNamespace(
        pre_roll=lambda: b"", clean=lambda block, at: block, rearm=lambda: None)  # fmt: skip
    return world.daemon._heard_voice(SimpleNamespace(read=lambda: bytes(2560)))


@pytest.mark.parametrize("heard", ["I'm up", "I I'm up.", "stop", "ten more minutes"])
def test_an_answer_over_its_voice_is_never_taken_for_its_own(world, monkeypatch, heard):
    """The owner, 2026-12-26: "I I'm up." over the call was dropped as an echo of "Say I'm up"."""
    world.store.add(at=SEVEN)
    world.at(SEVEN)
    call, spoken = world.of("wake_call")[-1]["text"], world.daemon.speaker.said[-1]
    assert "“I'm up”" in call and "I'm up" not in spoken and "minutes" not in spoken
    assert over_it(world, monkeypatch, heard) == heard and world.daemon._via_voice
    world.say(heard)
    assert not world.calls.calling() and not world.daemon._listen_now.is_set()


def test_its_own_words_over_it_are_no_answer(world, monkeypatch):
    world.store.add(at=SEVEN, say="Stop sleeping!")
    world.at(SEVEN)
    assert over_it(world, monkeypatch, "Stop sleeping") == "" and world.calls.calling()
    assert over_it(world, monkeypatch, "Tell me once you're awake") == ""
    assert over_it(world, monkeypatch, "I'm awake") == "I'm awake"


def room(world, *said):
    """Between two rounds, without the wake word: these are said, one after the other."""
    daemon = world.daemon
    daemon.vad = SimpleNamespace(reset=lambda: None, is_speech=lambda b: b == TONE,
                                 speech_prob=lambda b: float(b == TONE))  # fmt: skip
    daemon.transcriber = FakeTranscriber(list(said))
    daemon._listen_now.clear()  # the moment after the round went by
    for _ in said:
        daemon._hear(QUIET)
        daemon._hear_from = 0
        daemon._listen_and_answer(FakeMic([QUIET] + [TONE] * 6 + [QUIET] * 15))


def test_it_listens_until_youre_up(world):
    """The owner, 2026-12-26: it listened a few seconds after each round, and was deaf until the
    next one."""
    world.store.add(at=SEVEN)
    assert not world.daemon.keeps_listening()
    world.at(SEVEN)
    before = len(world.daemon.speaker.said)
    room(world, "and now the weather for the weekend", "yes")
    assert world.calls.calling() and len(world.daemon.speaker.said) == before  # not a word
    room(world, "I told you, I'm up!")
    assert not world.calls.calling() and world.daemon.speaker.said[-1] == "Good morning!"
    assert not world.daemon.keeps_listening()


def test_what_the_room_says_stays_on_this_computer(world, monkeypatch):
    """With Munsit (Arabic in the cloud) on: only the moments after a call spoke may use it."""
    how, hear = [], FakeTranscriber.transcribe
    monkeypatch.setattr(FakeTranscriber, "arabic", "Munsit", raising=False)

    def transcribe(self, audio, here=False):
        how.append(here)
        return hear(self, audio)

    monkeypatch.setattr(FakeTranscriber, "transcribe", transcribe)
    world.store.add(at=SEVEN)
    world.at(SEVEN)
    room(world, "talk at breakfast")
    assert how == [True]


def test_it_listens_while_paused_and_after_a_snooze_no_more(world):
    world.daemon.paused = True  # "stop listening", last night
    world.store.add(at=SEVEN)
    world.at(SEVEN)
    room(world, "ten more minutes")
    assert not world.calls.calling() and not world.daemon.keeps_listening()
    world.at(SEVEN + timedelta(minutes=11))
    assert world.daemon.keeps_listening()
    room(world, "I'm awake")
    assert not world.store.all()


def test_talking_to_abdoh_by_name_in_between(world):
    asked = []
    world.router.handle = lambda text, **how: asked.append(text) or "Sunny."
    world.store.add(at=SEVEN)
    world.at(SEVEN)
    room(world, "Hey Abdoh, what's the weather today?")
    assert not world.calls.calling() and len(asked) == 1


def test_only_the_phone_rings_only_the_phone_listens(world):
    world.hub.phones = ["p1"]
    world.store.add(at=SEVEN, where="phone")
    world.at(SEVEN)
    assert world.calls.calling() and not world.daemon.keeps_listening()


def test_it_asks_once_a_round(world):
    world.store.add(at=SEVEN)
    world.at(SEVEN)
    assert world.say("mm hmm") == "Are you up?" and world.say("mm hmm") == ""
    world.at(SEVEN + timedelta(minutes=2))
    assert world.say("mm hmm") == "Are you up?"


def test_nobody_answers(world):
    world.store.add(at=SEVEN, give_up=5)
    for minute in range(7):
        world.at(SEVEN + timedelta(minutes=minute))
    assert world.of("history")[-1] == (
        "Abdoh: I called you at 7 AM for 5 minutes and got no answer.")  # fmt: skip
    world.store.add(at=SEVEN + timedelta(hours=1))
    world.at(SEVEN + timedelta(hours=4))
    assert "I missed your 8 AM wake-up call" in world.daemon._later[-1][0]


def test_typing_something_else_means_youre_up(world):
    world.store.add(at=SEVEN)
    world.at(SEVEN)
    world.daemon.handle_text("what time is it")
    assert not world.calls.calling()


def test_reminders_that_dont_let_go(world):
    said = world.say("remind me to take my pills at 9 am, and don't let go")
    assert said.startswith("Okay, I'll call you tomorrow at 9 AM until you answer: take your pills")
    world.at(SEVEN + timedelta(hours=2))
    assert "Take your pills. Tell me when you've finished" in world.daemon.speaker.said[-1]
    assert world.say("done") == "Good."


def test_listing_skipping_and_cancelling(world):
    world.store.usual = []
    assert world.say("cancel my wake-up call") == "There's no wake-up call set."
    world.say("wake me up at 7 every day")
    world.say("wake me up tomorrow at 9")
    assert world.say("what wake-up calls are set") == (
        "I'll call you at 7 AM every day; tomorrow at 9 AM.")  # fmt: skip
    assert world.say("what's set for tomorrow") == (
        "Tomorrow: wake-up call at 7 AM; wake-up call at 9 AM.")  # fmt: skip
    assert "The next is Saturday at 7 AM" in world.say("don't wake me tomorrow")
    assert "Which one?" in world.say("cancel my wake up call")
    assert "tomorrow at 9 AM is cancelled" in world.say("cancel my wake-up call at 9")
    assert world.say("cancel all my wake-up calls") == "1 wake-up call cancelled."


def test_what_the_ai_and_the_forms_do(world):
    world.store.usual = []
    done, said = world.calls.action("2026-12-25 07:00 | days: weekdays | snooze: no")
    assert done and "every weekday" in said and not world.store.all()[0].snooze
    assert world.calls.action("change | 7 | give up: 45")[0]
    assert world.store.all()[0].give_up == 45
    assert world.calls.action("skip | 7")[0] and world.calls.action("cancel | all") == (True, "")
    assert world.calls.action("cancel | 7") == (False, "There's no wake-up call set.")
    saved = world.calls.do("save", fields={"clock": "06:30", "then": ["play music"]})
    assert saved["ok"] and saved["said"] == "I'll call you tomorrow at 6:30 AM."
    assert world.calls.do("save", fields={"clock": "late"}) == {
        "ok": False, "error": "Choose a time."}  # fmt: skip
    kept = world.calls.do("list")
    assert kept["usual"] == ["play music"] and kept["items"][0]["clock"] == "06:30"
    assert world.daemon.alarms()[0]["kind"] == "wakeup"
    assert world.daemon.cancel_alarm(kept["items"][0]["id"]) and not world.daemon.alarms()


# ----- how it wakes you -----


def test_it_asks_how_to_wake_you_once(world):
    world.store.way, world.store.usual = None, []
    said = world.say("wake me up at 7")
    assert said.endswith(WAY_QUESTION) and world.store.all()[0].how == "ring"  # set already
    assert world.say("call my name").endswith(NAME_QUESTION)
    assert world.say("mo") == "Okay, Mo." and world.store.all()[0].how == "name"
    said = world.say("wake me up at 8")
    assert "calling your name" in said and not isinstance(said, Question)
    assert "with loud" not in said and world.store.all()[1].how == "name"
    kept = WakeCalls(world.daemon, now=lambda: world.now).store  # and after a restart
    assert (kept.way["how"], kept.name) == ("name", "Mo")


def test_its_questions_understand_what_you_say(world):
    """The owner, 2026-12-26: "Just call my name, sorry" set a second call, and "Nothing,
    nothing. I'm good. ... don't ask more questions" was kept as something to do afterwards."""
    world.store.way, world.store.usual = None, None
    world.say("wake me up at 7")
    assert world.say("call my name").endswith(NAME_QUESTION)
    assert world.say("Just call my name, sorry.") == NAME_UNKNOWN
    assert world.say("My name is Mo.").endswith(USUAL_QUESTION) and world.store.name == "Mo"
    said = world.say("Nothing, nothing. I'm good. Until I reply, just call me, no more questions.")
    assert said == "Okay, just the call." and not isinstance(said, Question)
    assert world.store.usual == [] and [i.then for i in world.store.all()] == [[]]


def test_just_call_my_name_is_nothing_more_to_do(world):
    world.store.usual, world.store.name = None, "Mo"
    assert isinstance(world.say("wake me up at 7"), Question)
    assert world.say("just call my name") == "Okay, just the call."


def test_no_more_questions_means_none(world):
    world.store.way, world.store.usual = None, None
    assert world.say("wake me up at 7").endswith(WAY_QUESTION)
    said = world.say("Stop asking me questions!")
    assert not isinstance(said, Question) and world.store.all()[0].how == "ring"
    assert not isinstance(world.say("wake me up at 9"), Question)  # nor the next time


def test_set_again_a_moment_later_is_the_same_call(world):
    """The owner, 2026-12-26: two calls, 40 seconds apart, from one request."""
    world.store.usual = []
    world.calls.action("2026-12-24 22:10")
    done, said = world.calls.action("2026-12-24 22:11 | wake by: name | name: Mo")
    assert done and "instead of the one" in said
    assert [i.when.minute for i in world.store.all()] == [11]
    world.calls.action("2026-12-24 22:11 | for: take the bread out")  # another reason
    world.calls.action("2026-12-24 22:40")
    assert len(world.store.all()) == 3


def test_what_comes_after_a_call_never_sets_another(world):
    """The owner, 2026-12-26: what it did once they were up set a third call, by itself."""
    world.store.usual, told = [], []
    world.calls._do_step = lambda step, phone: told.append(world.calls.action("2026-12-25 07:03"))
    world.store.add(at=SEVEN, then=["Nothing, I'm good", "call me until I reply"])
    world.at(SEVEN)
    world.say("I'm up")
    world.waits(lambda: told and not world.calls._doing_then)
    assert len(told) == 1 and not told[0][0] and world.store.all() == []
    assert world.calls.action("2026-12-25 07:30")[0]  # you, afterwards


def test_cancelling_the_one_you_mean(world):
    """The owner, 2026-12-26: "cancel 20:57" with only one at 20:58: "There's no ... like that"."""
    world.store.add(at=SEVEN + timedelta(minutes=1))
    world.store.add(at=SEVEN + timedelta(hours=2))
    assert world.calls.action("cancel | 07:00") == (True, "")
    assert not world.calls.action("cancel | 08:00")[0] and len(world.store.all()) == 1
    world.at(SEVEN + timedelta(hours=2))
    world.store.add(at=SEVEN + timedelta(hours=5))
    assert world.calls.action("cancel | it") == (True, "") and not world.calls.calling()


def test_cancelling_it_while_it_calls(world):
    world.store.add(at=SEVEN, then=["play music"])
    world.store.add(at=SEVEN + timedelta(hours=1))
    world.at(SEVEN)
    assert "at 8 AM is cancelled" in world.say("cancel my wake-up call at 8")
    assert world.calls.calling() and len(world.store.all()) == 1
    world.store.add(at=SEVEN + timedelta(hours=1))
    assert world.say("cancel my wake-up call") == "Okay, I stopped."
    assert not world.calls.calling() and len(world.store.all()) == 1


def test_the_usual_way_can_be_changed_in_words(world):
    world.store.usual = []
    world.say("wake me up at 7")
    world.say("remind me to take my pills at 9 am, and don't let go")
    assert world.say("from now on wake me up with loud jazz") == (
        "Okay, that's how I'll wake you: with jazz at full volume.")  # fmt: skip
    mine, pills = world.store.all()
    assert (mine.how, mine.music, mine.loud) == ("music", "jazz", True) and pills.how == "ring"
    assert world.calls.action("change | 7 | wake by: sing")[0]
    assert world.store.all()[0].how == "sing"


def test_calling_by_name_from_the_memory(world):
    (world.daemon.cfg.app_dir / "memory.yaml").write_text(
        "- {text: Their sister is called Lina., kind: fact}\n"
        "- {text: Their name is Mo; they study., kind: fact}\n", encoding="utf-8")  # fmt: skip
    world.daemon.voice_enabled = False  # you chose a voice: it's heard all the same
    world.store.add(at=SEVEN, how="name", say="Yalla, the gym is waiting!")
    world.at(SEVEN)
    assert world.daemon.speaker.said[-1].startswith(
        "Mo? Mo! Good morning! It's 7 AM. Yalla, the gym is waiting! Tell me once"
    )
    world.at(SEVEN + timedelta(minutes=2))
    assert world.daemon.speaker.said[-1].startswith("Mo! Wake up, Mo!")
    assert world.of("sound") == ["notice", "notice"]


def test_without_a_name_it_rings(world):
    world.store.add(at=SEVEN, how="name")
    world.at(SEVEN)
    assert world.of("sound") == ["alarm", "alarm"]
    got = world.calls.do("save", fields={"clock": "08:00", "how": "name"})
    assert got == {"ok": False, "error": "Tell me what to call you."}
    assert world.calls.do("save", fields={"clock": "08:00", "how": "name", "name": "Mo"})["ok"]
    assert world.calls.do("list")["way"]["how"] == "name"


def test_music_plays_until_youre_up(world):
    world.store.add(at=SEVEN, how="music", loud=True)
    world.at(SEVEN)
    assert world.computer.played == [CHEERFUL] and world.computer.level == 100
    assert not world.of("sound") and not world.daemon.speaker.said  # the music alone first
    world.at(SEVEN + timedelta(minutes=2))
    assert "Time to get up" in world.daemon.speaker.said[-1] and world.daemon._listen_now.is_set()
    assert len(world.computer.played) == 1 and world.computer.level == 100  # it goes on, as loud
    assert world.say("I'm up") == "Good morning!"
    assert world.computer.pressed == ["play_pause"] and not world.computer.sounds
    assert world.computer.level == 20 and world.computer.off


def test_a_song_that_ended_starts_again(world, monkeypatch):
    monkeypatch.setattr("abdoh.wakeup_calls.SOUND_SECONDS", 0)
    world.store.add(at=SEVEN, how="music", music="https://youtu.be/x")
    world.at(SEVEN)
    world.computer.sounds = False
    world.at(SEVEN + timedelta(minutes=2))
    assert world.computer.played == ["https://youtu.be/x"] * 2 and world.computer.level == 50


def test_music_that_cant_play_rings_instead(world, monkeypatch):
    monkeypatch.setattr("abdoh.wakeup_calls.MUSIC_SECONDS", 0)
    world.computer.works = False
    world.store.add(at=SEVEN, how="music")
    world.at(SEVEN)
    assert world.of("sound") == ["alarm", "alarm"] and world.computer.level == 20
    world.computer.play_youtube = lambda what: ""  # it opens, but nothing is heard
    world.at(SEVEN + timedelta(minutes=2))
    assert len(world.of("sound")) == 4
    world.say("I'm up")
    assert not world.computer.pressed  # Play/Pause would start it


def test_answered_while_the_music_is_loading(world):
    def slow(what):
        world.calls.do("up")
        world.computer.sounds = True
        return ""

    world.computer.play_youtube = slow
    world.store.add(at=SEVEN, how="music")
    world.at(SEVEN)
    assert world.computer.pressed == ["play_pause"] and world.computer.level == 20


def test_the_volume_comes_back_after_a_restart_in_the_middle(world):
    world.store.add(at=SEVEN, how="music", loud=True)
    world.at(SEVEN)
    again = WakeCalls(world.daemon, now=lambda: world.now)
    assert again.do("up")["ok"]
    assert world.computer.level == 20 and world.computer.pressed == ["play_pause"]


def test_it_sings_and_keeps_singing(world, monkeypatch):
    played = []
    monkeypatch.setattr("abdoh.song.sing", lambda lines, say: ("song", 22050))
    world.daemon.speaker.prepare = lambda text: None
    world.daemon.speaker.play_prepared = played.append
    world.store.add(at=SEVEN, how="sing")
    world.at(SEVEN)
    assert played == [("song", 22050)] and not world.of("sound")
    assert "Time to get up" in world.daemon.speaker.said[-1]
    world.at(SEVEN + timedelta(seconds=11))  # not a minute of silence between two songs
    assert len(played) == 2


def test_a_voice_that_cant_sing_rings(world):
    world.daemon.speaker.prepare = lambda text: None
    world.daemon.speaker.play_prepared = lambda prepared: None
    world.store.add(at=SEVEN, how="sing")
    world.at(SEVEN)
    assert world.of("sound") == ["alarm", "alarm"]


def test_trying_it(world, monkeypatch):
    monkeypatch.setattr("abdoh.wakeup_calls.TRY_MUSIC_SECONDS", 0.05)
    assert world.calls.do("try", fields={"how": "music", "music": "Queen", "days": [1]})["ok"]
    world.waits(lambda: not world.calls.do("list")["trying"])
    assert world.computer.played == ["Queen"] and world.computer.pressed == ["play_pause"]
    assert world.computer.level == 20 and not world.store.all()
    monkeypatch.setattr("abdoh.wakeup_calls.TRY_MUSIC_SECONDS", 60)
    world.calls.do("try", fields={"how": "music"})
    world.waits(lambda: world.computer.sounds)
    assert not world.calls.do("try", fields={})["ok"] and world.calls.do("quiet")["ok"]
    world.waits(lambda: not world.calls.do("list")["trying"])
    assert not world.computer.sounds and not world.daemon._listen_now.is_set()

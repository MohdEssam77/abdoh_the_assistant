"""Wake-up calls with the daemon (ABDOH_EPIC_26.md, story 344B): made-up clock, phone, speakers
and microphone. Nothing here makes a sound."""

import threading
import time
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from fakes import FakeTranscriber, FakeWakeWord

from abdoh.commands.actions import ActionError
from abdoh.commands.registry import CommandRegistry
from abdoh.config import Config
from abdoh.daemon import Daemon
from abdoh.router import Router
from abdoh.speech.tts import FakeSpeaker
from abdoh.system_skills import Question
from abdoh.wakeup_calls import NOT_EMERGENCIES, STILL_UP, USUAL_QUESTION, WakeCalls

EVENING = datetime(2026, 12, 24, 22, 0)
SEVEN = datetime(2026, 12, 25, 7, 0)


class Computer:
    def __init__(self):
        self.level, self.off, self.levels = 20, True, []
        self.plugged, self.open_check = True, None
        self.now = lambda: EVENING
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
        self.store.told = ["emergencies", "phone"]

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
    assert "Take your pills. Say okay, done" in world.daemon.speaker.said[-1]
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

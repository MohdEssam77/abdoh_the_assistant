"""Wake-up calls (ABDOH_EPIC_26.md, story 344B): a made-up clock, no sound, no phone."""

import json
from datetime import datetime, timedelta

import pytest

from abdoh.wakeup import CALLING, CHECKING, SET, WakeUpError, WakeUps
from abdoh.wakeup_words import (
    LATER,
    NOT_UP,
    UNSURE,
    UP,
    keeps_on,
    meant,
    read_line,
    read_request,
    read_way,
)

EVENING = datetime(2026, 12, 24, 22, 0)  # a Thursday
SEVEN = datetime(2026, 12, 25, 7, 0)


class World:
    def __init__(self, path):
        self.path, self.now = path / "wakeups.json", EVENING
        self.rounds, self.gone, self.overs = [], [], 0
        self.power = []
        self.make()

    def make(self):
        self.store = WakeUps(self.path, self.rounds.append, self._over,
                             lambda i, why: self.gone.append(why), now=lambda: self.now,
                             power=self)  # fmt: skip

    def _over(self):
        self.overs += 1

    def plan(self, hold, seconds):
        self.power.append((hold, seconds))

    def until(self, when, step=5):
        while self.now < when:
            self.now = min(when, self.now + timedelta(seconds=step))
            self.store.tick()


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


def test_it_calls_again_until_it_gives_up(world):
    world.store.add(at=SEVEN)
    world.until(SEVEN - timedelta(seconds=5))
    assert not world.rounds
    world.until(SEVEN + timedelta(minutes=40))
    assert [r.round for r in world.rounds] == list(range(1, 31))  # a minute apart, 30 minutes
    assert world.gone == ["no answer"] and world.store.all() == []


def test_an_answer_stops_it_and_says_what_to_do(world):
    world.store.add(at=SEVEN, then=["play music", "the weather"])
    world.until(SEVEN + timedelta(minutes=2))
    this = world.rounds[-1]
    assert world.store.still(this)
    todo = world.store.answered()
    assert [t.then for t in todo] == [["play music", "the weather"]]
    assert not world.store.still(this) and world.overs == 1
    count = len(world.rounds)
    world.until(SEVEN + timedelta(hours=2), 60)
    assert len(world.rounds) == count and world.store.answered() == []


def test_snooze_and_no_snooze(world):
    world.store.add(at=SEVEN)
    world.until(SEVEN)
    assert world.store.snooze(10) and world.store.calling() is None
    world.until(SEVEN + timedelta(minutes=9, seconds=55))
    assert len(world.rounds) == 1
    world.until(SEVEN + timedelta(minutes=10, seconds=5))
    assert len(world.rounds) == 2 and world.rounds[-1].round == 1  # soft again
    world.store.change(world.store.all()[0].id, snooze=False)
    assert not world.store.snooze(10) and world.store.calling()


def test_make_sure_im_up(world):
    world.store.add(at=SEVEN, check=True, then=["play music"])
    world.until(SEVEN)
    assert len(world.store.answered()) == 1
    assert world.store.calling() is None
    world.until(SEVEN + timedelta(minutes=5, seconds=5))
    assert world.rounds[-1].state == CHECKING and world.store.calling()
    # no answer: it starts again, and what to do once you're up isn't done twice
    world.until(SEVEN + timedelta(minutes=7))
    assert world.rounds[-1].state == CALLING
    assert world.store.answered() == []
    world.until(SEVEN + timedelta(minutes=12, seconds=30))
    assert world.rounds[-1].state == CHECKING
    world.store.answered()
    assert world.store.all() == []


def test_it_repeats_and_can_be_skipped_once(world):
    item = world.store.add(at=SEVEN, days=[0, 1, 2, 3, 4])
    assert item.when == SEVEN  # a Friday
    world.store.skip(item.id)
    assert world.store.all()[0].when == SEVEN + timedelta(days=3)  # Monday
    world.until(SEVEN + timedelta(days=3), 60)
    world.store.answered()
    assert (world.store.all()[0].when, world.store.all()[0].state) == (
        SEVEN + timedelta(days=4), SET)  # fmt: skip
    with pytest.raises(WakeUpError):
        world.store.skip(world.store.add(at=SEVEN + timedelta(days=9)).id)


def test_a_restart_in_the_middle_goes_on_calling(world):
    world.store.add(at=SEVEN)
    world.until(SEVEN + timedelta(minutes=3))
    before = world.rounds[-1].round
    world.make()
    world.until(world.now + timedelta(seconds=65))
    assert world.rounds[-1].round == before + 1 and world.store.answered()


def test_a_sleeping_computer(world):
    world.store.add(at=SEVEN)
    world.now = SEVEN + timedelta(minutes=8)  # awake again: late, but it still calls
    world.store.tick()
    assert len(world.rounds) == 1
    world.store.answered()
    world.store.add(at=SEVEN + timedelta(days=1))
    world.now = SEVEN + timedelta(days=1, hours=3)
    world.store.tick()
    assert len(world.rounds) == 1 and world.gone == ["missed"] and world.store.all() == []


def test_the_computer_stays_awake_only_when_asked(world):
    item = world.store.add(at=SEVEN)
    world.store.tick()
    assert world.power[-1] == (False, 9 * 3600.0)  # Windows is asked to wake it, at least
    world.store.change(item.id, awake=True)
    world.store.tick()
    assert world.power[-1][0] is True
    world.store.cancel(item.id)
    world.store.tick()
    assert world.power[-1] == (False, None)


def test_a_round_that_fails_is_tried_again(world):
    world.store.add(at=SEVEN)
    tried = []

    def fails(item):
        tried.append(item.round)
        raise OSError("no speakers")

    world.store._ring = fails
    world.until(SEVEN + timedelta(minutes=2, seconds=30))
    assert tried == [1, 2, 3]


def test_the_phone_holds_it_while_you_talk(world):
    world.store.add(at=SEVEN)
    world.until(SEVEN)
    world.store.hold(120)
    world.until(SEVEN + timedelta(seconds=115))
    assert len(world.rounds) == 1
    world.until(SEVEN + timedelta(seconds=125))
    assert len(world.rounds) == 2


def test_a_damaged_file_and_wrong_values(world):
    world.path.write_text('{"items": [{"id": "a", "at": "soon"}]}', encoding="utf-8")
    world.make()
    assert world.store.all() == []
    for wrong in ({"at": EVENING - timedelta(minutes=1)}, {}, {"at": SEVEN, "where": "moon"},
                  {"at": SEVEN, "pause": "x"}):  # fmt: skip
        with pytest.raises(WakeUpError):
            world.store.add(**wrong)
    world.store.add(at=SEVEN, give_up=9999, pause=1)
    kept = json.loads(world.path.read_text(encoding="utf-8"))["items"][0]
    assert (kept["give_up"], kept["pause"]) == (180, 15)


@pytest.mark.parametrize("said", [
    "I'm up", "Okay, I'm up now!", "I'm awake", "okay, stop", "Ich bin wach.", "Je suis réveillé",
    "ya estoy despierto", "sono sveglio", "já acordei", "uyandım", "ik ben wakker", "я проснулся",
    "أنا صاحي", "मैं जाग गया", "我醒了", "起きた", "일어났어", "saya sudah bangun", "میں جاگ گیا",
])  # fmt: skip
def test_im_up_in_every_language(said):
    assert meant(said)[0] == UP


@pytest.mark.parametrize("said", [
    "", "mm", "hmm what", "yes", "what's up", "and in other news the president said today that",
    "breaking news tonight", "he's up there", "the weather tomorrow", "ja",
    "five minutes ago police said", "see you later folks",
])  # fmt: skip
def test_a_mumble_or_the_television_is_no_answer(said):
    assert meant(said)[0] == UNSURE


@pytest.mark.parametrize("said", [
    "I I'm up.", "I I am up, I'm up, stop that, I'm up.", "I’m up, don't call me again",
    "Oh my God, I told you already, I said I am up, stop calling me and don't make another one.",
    "stop calling me", "Enough!", "leave me alone, please", "No, I'm up.", "ten more min... I'm up",
    "On up now.", "Stop that!", "I told you to stop",
])  # fmt: skip
def test_im_up_in_more_words(said):
    assert meant(said)[0] == UP


@pytest.mark.parametrize("said", [
    "the president said stop, and then everyone in the room went quiet, later, in ten minutes",
    "that's good enough for us", "He told them to stop, but nobody did.", "wake up", "what's up",
    "well, he told them to stop it, but they went on and on anyway",
])  # fmt: skip
def test_many_words_of_the_television_arent_an_answer(said):
    assert meant(said)[0] == UNSURE


def test_what_counts_when_an_answer_says_two_things():
    assert meant("ten more minutes, stop it") == (LATER, 10)
    assert meant("I'm so tired, please, I was up all night, just five more minutes") == (LATER, 5)
    assert meant("please don't stop calling me")[0] == NOT_UP
    assert meant("I'm finished", task=True)[0] == UP and meant("I'm finished")[0] == UNSURE


def test_yes_counts_only_after_are_you_up():
    assert meant("yes", asked=True)[0] == UP and meant("ja", asked=True)[0] == UP
    assert meant("no", asked=True)[0] == NOT_UP and meant("not yet")[0] == NOT_UP
    assert meant("I'm not up")[0] == NOT_UP and meant("mm", asked=True)[0] == UNSURE


@pytest.mark.parametrize("said, minutes", [
    ("ten more minutes", 10), ("five more minutes please", 5), ("snooze", 10), ("15 minutes", 15),
    ("noch zehn Minuten", 10), ("encore cinq minutes", 5), ("snooze for 20 minutes", 20),
    ("عشر دقائق", 10), ("let me sleep", 10), ("10分", 10), ("десять минут", 10),
])  # fmt: skip
def test_snoozing_in_words(said, minutes):
    assert meant(said) == (LATER, minutes)


@pytest.mark.parametrize("said, fields", [
    ("wake me up at 7", {"at": SEVEN}),
    ("Wake me at 7 and don't stop until I'm up.", {"at": SEVEN}),
    ("wake me up at 7 every weekday", {"at": SEVEN, "days": [0, 1, 2, 3, 4]}),
    ("wake me up every day at 6:30", {"at": SEVEN - timedelta(minutes=30), "days": list(range(7))}),
    ("wake me up at 7 on Mondays and Fridays", {"at": SEVEN, "days": [0, 4]}),
    ("wake me up in 20 minutes", {"at": EVENING + timedelta(minutes=20)}),
    ("call me at 11 pm until I pick up", {"at": EVENING + timedelta(hours=1)}),
    ("wake me up tomorrow at 7 and play some jazz",
     {"at": SEVEN, "then": ["play some jazz"]}),
    ("wake me up at 7, no snooze, and make sure I'm up",
     {"at": SEVEN, "snooze": False, "check": True}),
    ("wake me up at 7 on my phone", {"at": SEVEN, "where": "phone"}),
])  # fmt: skip
def test_setting_one_in_words(said, fields):
    assert read_request(said, EVENING) == fields


@pytest.mark.parametrize("said", ["call me a taxi", "call me Mo", "call me at 3", "wake me up",
                                  "wake me up when the washing is done", "wake up"])  # fmt: skip
def test_what_isnt_one_goes_to_the_ai(said):
    assert read_request(said, EVENING) is None


def test_seven_is_in_the_morning_also_in_the_afternoon():
    assert read_request("wake me at 7", datetime(2026, 12, 24, 15, 0))["at"] == SEVEN


def test_what_the_ai_writes():
    line = "2026-12-25 07:00 | days: weekdays | then: play music; tell me the weather | " \
           "snooze: no | give up: 45 minutes | pause: 2 minutes | where: Phone"  # fmt: skip
    assert read_line(line, EVENING) == {
        "at": SEVEN, "days": [0, 1, 2, 3, 4], "then": ["play music", "tell me the weather"],
        "snooze": False, "give_up": "45", "pause": 120, "where": "phone"}  # fmt: skip
    assert read_line("days: mon, wed | check: yes", EVENING) == {"days": [0, 2], "check": True}
    for wrong in ("someday", "07:00 | colour: red"):
        with pytest.raises(WakeUpError):
            read_line(wrong, EVENING)


def test_a_reminder_that_doesnt_let_go():
    assert keeps_on("to take my pills at 9, and don't let go") == ("to take my pills at 9", True)
    assert keeps_on("to call mom at 9") == ("to call mom at 9", False)


@pytest.mark.parametrize(
    ("said", "want"),
    [
        ("wake me up at 7 with music", {"how": "music", "music": ""}),
        ("wake me up with loud jazz at 7", {"how": "music", "music": "jazz", "loud": True}),
        ("wake me up at 7 by playing Queen", {"how": "music", "music": "Queen"}),
        ("wake me up at 7 by calling my name", {"how": "name"}),
        ("wake me up by singing to me at 7 and then the weather",
         {"how": "sing", "then": ["the weather"]}),
        ("wake me up at 7 by saying yalla get up", {"say": "yalla get up"}),
        ("wake me up at 7 at full volume", {"loud": True}),
        ("wake me up at 7 and play some jazz", {"then": ["play some jazz"]}),  # once you're up
    ],
)  # fmt: skip
def test_how_to_wake_you_in_words(said, want):
    assert read_request(said, EVENING) == {"at": SEVEN, **want}


def test_what_isnt_a_way_to_wake_you():
    assert read_request("wake me up at 7 with the light on", EVENING) is None  # the AI reads it
    assert read_way("the light on") is None
    assert read_way("queen", answer=True) == {"how": "music", "music": "queen"}
    assert read_line("07:00 | wake by: sing | full volume: yes", EVENING) == {
        "at": SEVEN, "how": "sing", "loud": True}  # fmt: skip


def test_another_time_keeps_its_days(world):
    """Before: "make it 6:30" was refused (past today), or a weekday call rang on Saturday."""
    item = world.store.add(at=SEVEN, days=[0, 1, 2, 3, 4])
    world.now = datetime(2026, 12, 25, 12, 0)  # Friday noon
    world.store.change(item.id, at=datetime(2026, 12, 25, 6, 30))
    (item,) = world.store.all()
    assert datetime.fromisoformat(str(item.at)) == datetime(2026, 12, 28, 6, 30)  # Monday
    assert item.days == [0, 1, 2, 3, 4]
    world.store.change(item.id, days=[], at=datetime(2026, 12, 26, 9, 0))  # said: it's once now
    assert world.store.all()[0].days == []

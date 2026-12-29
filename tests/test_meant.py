"""Who are you talking to? What Abdoh hears without its name while you're also talking to
someone else (abdoh/meant.py)."""

import time

import pytest
from test_daemon import make_daemon
from test_keep_listening import TEACHER
from test_router import FakeAct

from abdoh.commands.registry import CommandRegistry
from abdoh.config import Config, load_config
from abdoh.day_chat import ChatLines
from abdoh.events import Bus
from abdoh.meant import ELSEWHERE_SECONDS, FITS, QUIET, WITH_YOU_SECONDS, YOURS, Talk, says_no
from abdoh.roles.acting import Acting
from abdoh.roles.model import parse_roles
from abdoh.router import Router
from abdoh.watch import Watch

NOT_FOR_ME = "ACTION ignore: not for me\n"


class FakeBrain:
    """Each request gets the next answer."""

    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def stream(self, prompt, image=None):
        self.asked.append((prompt, image))
        yield from self.answers.pop(0)


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def router(tmp_path):
    path = tmp_path / "commands.yaml"
    path.write_text(
        "- name: lights\n  triggers: [turn off the lights]\n  actions:\n    - say: Lights off.\n",
        encoding="utf-8",
    )
    cfg = Config(app_dir=tmp_path, memory=False)
    made = Router(cfg, CommandRegistry(path), act=FakeAct(), capture=lambda: b"screen")
    made.talk = Talk(Clock())
    return made


def lesson(router):
    roles = parse_roles([TEACHER])
    router.acting = Acting(lambda: roles)
    router.acting.current = roles[0]


def hears(router, text, **how):
    """One thing heard without the wake word, and whom it was for, as the daemon does it."""
    reply = router.handle(text, **{"aside": True, **how})
    said = reply if isinstance(reply, str) else " ".join(reply)
    router.talk.add(text, not router.ignoring)
    return said


# ----- what the AI is told -----


def test_the_ai_knows_what_youre_doing_and_what_was_said_before(router):
    lesson(router)
    router.brain = FakeBrain(("Right!",), (NOT_FOR_ME,), ("Yes, seven.",))
    hears(router, "so the pivot is seven")
    router.talk._clock.now += 5
    hears(router, "mum, I'm coming in a minute")
    router.talk._clock.now += 7
    hears(router, "is it seven again")
    first, second, third = (asked[0] for asked in router.brain.asked)
    assert "Math teacher" in first and "Heard before" not in first
    assert '"so the pivot is seven" 5 s ago (for you)' in second and YOURS in second
    assert '"mum, I\'m coming in a minute" 7 s ago (not for you)' in third and QUIET in third


def test_in_doubt_depends_on_who_you_were_talking_to():
    talk = Talk(Clock())
    assert FITS in talk.note("")
    talk.add("scroll down", True)
    assert YOURS in talk.note("")
    talk._clock.now += WITH_YOU_SECONDS + 1
    assert FITS in talk.note("")
    talk.add("did you eat", False)
    assert QUIET in talk.note("") and talk.elsewhere()
    talk._clock.now += ELSEWHERE_SECONDS + 1
    assert FITS in talk.note("") and not talk.elsewhere()


def test_strict_and_everything():
    talk = Talk(Clock())
    talk.add("scroll down", True)
    assert QUIET in talk.note("", "strict")
    assert talk.note("", "all") == ""


def test_long_talk_costs_little():
    talk = Talk(Clock())
    for _ in range(50):
        talk.add("blah " * 200, False)
    assert len(talk.note("")) < 1600


def test_said_over_a_reply_it_may_be_its_own_voice_too(router):
    from abdoh.router import OVER_REPLY

    router.brain = FakeBrain((NOT_FOR_ME,))
    router.cfg.side_talk = "all"  # nobody else is there, but Abdoh hears itself
    hears(router, "the pivot is seven", aside=OVER_REPLY)
    assert router.brain.asked[0][0].startswith(OVER_REPLY)


# ----- while you talk to someone else -----


def test_an_order_to_someone_else_isnt_a_command_by_its_words(router):
    router.brain = FakeBrain((NOT_FOR_ME,), (NOT_FOR_ME,))
    hears(router, "hi sara, how was the trip")
    assert hears(router, "turn off the lights") == ""  # she's at the switch
    assert len(router.brain.asked) == 2
    router.talk._clock.now += ELSEWHERE_SECONDS + 1
    assert hears(router, "turn off the lights") == "Lights off."  # at once, as always
    assert len(router.brain.asked) == 2


def test_with_its_name_its_a_command_as_always(router):
    router.brain = FakeBrain((NOT_FOR_ME,))
    hears(router, "hi sara, how was the trip")
    assert hears(router, "Abdoh, turn off the lights") == "Lights off."
    assert not router.talk.elsewhere()


def test_a_small_model_looks_first(router):
    asked = []
    says = iter(["No.", "yes", "unsure", ""])
    router.quick = lambda prompt, seconds: asked.append(prompt) or next(says)
    router.brain = FakeBrain((NOT_FOR_ME,), ("From the AI.",), ("From the AI.",))
    hears(router, "hi sara, how was the trip")
    assert not asked  # you weren't talking to anyone else before
    assert hears(router, "and the hotel") == "" and router.ignoring
    assert "hi sara" in asked[0] and "and the hotel" in asked[0]
    assert len(router.brain.asked) == 1  # the big one, with its picture, wasn't asked
    assert hears(router, "turn off the lights") == "Lights off."  # yes: as always
    router.talk.add("bye sara", False)
    assert hears(router, "and now the next one") == "From the AI."  # it can't tell: the AI
    router.talk.add("bye sara", False)
    assert hears(router, "and the next") == "From the AI."  # no answer in time: the same
    router.brain.answers.append(("From the AI.",))
    router.talk.add("bye sara", False)
    looks = len(asked)
    assert hears(router, "and one more") == "From the AI." and len(asked) == looks  # no waiting


def test_its_word_is_read_plainly():
    assert says_no("No.") and says_no(' "no" ') and not says_no("Nothing") and not says_no("")


# ----- it doesn't keep Abdoh listening -----


def test_other_peoples_talk_doesnt_keep_the_watch_on(router):
    router.brain = FakeBrain((NOT_FOR_ME,), ("Okay.",))
    router.watch = Watch(grab=lambda: None)
    router.watch.start("the form")
    router.watch.last_word -= 100
    before = router.watch.last_word
    hears(router, "hi sara")
    router.wasnt_for_me()
    assert router.watch.last_word == before
    hears(router, "is this field right")
    assert router.watch.last_word > before


def daemon_for(router, **cfg):
    for name, value in cfg.items():
        setattr(router.cfg, name, value)
    bus, seen = Bus(), []
    daemon = make_daemon(router, cfg=router.cfg, bus=bus)
    bus.emit = lambda kind, value=None: seen.append((kind, value))
    return daemon, seen


def test_nor_the_lesson_and_the_window_is_told(router):
    daemon, seen = daemon_for(router)
    router.quick = None
    router.brain = FakeBrain((NOT_FOR_ME,), ("Seven.",))
    daemon._last_exchange = before = time.monotonic() - 100
    daemon.handle_text("hi sara", voice=True, aside=True)
    assert ("not_for_me", "hi sara") in seen and daemon.speaker.said == []
    assert daemon._last_exchange == before
    daemon.meant_you("hi sara")  # "It was for you"
    assert daemon.speaker.said == ["Seven."] and not router.talk.elsewhere()
    assert daemon._last_exchange > before


def test_your_music_stays_while_you_talk_to_someone_else(router):
    daemon, _ = daemon_for(router)
    lower = []
    daemon._duck = lambda: lower.append(True)
    daemon._on_speech()
    assert lower == [True]
    router.talk.add("hi sara", False)
    daemon._on_speech()
    assert lower == [True]


def test_it_isnt_kept():
    chat = ChatLines(["You: hi sara", "Abdoh: Hello."])
    chat.take("history", "You: hi sara")
    chat.take("not_for_me", "hi sara")
    assert list(chat) == ["You: hi sara", "Abdoh: Hello."]
    chat.take("not_for_me", "never said")
    assert len(list(chat)) == 2


def test_an_unknown_choice_is_the_usual_one(tmp_path):
    (tmp_path / "config.yaml").write_text("side_talk: maybe\n", encoding="utf-8")
    assert load_config(tmp_path).side_talk == "smart"

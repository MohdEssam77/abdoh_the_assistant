"""Quiet times and muted chats (ABDOH_EPIC_27.md, story 368): who isn't told what, and when."""

from datetime import datetime

import pytest

from codoh.engine import app_settings, voice
from codoh.phone import views
from tests.codoh._helpers import codoh_world  # noqa: F401
from tests.codoh.test_trash import talked

LONG = "I changed `src/app.ts` and `src/list.ts`. " * 20


@pytest.fixture
def night(world):  # noqa: F811
    codoh = world.codoh
    world.said, world.rang = [], []
    codoh.on_notice = lambda text, still=None, chat="": world.said.append((text, chat))
    codoh.on_phone_notice = lambda chat, text, away=False: world.rang.append((chat, text))
    codoh.cfg.quiet_on, codoh.cfg.quiet_hours = True, "22:00-07:00"

    def at(hour, day=5):
        world.clock.now = datetime(2027, 1, day, hour, 30).timestamp()

    def runs(cid, text="It works.", phone=False):
        """A reply that was asked for earlier ends now."""
        hours = world.clock.now
        at(21, datetime.fromtimestamp(hours).day)
        assert codoh.send(cid, "Go on", by_phone=phone)["ok"]
        world.clock.now = hours
        engine = codoh._chat(cid).proc
        engine.on_event({"type": "text", "delta": text})
        engine.on_event({"type": "done"})

    world.at, world.runs = at, runs
    at(12)
    return world


def test_nothing_is_said_while_its_quiet_and_no_ai_is_asked(night):
    asked = []
    here, phone = talked(night), talked(night, "again")  # before there's an AI, which names them
    night.codoh.ask_ai = lambda prompt, seconds=0: asked.append(prompt) or "It changed two files."
    night.said.clear()
    night.at(23)
    night.runs(here, LONG)
    night.runs(phone, phone=True)
    assert (night.said, night.rang, asked) == ([], [], [])
    assert all(c["unread"] for c in night.codoh.state()["chats"])  # the list shows them


def test_a_chat_you_wrote_to_tells_you(night):
    cid = talked(night)
    night.said.clear()
    night.at(23)
    night.codoh.send(cid, "One more thing")
    night.engines[-1].on_event({"type": "text", "delta": "Done that."})
    night.engines[-1].on_event({"type": "done"})
    assert len(night.said) == 1
    night.at(23, day=6)  # the next night is another one
    assert night.codoh.quiet.holds(night.codoh._chat(cid))


def test_afterwards_one_sentence(night):
    codoh = night.codoh
    chats = [talked(night, f"chat {n}") for n in range(4)]
    night.at(23)
    for cid in chats[:3]:
        night.runs(cid)
    night.at(21)
    codoh.send(chats[3], "Install it")
    night.at(23)
    codoh._chat(chats[3]).proc.on_event({"type": "approval", "id": "a1", "tool": "Bash",
                                         "input": {"command": "npm install"}})  # fmt: skip
    night.said.clear()
    codoh.go_on_due()
    assert night.said == []
    night.at(7, day=6)
    codoh.go_on_due()
    codoh.go_on_due()
    assert night.said == [("While it was quiet, 3 chats finished and 1 needs you.", "")]


def test_what_you_looked_at_meanwhile_isnt_told_again(night):
    seen, left = talked(night, "one"), talked(night, "two")
    night.at(23)
    night.runs(seen)
    night.runs(left)
    night.codoh._put(seen, {}, read=True)
    night.said.clear()
    night.codoh.cfg.quiet_on = False
    night.codoh.go_on_due()
    assert night.said == [("While it was quiet, 1 chat finished.", left)]


def test_it_is_told_on_the_phone_when_youre_away(night):
    chats = [talked(night, "one"), talked(night, "two")]
    night.at(23)
    for cid in chats:
        night.runs(cid)
    night.at(8, day=6)
    night.codoh.away = lambda: True
    night.codoh.go_on_due()
    assert [text for _, text in night.rang] == ["While it was quiet, 2 chats finished."]


def test_a_muted_chat_never_speaks_up(night):
    codoh, cid = night.codoh, talked(night)
    before = codoh.store.chats()[0]["updated"]
    assert codoh.mute(cid)["ok"] and not codoh.mute("nope")["ok"]
    night.said.clear()
    night.runs(cid, phone=True)
    night.at(23)
    night.runs(cid)
    night.at(8, day=6)
    codoh.go_on_due()
    assert (night.said, night.rang) == ([], [])
    row = views.chats(codoh.state())["chats"][0]
    assert row["muted"] and row["mute"] and row["unread"]
    assert codoh.store.chats()[0]["updated"] >= before
    views.post(codoh, "/api/codoh/mute", {"id": cid, "on": False}, False)
    night.at(12)
    night.runs(cid)
    assert len(night.said) == 1


def test_off_unless_you_switch_it_on(world):  # noqa: F811
    from codoh.config import CodohConfig

    assert CodohConfig().quiet_on is False
    assert not world.codoh.quiet.now()


@pytest.mark.parametrize(
    ("said", "want"),
    [("22:00 07:00", "22:00-07:00"), ("from 10 to 7", "22:00-07:00"), ("off", "off"),
     ("10 pm to 7 am", "22:00-07:00"), ("from 12 to 8", "00:00-08:00"), ("on", "on"),
     ("9:30 pm to 6:15 am", "21:30-06:15"), ("1 pm to 2 pm", "13:00-14:00"),
     ("midnight to 8", "00:00-08:00"), ("13:00 to 14:30", "13:00-14:30"),
     ("22:00 22:00", None), ("sometimes", None), ("30 to 7", None)],
)  # fmt: skip
def test_the_times_as_theyre_said(said, want):
    assert app_settings.quiet_times(said) == want


def test_by_asking(night):
    codoh, cid = night.codoh, talked(night)
    codoh.cfg.quiet_on = False
    codoh.change_settings = lambda patch: vars(codoh.cfg).update(patch) or {"ok": True}
    assert voice.act(codoh, "setting | quiet times | 23:00-08:00").done == (
        "Quiet times: 23:00 to 08:00."
    )
    assert (codoh.cfg.quiet_on, codoh.cfg.quiet_hours) == (True, "23:00-08:00")
    assert voice.act(codoh, "setting | quiet times | off").done == "Quiet times: off."
    assert (codoh.cfg.quiet_on, codoh.cfg.quiet_hours) == (False, "23:00-08:00")
    assert "quiet times: off now" in voice.wishes(codoh)
    assert "is muted" in voice.act(codoh, "mute | this", chat=cid).done
    assert codoh.store.chats()[0]["muted"]
    assert "not muted" in voice.act(codoh, "unmute | this", chat=cid).done

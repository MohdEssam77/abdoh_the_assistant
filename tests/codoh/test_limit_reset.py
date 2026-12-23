"""A chat stopped by a used-up limit goes on by itself when the limit resets."""

from __future__ import annotations

import pytest

from abdoh_core.ai import health
from codoh.config import load_config, save_config
from codoh.engine.manager import GO_ON, RESET_LATE, RESET_TRIES
from tests.codoh._helpers import codoh_world, items_of  # noqa: F401
from tests.codoh.test_files_again import got, with_files
from tests.codoh.test_steps_talk import BOTH, IN_TURN, ends, running

HOUR = 3600.0


def hits(world, engine=None, hours: float = 2, **fields) -> float:
    """The agent's plan ran out; it resets in `hours`. Returns when the chat goes on."""
    world.clock.now += 60  # it worked for a minute
    resets = world.clock.now + hours * HOUR
    event = {"type": "done", "ok": False, "error": "You hit your limit.", "limit": True}
    (engine or world.engines[-1]).on_event({**event, "resets_at": resets, **fields})
    return resets + 60


def at(world, when: float) -> None:
    world.clock.now = when
    world.codoh.tidy()


def stopped(world, text: str = "build the parser", **how) -> str:
    cid = world.new_chat()
    assert world.codoh.send(cid, text, **how)["ok"]
    world.engines[-1].on_event({"type": "session", "id": "s1"})
    return cid


def card(world, cid: str) -> dict:
    return items_of(world.codoh, cid, "wait")[-1]


def test_it_goes_on_when_the_limit_resets(world):
    cid = stopped(world)
    agent = world.engines[-1]
    world.codoh.send(cid, "then write the docs", route="after")
    due = hits(world)
    waits, page = card(world, cid), world.codoh.chat(cid)
    assert waits["text"].startswith("Claude's limit is used up until ") and waits["on"]
    assert waits["then"] == "It goes on by itself then." and waits["state"] == "waiting"
    assert items_of(world.codoh, cid, "error") == [] and not page["running"]
    assert page["chat"]["goes_on_at"] == world.codoh.state()["chats"][0]["goes_on_at"] == due
    at(world, due - 1)
    assert len(agent.sent) == 1
    at(world, due)
    assert agent.sent == ["build the parser"] * 2  # nothing was done yet: asked again
    assert card(world, cid)["state"] == "went" and world.codoh.chat(cid)["running"]
    assert not world.codoh.state()["chats"][0]["goes_on_at"]
    assert len(items_of(world.codoh, cid, "user")) == 1  # it isn't in the chat twice
    ends(agent)
    assert agent.sent[-1] == "then write the docs"  # what waited in the queue follows it


def test_what_it_had_begun_goes_on_where_it_stopped(world):
    cid = stopped(world)
    agent = world.engines[-1]
    agent.on_event({"type": "text", "delta": "First I look at the grammar."})
    due = hits(world)
    at(world, due + 5 * HOUR)  # the computer slept: it goes on as soon as it's back
    assert agent.sent[-1] == GO_ON and world.codoh.chat(cid)["running"]


def test_its_files_go_again_and_a_restart_forgets_nothing(world):
    cid = world.new_chat()
    world.codoh.send(cid, "match this design", attachments=with_files(world, cid), by_phone=True)
    due = hits(world)
    world.codoh.close_all()
    health.clear_all()
    world.codoh = world.make_manager()
    at(world, due)
    text, images = got(world.engines[-1].sent[-1])
    assert text.startswith("match this design") and images == ["screen.png"]
    assert len(world.engines) == 2 and world.codoh._chat(cid).phone  # the phone hears of it


@pytest.mark.parametrize("goal", [IN_TURN, BOTH])
def test_steps_go_on_with_the_one_that_was_stopped(world, goal):
    cid = running(world, goal)
    first, others = world.engines[0], world.engines[1:]
    due = hits(world, first)
    for other in others:
        ends(other)
    run = items_of(world.codoh, cid, "steps")[-1]["run"]
    assert run["state"] == "failed" and card(world, cid)["on"]
    at(world, due)
    run = items_of(world.codoh, cid, "steps")[-1]["run"]
    assert run["state"] == "running" and run["steps"][0]["state"] == "running"
    assert world.engines[-1].sent[-1] == first.sent[0] and card(world, cid)["state"] == "went"


def test_you_decide_whether_it_waits(world):
    cid = stopped(world)
    agent = world.engines[-1]
    due = hits(world)
    assert world.codoh.go_on(cid, "off")["ok"] and not card(world, cid)["on"]
    at(world, due + 1)
    assert len(agent.sent) == 1
    assert world.codoh.go_on(cid, "now")["ok"] and len(agent.sent) == 2
    due = hits(world)
    world.codoh.go_on(cid, "off")
    assert world.codoh.go_on(cid, "on")["ok"] and card(world, cid)["on"]
    at(world, due)
    assert len(agent.sent) == 3
    assert not world.codoh.go_on(cid, "now")["ok"]  # it went on already


def test_a_far_reset_or_the_setting_off_only_offers_it(world, tmp_path):
    cid = stopped(world)
    due = hits(world, hours=90)  # a weekly limit
    waits = card(world, cid)
    assert not waits["on"] and not waits["clock"].startswith("at ")  # with its day
    at(world, due)
    assert len(world.engines[-1].sent) == 1
    assert world.codoh.go_on(cid, "on")["ok"] and len(world.engines[-1].sent) == 2

    save_config(world.cfg, {"go_on_after_limit": False})
    assert not load_config(app_dir=world.cfg.app_dir).go_on_after_limit
    world.cfg.go_on_after_limit = False
    hits(world)
    assert not card(world, cid)["on"] and not world.codoh.state()["chats"][0]["goes_on_at"]


@pytest.mark.parametrize("instead", ["message", "edit", "stop"])
def test_something_else_you_do_ends_the_wait(world, instead):
    if instead == "stop":
        cid = running(world, IN_TURN)
        due = hits(world)
        assert world.codoh.steps_action(cid, "stop")["ok"]
    else:
        cid = stopped(world)
        due = hits(world)
    if instead == "message":
        world.codoh.send(cid, "never mind, fix the typo")
        ends(world.engines[-1])
        assert card(world, cid)["state"] == "over"
    elif instead == "edit":
        user = items_of(world.codoh, cid, "user")[0]
        undo = world.codoh.rewind(cid, user["id"])["undo"]
        assert world.codoh.rewind_undo(cid, undo)["ok"] and card(world, cid)["state"] == "over"
    asked = [len(e.sent) for e in world.engines]
    at(world, due)
    assert [len(e.sent) for e in world.engines] == asked
    assert not world.codoh.state()["chats"][0]["goes_on_at"]


def test_a_limit_that_stays_used_up_isnt_tried_forever(world):
    cid = stopped(world)
    due = hits(world)
    for _ in range(RESET_TRIES):
        at(world, due)
        due = hits(world, hours=0.1)
    assert len(items_of(world.codoh, cid, "wait")) == 1  # one card, not one for each try
    assert not card(world, cid)["on"]
    at(world, due)
    assert len(world.engines[-1].sent) == 1 + RESET_TRIES
    world.codoh.go_on(cid, "now")
    ends(world.engines[-1])  # it works again: the next time it waits again
    world.codoh.send(cid, "and the docs")
    hits(world)
    assert card(world, cid)["on"]


def test_it_goes_on_with_the_plan_thats_back_first(world):
    world.chatgpt = True
    cid = stopped(world)
    hits(world, hours=5)  # it moves to ChatGPT
    codex = world.engines[-1]
    assert codex.agent == "codex"
    back = world.clock.now + 5 * HOUR + 60
    hits(world, codex, hours=30)
    waits = card(world, cid)
    assert waits["text"].startswith("Your ChatGPT plan's limit is used up until")
    assert waits["then"].endswith("with Claude.") and waits["on"]
    at(world, back)
    assert world.engines[-1].agent == "claude" and "build the parser" in world.engines[-1].sent[-1]


def test_nobody_said_when_so_its_an_error_as_before(world):
    cid = stopped(world)
    hits(world, resets_at=None)
    assert items_of(world.codoh, cid, "wait") == []
    assert items_of(world.codoh, cid, "error")[-1]["text"] == "You hit your limit."


def test_long_after_it_only_offers_to_go_on(world):
    cid = stopped(world)
    due = hits(world)
    at(world, due + RESET_LATE + 60)  # Codoh was closed over the weekend
    assert len(world.engines[-1].sent) == 1 and not card(world, cid)["on"]
    assert not world.codoh.state()["chats"][0]["goes_on_at"]


def test_a_fork_doesnt_wait_too(world):
    cid = stopped(world)
    world.engines[-1].on_event({"type": "text", "delta": "Half of it."})
    due = hits(world)
    fork = world.codoh.fork(cid)["chat"]["id"]
    assert card(world, fork)["state"] == "over" and card(world, cid)["state"] == "waiting"
    at(world, due)
    assert world.codoh.chat(cid)["running"] and not world.codoh.chat(fork)["running"]


def test_you_are_told_until_when_and_that_it_goes_on(world):
    told = []
    world.codoh.on_notice = lambda text, still=None, chat="": told.append(text)
    cid = stopped(world, by_voice=True)
    hits(world)
    assert told[-1].startswith("Codoh stopped: Claude's limit is used up until ")
    assert told[-1].endswith("It goes on by itself then.")
    world.codoh.go_on(cid, "off")
    assert len(told) == 1


def test_by_voice_and_what_abdoh_knows_of_it(world):
    from codoh.engine import report, voice

    assert voice.act(world.codoh, "limit | wait").said  # none waits: it says so
    cid = stopped(world)
    due = hits(world)
    told = report.report(world.codoh, "what is Codoh doing?", now=world.clock.now)
    assert "Claude's limit is used up until" in told and "It goes on by itself then." in told
    assert voice.act(world.codoh, "limit | don't wait").said == "" and not card(world, cid)["on"]
    told = report.report(world.codoh, "what is Codoh doing?", now=world.clock.now)
    assert "It won't go on by itself" in told
    world.codoh.viewing = world.new_chat()  # another chat is open: it's about the one that waits
    world.codoh.go_on(cid, "on")
    assert voice.act(world.codoh, "limit | go on now").chat == cid
    assert len(world.engines[-1].sent) == 2 and card(world, cid)["then"].startswith("It went on at")
    assert world.clock.now < due


def test_the_phone_shows_it_and_decides_too(world):
    from codoh.phone import views

    cid = stopped(world)
    hits(world)
    home = views.home(world.codoh)
    assert home["chats"][0]["goes_on_at"]
    shown = views.chat(world.codoh, cid, 0)["items"][-1]
    assert shown["kind"] == "wait" and shown["on"] and shown["clock"][3:] in shown["text"]
    assert views.post(world.codoh, "/api/codoh/go_on", {"id": cid, "how": "off"}, False)["ok"]
    assert views.pulse(views.home(world.codoh)) != home["pulse"]  # its list hears of it
    with pytest.raises(ValueError):
        views.post(world.codoh, "/api/codoh/go_on", {"id": cid, "how": "maybe"}, False)

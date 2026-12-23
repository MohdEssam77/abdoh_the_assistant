"""What you write while a chat's steps run: it reaches them, or goes when they end."""

from __future__ import annotations

import pytest

from tests.codoh._helpers import codoh_world, items_of  # noqa: F401

BOTH = "Use Opus 5.5 to design the backend and Sonnet 5.5 to design the frontend at the same time"
IN_TURN = "Plan the fix with Opus, then implement it with Sonnet"
TALK = "Let Opus and Sonnet discuss the plan for 1 round"


def running(world, text: str) -> str:
    world.codoh._background = lambda work: work()
    cid = world.new_chat()
    assert world.codoh.send(cid, text)["steps"], text
    assert world.codoh.steps_action(cid, "run")["ok"]
    return cid


def ends(engine, text: str = "Done.", **fields) -> None:
    if text:
        engine.on_event({"type": "text", "delta": text})
    engine.on_event({"type": "done", "ok": True, **fields})


def waiting(world, cid: str) -> list[str]:
    return [q["text"] for q in world.codoh.chat(cid)["queue_items"]]


@pytest.mark.parametrize("route", ["", "steer", "after"])
def test_steps_side_by_side_what_you_write_goes_when_they_end(world, route):
    cid = running(world, BOTH)
    opus, sonnet = world.engines
    world.codoh.ask_ai = lambda prompt, seconds=0: '{"route": "steer"}'
    assert world.codoh.send(cid, "write the docs too", route=route)["queued"]
    assert waiting(world, cid) == ["write the docs too"]
    ends(opus)
    assert waiting(world, cid) == ["write the docs too"]  # the other one still works
    ends(sonnet)
    page = world.codoh.chat(cid)
    assert page["queue_items"] == [] and page["running"]
    assert "write the docs too" in world.engines[-1].sent[-1]


def test_written_during_a_discussions_last_turn_it_goes_when_that_ends(world):
    cid = running(world, TALK)
    ends(world.engines[-1], "Use a queue. NOT AGREED")
    ends(world.engines[-1], "I'd use a stream. NOT AGREED")
    run = items_of(world.codoh, cid, "steps")[-1]["run"]
    assert run["steps"][0]["phase"] == "final"
    world.codoh.send(cid, "now build it")
    ends(world.engines[-1], "The plan: a queue.")
    page = world.codoh.chat(cid)
    assert page["queue_items"] == [] and page["running"]
    assert "now build it" in world.engines[-1].sent[-1]

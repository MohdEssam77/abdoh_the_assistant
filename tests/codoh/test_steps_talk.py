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


def test_for_one_of_the_agents_side_by_side_it_reaches_that_one(world):
    cid = running(world, BOTH)
    opus, sonnet = world.engines
    assert world.codoh.to_agent(cid, "Sonnet", "use a dark header")["ok"]
    entry = world.codoh.chat(cid)["queue_items"][0]
    assert (entry["text"], entry["target"]["name"]) == ("use a dark header", "Sonnet 5.5")
    ends(opus)
    ends(sonnet, "A light header.")  # its step goes on with what you said
    assert sonnet.sent[-1] == "use a dark header" and len(opus.sent) == 1
    header = items_of(world.codoh, cid, "step")[1]
    assert header["state"] == "running" and world.codoh.chat(cid)["running"]
    assert items_of(world.codoh, cid, "user")[-1]["section"] == header["id"]
    ends(sonnet, "A dark header.")
    run = items_of(world.codoh, cid, "steps")[-1]["run"]
    assert run["state"] == "done" and run["steps"][1]["answer"] == "A dark header."


def test_for_an_agent_that_stopped_it_waits_in_the_queue(world):
    cid = running(world, BOTH)
    opus, sonnet = world.engines
    assert world.codoh.to_agent(cid, "Sonnet", "use a dark header")["ok"]
    ends(opus)
    sonnet.on_event({"type": "done", "error": "It broke."})
    page = world.codoh.chat(cid)
    assert waiting(world, cid) == ["use a dark header"] and page["paused"] and not page["running"]


@pytest.mark.parametrize("goal", [IN_TURN, BOTH])
def test_stop_and_send_stops_the_steps_and_sends_it(world, goal):
    cid = running(world, goal)
    working = list(world.engines)
    assert world.codoh.send(cid, "do something else", route="stop")["ok"]
    assert all(e.interrupted for e in working)
    for engine in working:
        engine.on_event({"type": "done", "stopped": True})
    assert items_of(world.codoh, cid, "steps")[-1]["run"]["state"] == "stopped"
    assert "do something else" in world.engines[-1].sent[-1]
    assert waiting(world, cid) == [] and world.codoh.chat(cid)["running"]


@pytest.mark.parametrize("goal", [IN_TURN, BOTH])
def test_a_question_on_the_side_is_answered_while_steps_run(world, goal):
    cid = running(world, goal)
    world.codoh.ask_ai = lambda prompt, seconds=0: "It plans the backend."
    assert world.codoh.send(cid, "what is it doing?", route="side")["route"] == "side"
    assert items_of(world.codoh, cid, "side")[-1]["text"] == "It plans the backend."
    assert waiting(world, cid) == [] and not any(e.interrupted for e in world.engines)


@pytest.mark.parametrize("goal", [IN_TURN, BOTH])
def test_stop_keeps_what_waits_for_the_steps(world, goal):
    cid = running(world, goal)
    world.codoh.send(cid, "write the docs too", route="after")
    world.codoh.steps_action(cid, "stop")
    for engine in list(world.engines):
        engine.on_event({"type": "done", "stopped": True})
    page = world.codoh.chat(cid)
    assert page["paused"] and waiting(world, cid) == ["write the docs too"]
    assert items_of(world.codoh, cid, "note")[-1]["text"] == "Stopped. 1 waiting."


@pytest.mark.parametrize("goal", [IN_TURN, BOTH])
def test_send_now_says_that_a_step_cant_take_it_yet(world, goal):
    cid = running(world, goal)
    world.codoh.send(cid, "write the docs too")
    entry = world.codoh.chat(cid)["queue_items"][0]
    refused = world.codoh.queue_send_now(cid, entry["id"])
    assert not refused["ok"] and "when that step is done" in refused["error"]
    assert waiting(world, cid) == ["write the docs too"]
    assert not any(e.interrupted for e in world.engines)


def test_skip_keeps_what_waits_for_the_next_step(world):
    cid = running(world, IN_TURN)
    world.codoh.send(cid, "write the docs too")
    assert world.codoh.steps_action(cid, "skip")["ok"]
    world.engines[-1].on_event({"type": "done", "stopped": True})
    assert waiting(world, cid) == ["write the docs too"] and world.codoh.chat(cid)["running"]
    ends(world.engines[-1])
    assert waiting(world, cid) == [] and world.engines[-1].sent[-1] == "write the docs too"


def test_side_by_side_a_used_up_plan_hands_its_step_to_the_next_one(world):
    world.chatgpt = True
    cid = running(world, BOTH)
    opus, sonnet = world.engines
    limit = {"type": "done", "ok": False, "error": "limit", "limit": True,
             "resets_at": world.clock.now + 3600}  # fmt: skip
    opus.on_event({"type": "text", "delta": "The backend"})
    opus.on_event(limit)
    codex = world.engines[2]  # it starts that step again, while the other one works on
    assert codex.agent == "codex" and "design the backend" in codex.sent[0]
    page = world.codoh.chat(cid)
    assert page["running"] and page["status"] == "2 agents working" and opus.closed
    notes = [i["text"] for i in items_of(world.codoh, cid, "note")]
    assert notes[-1].startswith("Claude's limit is used up until") and "ChatGPT" in notes[-1]
    headers = items_of(world.codoh, cid, "step")
    assert [h["state"] for h in headers] == ["moved", "running", "running"]
    assert world.codoh.state()["limited_until"] == world.clock.now + 3600  # Claude rests
    ends(codex, "A backend.")
    ends(sonnet, "A frontend.")
    run = items_of(world.codoh, cid, "steps")[-1]["run"]
    assert run["state"] == "done" and [s["answer"] for s in run["steps"]] == [
        "A backend.", "A frontend."]  # fmt: skip


def test_side_by_side_without_another_plan_the_step_fails_and_says_so(world):
    cid = running(world, BOTH)
    opus, sonnet = world.engines
    opus.on_event({"type": "done", "limit": True, "resets_at": world.clock.now + 3600})
    ends(sonnet)
    run = items_of(world.codoh, cid, "steps")[-1]["run"]
    assert [s["state"] for s in run["steps"]] == ["failed", "done"] and run["state"] == "failed"
    assert "limit is used up" in run["steps"][0]["error"] and len(world.engines) == 2


def test_a_run_put_away_just_as_a_step_ends_breaks_nothing(world, monkeypatch):
    """Before: an error in the background, when you stopped it in that moment."""
    cid = running(world, BOTH)
    chat = world.codoh._chat(cid)
    chat.run["steps"].append({**chat.run["steps"][0], "state": "waiting"})  # one more after them
    first, engine = world.engines
    ends(first)

    def put_away():
        chat.data["run"] = ""

    monkeypatch.setattr(engine, "close", put_away)
    went = []
    monkeypatch.setattr(world.codoh, "_go", lambda *a: went.append(a))
    ends(engine)
    assert went == [] and chat.run is None

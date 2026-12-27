"""The messages written while Codoh works, waiting in the queue: each goes, to its model."""

from __future__ import annotations

import pytest

from tests.codoh._helpers import codoh_world, items_of  # noqa: F401


def busy(world) -> str:
    """A chat that works on something."""
    cid = world.new_chat()
    assert world.codoh.send(cid, "build the parser")["ok"]
    return cid


def said(world, cid: str) -> list[str]:
    return [i["text"] for i in items_of(world.codoh, cid, "user")]


@pytest.mark.parametrize("how", ["send next", "send now", "stop and send", "edit"])
def test_a_message_for_another_model_goes_to_it_however_its_sent(world, how):
    codoh = world.codoh
    cid = busy(world)
    agent = world.engines[-1]
    assert codoh.send(cid, "write the docs", target="claude:sonnet") == {"ok": True, "queued": True}
    entry = codoh.chat(cid)["queue_items"][0]
    if how == "stop and send":
        assert codoh.queue_send_now(cid, entry["id"])["ok"] and agent.interrupted
        agent.on_event({"type": "done", "stopped": True})
    elif how == "edit":  # kept when the reply is over: it goes then
        codoh.queue_hold(cid, entry["id"], True)
        agent.on_event({"type": "done"})
        assert codoh.queue_edit(cid, entry["id"], "write the docs")["ok"]
    else:
        codoh.stop(cid)
        agent.on_event({"type": "done", "stopped": True})  # the queue is paused
        assert codoh.chat(cid)["paused"]
        go = codoh.queue_resume if how == "send next" else codoh.queue_send_now
        assert go(cid, *([] if how == "send next" else [entry["id"]]))["ok"]
    assert said(world, cid) == ["build the parser", "write the docs"]
    assert ("model", "sonnet") in agent.changes and agent.sent[-1].startswith("write the docs")
    assert codoh.chat(cid)["queue_items"] == []


def test_a_queued_message_that_cant_go_waits_again(world):
    codoh = world.codoh
    cid = busy(world)
    codoh.send(cid, "then the tests", route="after")
    moved = world.project.rename(world.tmp_path / "moved")
    world.engines[-1].on_event({"type": "done"})  # its folder is gone: it can't go
    page = codoh.chat(cid)
    assert [q["text"] for q in page["queue_items"]] == ["then the tests"] and page["paused"]
    assert said(world, cid) == ["build the parser"]
    moved.rename(world.project)
    assert codoh.queue_resume(cid)["ok"]
    assert said(world, cid)[-1] == "then the tests" and codoh.chat(cid)["queue_items"] == []


def test_an_edited_message_goes_to_the_model_its_words_name_now(world):
    codoh = world.codoh
    cid = busy(world)
    agent = world.engines[-1]
    codoh.send(cid, "@sonnet write the docs")

    def edited(text: str) -> dict:
        entry = codoh.chat(cid)["queue_items"][0]
        return codoh.queue_edit(cid, entry["id"], text)

    assert edited("@sonnet write the README")["ok"]
    entry = codoh._chat(cid).queue[0]
    assert (entry["raw"], entry["match"]["model"]) == ("write the README", "sonnet")
    assert edited("@opus write the README")["ok"]
    assert codoh._chat(cid).queue[0]["match"]["model"] == "opus"
    refused = edited("@claude-9 write the README")  # not one of the models: said, and kept
    assert not refused["ok"] and codoh._chat(cid).queue[0]["text"] == "@opus write the README"
    assert edited("write the README")["ok"]  # no name anymore: the chat's own model
    assert codoh._chat(cid).queue[0]["match"] is None
    agent.on_event({"type": "done"})
    assert agent.sent[-1].startswith("write the README")


def test_an_edited_message_keeps_the_model_it_was_queued_for(world):
    codoh = world.codoh
    cid = busy(world)
    codoh.send(cid, "write the docs", target="claude:sonnet")
    entry = codoh.chat(cid)["queue_items"][0]
    assert codoh.queue_edit(cid, entry["id"], "write the README")["ok"]
    assert codoh._chat(cid).queue[0]["match"]["model"] == "sonnet"


def test_an_edited_message_can_change_its_files(world):
    codoh = world.codoh
    cid = busy(world)
    for name in ("first.txt", "second.txt"):
        (world.project / name).write_text(name)
    first, second = ({"id": n, "name": n, "rel": n} for n in ("first.txt", "second.txt"))
    codoh.send(cid, "read these", attachments=[first], route="after")
    entry = codoh.chat(cid)["queue_items"][0]
    assert codoh.queue_edit(cid, entry["id"], "read these")["ok"]  # the words alone: files stay
    assert [a["name"] for a in codoh.chat(cid)["queue_items"][0]["attachments"]] == ["first.txt"]
    assert codoh.queue_edit(cid, entry["id"], "read this", [second])["ok"]
    assert [a["name"] for a in codoh.chat(cid)["queue_items"][0]["attachments"]] == ["second.txt"]
    world.engines[-1].on_event({"type": "done"})
    assert "second.txt" in world.engines[-1].sent[-1]
    assert "first.txt" not in world.engines[-1].sent[-1]
    assert codoh.queue_edit(cid, entry["id"], "too late")["gone"]


@pytest.mark.parametrize("how", ["send now", "stop and send"])
def test_it_goes_when_the_reply_ends_just_as_you_say_so(world, monkeypatch, how):
    codoh = world.codoh
    cid = busy(world)
    agent, stop = world.engines[-1], codoh.stop

    def ended_first(chat_id):  # the reply ends by itself before Stop reaches it
        monkeypatch.setattr(codoh, "stop", stop)
        codoh._chat(chat_id).queue, waiting = [], codoh._chat(chat_id).queue
        agent.on_event({"type": "done"})
        codoh._chat(chat_id).queue = waiting
        return stop(chat_id)

    monkeypatch.setattr(codoh, "stop", ended_first)
    monkeypatch.setattr(codoh, "_background", lambda work: work())
    if how == "send now":
        codoh.send(cid, "write the docs", target="claude:sonnet")
        assert codoh.queue_send_now(cid, codoh.chat(cid)["queue_items"][0]["id"])["ok"]
    else:
        assert codoh.send(cid, "write the docs", route="stop")["ok"]
    assert agent.sent[-1].startswith("write the docs") and not agent.interrupted
    assert codoh.chat(cid)["queue_items"] == []


def test_the_queue_is_still_there_after_a_restart(world):
    codoh = world.codoh
    cid = busy(world)
    codoh.send(cid, "write the docs", target="claude:sonnet")
    codoh.send(cid, "then the tests", route="after")
    codoh.send(cid, "not this one", route="after")
    codoh.queue_remove(cid, codoh.chat(cid)["queue_items"][2]["id"])
    codoh.close_all()
    again = world.codoh = world.make_manager()
    page = again.chat(cid)
    assert [q["text"] for q in page["queue_items"]] == ["write the docs", "then the tests"]
    assert page["paused"] and not page["running"]  # nothing goes by itself
    assert again.queue_resume(cid)["ok"]
    agent = world.engines[-1]
    assert agent.settings["model"] == "sonnet" and agent.sent[-1].startswith("write the docs")
    agent.on_event({"type": "done"})
    assert agent.sent[-1].startswith("then the tests")
    assert world.make_manager().chat(cid)["queue_items"] == []  # sent once, not again


def test_edit_from_here_keeps_what_waits_in_the_queue(world):
    codoh = world.codoh
    cid = busy(world)
    codoh.send(cid, "then the tests", route="after")
    codoh.stop(cid)
    world.engines[-1].on_event({"type": "done", "stopped": True})
    first = items_of(codoh, cid, "user")[0]["id"]
    assert codoh.rewind(cid, first)["ok"]
    page = codoh.chat(cid)
    assert [q["text"] for q in page["queue_items"]] == ["then the tests"] and page["paused"]


@pytest.mark.parametrize("why", ["limit", "error"])
@pytest.mark.parametrize("target", ["", "claude:sonnet"])
def test_a_reply_that_fails_leaves_the_queue_waiting(world, why, target):
    codoh = world.codoh
    cid = busy(world)
    agent = world.engines[-1]
    codoh.send(cid, "write the docs", route="after", target=target)
    codoh.send(cid, "then the tests", route="after", target=target)
    failed = {"type": "done", "ok": False, "error": "It didn't work."}
    agent.on_event({**failed, "limit": True} if why == "limit" else failed)
    page = codoh.chat(cid)
    assert said(world, cid) == ["build the parser"] and len(agent.sent) == 1
    assert [q["text"] for q in page["queue_items"]] == ["write the docs", "then the tests"]
    assert page["paused"] and not page["running"]  # "Stopped. 2 messages wait": Send next
    assert codoh.send(cid, "build the parser")["ok"]  # Try again: they follow it
    assert not codoh.chat(cid)["paused"]
    agent.on_event(failed)
    assert codoh.chat(cid)["paused"] and len(agent.sent) == 2
    assert codoh.queue_resume(cid)["ok"]
    assert "write the docs" in agent.sent[-1] and len(agent.sent) == 3


def test_a_step_that_fails_leaves_what_you_wrote_for_it(world):
    codoh = world.codoh
    cid = world.new_chat()
    assert codoh.send(cid, "Plan the fix with Opus, then implement it with Sonnet")["steps"]
    assert codoh.steps_action(cid, "run")["ok"]
    codoh.send(cid, "keep it short")
    world.engines[-1].on_event({"type": "done", "ok": False, "error": "It didn't work."})
    page = codoh.chat(cid)
    assert page["paused"] and [q["text"] for q in page["queue_items"]] == ["keep it short"]
    assert codoh.steps_action(cid, "retry")["ok"] and not codoh.chat(cid)["paused"]
    agent = world.engines[-1]
    agent.on_event({"type": "done", "ok": True})  # it goes to the same step
    assert agent.sent[-1].startswith("keep it short") and codoh.chat(cid)["queue_items"] == []


def test_a_queue_emptied_by_hand_isnt_paused_the_next_time(world):
    codoh = world.codoh
    cid = busy(world)
    agent = world.engines[-1]
    codoh.send(cid, "write the docs", route="after")
    codoh.stop(cid)
    agent.on_event({"type": "done", "stopped": True})  # "Stopped. 1 waiting."
    codoh.queue_remove(cid, codoh.chat(cid)["queue_items"][0]["id"])
    codoh.send(cid, "fix the parser")
    codoh.send(cid, "then the tests", route="after")
    assert not codoh.chat(cid)["paused"]
    agent.on_event({"type": "done"})
    assert agent.sent[-1].startswith("then the tests") and codoh.chat(cid)["running"]


@pytest.mark.parametrize("goal", ["build the parser", "Plan it with Opus, then do it with Sonnet"])
def test_the_word_stop_stops_it_and_isnt_a_message_for_the_agent(world, goal):
    codoh = world.codoh
    codoh._background = lambda work: work()
    cid = world.new_chat()
    if codoh.send(cid, goal).get("steps"):
        assert codoh.steps_action(cid, "run")["ok"]
    agent = world.engines[-1]
    assert codoh.send(cid, "Stop!")["ok"] and agent.interrupted
    agent.on_event({"type": "done", "stopped": True})
    page = codoh.chat(cid)
    assert len(agent.sent) == 1 and not page["running"] and page["queue_items"] == []
    assert said(world, cid) == [goal]


def test_another_agent_isnt_told_what_was_never_asked(world):
    codoh = world.codoh
    codoh._background = lambda work: work()
    codoh.ask_ai = lambda prompt, seconds=0: '{"route": "after"}'
    world.chatgpt = True
    cid = busy(world)
    codoh.send(cid, "rewrite it in Rust")  # Codoh queues it, and you take it out again
    codoh.queue_remove(cid, codoh.chat(cid)["queue_items"][0]["id"])
    codoh.send(cid, "write the docs")
    codoh.send(cid, "thanks!")
    agent = world.engines[-1]
    agent.on_event({"type": "text", "delta": "The parser is built."})
    agent.on_event({"type": "done"})  # the docs go now
    agent.on_event({"type": "done"})
    assert codoh.configure(cid, {"model": "chatgpt:"})["ok"]
    codoh.send(cid, "check it")
    told = world.engines[-1].sent[-1]
    assert world.engines[-1].agent == "codex" and told.count("User: write the docs") == 1
    assert "Rust" not in told and "thanks" not in told and "User: build the parser" in told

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

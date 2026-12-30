"""What the open chat's page gets, on the computer and the phone: its call waits in Codoh until
something changes, and long outputs come when a step is opened."""

import threading
import time

import pytest

from codoh.phone import views
from codoh.ui.api import CodohApi, CodohUiState
from tests.codoh._helpers import codoh_world  # noqa: F401


@pytest.fixture
def chat(world):
    """A chat with a reply under way, and what the page has of it."""
    cid = world.new_chat()
    assert world.codoh.send(cid, "build the parser")["ok"]
    return cid


def asking(ask):
    got = []
    thread = threading.Thread(target=lambda: got.append(ask()), daemon=True)
    thread.start()
    time.sleep(0.05)
    assert not got  # it waits
    return got, thread


def changes(world, cid, how):
    if how == "text":
        world.engines[-1].on_event({"type": "text", "delta": "On it."})
    elif how == "queued":
        world.codoh.send(cid, "then the tests", route="after")
    elif how == "renamed":  # nothing in the conversation changed
        world.codoh.rename(cid, "The parser")
    elif how == "deleted":
        world.codoh.delete(cid)
    else:
        world.codoh.let_go()


@pytest.mark.parametrize("how", ["text", "queued", "renamed", "deleted", "Codoh closes"])
def test_the_page_hears_of_a_change_at_once(world, chat, how):
    has = world.codoh.chat(chat)
    got, thread = asking(lambda: world.codoh.chat(chat, has["rev"], wait=20, seen=has["mark"]))
    began = time.monotonic()
    changes(world, chat, how)
    thread.join(5)
    assert got and time.monotonic() - began < 2
    if how == "text":
        assert [i["text"] for i in got[0]["items"] if i["kind"] == "assistant"] == ["On it."]
    elif how == "deleted":
        assert not got[0]["ok"]
    else:
        assert (got[0]["mark"] == has["mark"]) == (how == "Codoh closes")


def test_nothing_new_so_it_answers_when_the_time_is_up(world, chat):
    has = world.codoh.chat(chat)
    began = time.monotonic()
    found = world.codoh.chat(chat, has["rev"], wait=0.2, seen=has["mark"])
    assert found["items"] == [] and found["mark"] == has["mark"]
    assert 0.15 < time.monotonic() - began < 2


def test_a_phone_page_from_before_waits_too(world, chat):
    """It doesn't say what it has seen, only up to which revision: never one call after another."""
    has = views.chat(world.codoh, chat, 0)
    got, thread = asking(lambda: views.chat(world.codoh, chat, has["rev"], 20))
    changes(world, chat, "text")
    thread.join(5)
    assert got[0]["items"][-1]["text"] == "On it."


def test_a_long_output_comes_when_its_step_is_opened(world, chat):
    """They're three quarters of a long chat, and stay folded nearly always."""
    long = "line\n" * 20_000
    for tool, output in (("t1", "ok"), ("t2", long)):
        world.engines[-1].on_event({"type": "tool", "id": tool, "name": "Bash",
                                    "input": {"command": f"run {tool}"}})  # fmt: skip
        world.engines[-1].on_event({"type": "tool_result", "id": tool, "output": output})
    api = CodohApi.__new__(CodohApi)
    api._manager = api._desk = world.codoh
    api._state = CodohUiState()
    short, big = (i for i in api.codoh_chat(chat)["items"] if i["kind"] == "tool")
    assert short["output"] == "ok" and "output_size" not in short
    whole = world.codoh.output(chat, big["id"])
    assert big["output"] == "" and big["output_size"] == len(whole) > 10_000
    assert api.codoh_output(chat, big["id"]) == whole

    phone = {"id": chat, "lean": "1"}
    listed = views.get(world.codoh, "/api/codoh/chat", phone, False)["items"]
    assert [i.get("output") for i in listed if i["kind"] == "tool"] == ["ok", ""]
    opened = {"id": chat, "item": big["id"]}
    end = views.get(world.codoh, "/api/codoh/output", opened, False)["output"]
    assert end.startswith("…") and whole.endswith(end[1:]) and len(end) > 10_000
    # a page kept from before the update doesn't ask for them later: it gets their end at once
    listed = views.get(world.codoh, "/api/codoh/chat", {"id": chat}, False)["items"]
    assert len([i for i in listed if i["kind"] == "tool"][1]["output"]) > 1000


def test_the_phones_list_shows_what_needs_you_at_once(world, chat):
    has = views.home(world.codoh)
    assert has["live"] == [{"id": chat, "status": "Thinking", "seconds": 0, "needs": []}]
    got, thread = asking(lambda: views.home_wait(world.codoh, has["pulse"], 20))
    began = time.monotonic()
    world.engines[-1].on_event({"type": "approval", "id": "p1", "tool": "Bash",
                                "input": {"command": "npm test"}})  # fmt: skip
    thread.join(5)
    assert got and time.monotonic() - began < 2
    assert [n["title"] for n in got[0]["live"][0]["needs"]] == ["npm test"]


def test_a_long_command_comes_whole_when_its_step_is_opened(world, chat):
    """One line of it shows: the rest was most of what was left of a big chat."""
    command = "echo " + "x" * 5_000
    world.engines[-1].on_event({"type": "tool", "id": "t1", "name": "Bash",
                                "input": {"command": command}})  # fmt: skip
    listed = views.get(world.codoh, "/api/codoh/chat", {"id": chat, "lean": "1"}, False)["items"]
    (step,) = [i for i in listed if i["kind"] == "tool"]
    assert step["title_cut"] and len(step["title"]) < 500
    asked = {"id": chat, "item": step["id"], "title": "1"}
    whole = views.get(world.codoh, "/api/codoh/output", asked, False)["title"]
    assert whole == world.codoh.step_title(chat, step["id"]) and command in whole


def test_a_chat_you_point_at_is_read_ahead(world, monkeypatch):
    """Story 387: its file is read once, outside the lock, and only one is kept for a moment."""
    from codoh.engine import manager as engine

    one = world.new_chat()
    two = world.new_chat()
    world.codoh._chats.clear()  # as after a start
    read, load = [], world.codoh.store.load
    monkeypatch.setattr(world.codoh.store, "load", lambda cid: read.append(cid) or load(cid))
    world.codoh.read_ahead(one)
    world.codoh.read_ahead(one)
    assert read == [one] and one not in world.codoh._chats  # it isn't open
    assert world.codoh.chat(one)["ok"] and read == [one]  # opened: not read again
    world.codoh.read_ahead(two)
    world.codoh.store.delete(two)
    assert not world.codoh.chat(two)["ok"]  # deleted meanwhile
    monkeypatch.setattr(engine, "AHEAD_SECONDS", 0.01)
    three = world.new_chat()
    world.codoh._chats.clear()
    world.codoh.read_ahead(three)
    end = time.monotonic() + 3
    while world.codoh._ahead[0] and time.monotonic() < end:
        time.sleep(0.01)
    assert world.codoh._ahead == ("", None)


def test_a_chat_says_how_many_items_it_has(world):
    """The page kept a chat's items and asks only for what's new: it sees when some are gone."""
    cid = world.new_chat()
    world.codoh.send(cid, "hello")
    all_of_them = world.codoh.chat(cid)
    later = world.codoh.chat(cid, all_of_them["rev"])
    assert later["items"] == [] and later["count"] == len(all_of_them["items"]) > 0

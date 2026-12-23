"""The open chat's call waits in Codoh until something changes, on the computer and the phone."""

import threading
import time

import pytest

from codoh.phone import views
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

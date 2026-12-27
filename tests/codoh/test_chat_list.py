"""The list of chats on the computer and the phone: what works, waits or finished shows there."""

import time

import pytest

from codoh.phone import views
from codoh.ui.api import CodohApi, CodohUiState
from codoh.voice_service import CodohVoiceService
from tests.codoh._helpers import codoh_world  # noqa: F401


@pytest.fixture
def chat(world):
    cid = world.new_chat()
    assert world.codoh.send(cid, "build the parser")["ok"]
    return cid


def ends(world, **event):
    world.engines[-1].on_event({"type": "text", "delta": "Done."})
    world.engines[-1].on_event({"type": "done", "ok": True, "seconds": 1, **event})


def looking(world, there):
    """The user has Codoh's window in front of them, or not."""
    world.codoh.page_open = there
    world.codoh.window_open = world.codoh.window_focused = lambda: there


def row(world, cid):
    return next(c for c in world.codoh.state()["chats"] if c["id"] == cid)


def test_a_chat_that_finished_is_marked_until_you_look(world, chat):
    looking(world, False)
    assert not row(world, chat).get("unread")  # it works
    ends(world)
    assert row(world, chat)["unread"]
    assert views.home(world.codoh)["chats"][0]["unread"]
    before = views.home(world.codoh)["pulse"]
    world.codoh.chat(chat)  # the page asks for it, but its window is in the tray
    assert row(world, chat)["unread"]
    looking(world, True)
    world.codoh.chat(chat)
    assert not row(world, chat).get("unread")
    assert views.home(world.codoh)["pulse"] != before  # the phone's list hears it too
    assert not world.codoh.store.load(chat).get("unread")  # and after a restart


def test_reading_it_on_the_phone_counts_too(world, chat):
    looking(world, False)
    ends(world)
    views.chat(world.codoh, chat, 0)
    assert not row(world, chat).get("unread")


@pytest.mark.parametrize("how", ["watched", "stopped"])
def test_no_mark_for_what_you_saw_end(world, chat, how):
    looking(world, how == "watched")
    world.codoh.chat(chat)
    ends(world, **({"stopped": True} if how == "stopped" else {}))
    assert not row(world, chat).get("unread")


def test_the_page_hears_what_changes_in_the_list_once(world, chat):
    looking(world, False)
    state = CodohUiState()
    api = CodohApi(world.cfg, world.codoh, CodohVoiceService(world.cfg), state=state)

    def heard():
        api.look_at_chats()
        return [kind for kind, _ in state.drain() if kind == "chats"]

    assert heard() == []  # the page has just asked for all of it
    world.engines[-1].on_event({"type": "text", "delta": "On it"})
    assert heard() == []  # more words: the list looks the same
    world.codoh.rename(chat, "The parser")
    assert heard() == ["chats"]
    assert heard() == []
    ends(world)
    assert heard() == ["chats"]


def test_reading_a_long_chat_doesnt_wait_for_its_file(world, chat, monkeypatch):
    """The list hears at once; the file (0.3 s for a big one) is written after."""
    monkeypatch.setattr("codoh.engine.manager.READ_LATER", 0)
    looking(world, False)
    ends(world)
    looking(world, True)
    world.codoh.chat(chat)
    assert not row(world, chat).get("unread")
    end = time.monotonic() + 5
    while world.codoh.store.load(chat).get("unread") and time.monotonic() < end:
        time.sleep(0.01)
    assert not world.codoh.store.load(chat).get("unread")

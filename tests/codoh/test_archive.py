"""Chats out of the way (ABDOH_EPIC_27.md): out of the list, still found, back with a message."""

from codoh.phone import views
from tests.codoh._helpers import codoh_world  # noqa: F401
from tests.codoh.test_trash import talked

DAY = 86400


def listed(world):
    return [c["id"] for c in world.codoh.state()["chats"]]


def aged(world, days, words="hello"):
    """A chat last used that many days ago."""
    cid = talked(world, words)
    chat = world.codoh._chat(cid)
    chat.data["updated"] = world.codoh._now() - days * DAY
    world.codoh._save(chat, touch=False)
    return cid


def test_an_archived_chat_leaves_the_list_and_is_still_found(world):  # noqa: F811
    codoh = world.codoh
    cid, other = talked(world, "the dark mode"), talked(world, "another")
    before, seen = codoh.store.load(cid), codoh.list_mark()
    assert codoh.archive(cid) == {"ok": True}
    assert listed(world) == [other] and codoh.list_mark() != seen
    assert codoh.state()["archived"] == {str(world.project): 1}
    assert [c["id"] for c in codoh.archived()["chats"]] == [cid]
    hit = codoh.search_chats("dark mode")["chats"][0]
    assert hit["chat"] == cid and hit["archived"]
    assert codoh.chat(cid)["chat"]["archived"]
    assert codoh.archive(cid, False) == {"ok": True}
    assert listed(world) == [other, cid] or listed(world) == [cid, other]
    assert codoh.store.load(cid)["updated"] == before["updated"]  # where it was in the list
    assert codoh.state()["archived"] == {}
    assert not codoh.archive("nothing")["ok"]


def test_a_new_message_brings_it_back(world):  # noqa: F811
    cid = talked(world)
    world.codoh.archive(cid)
    assert world.codoh.send(cid, "one more thing")["ok"]
    assert listed(world) == [cid] and not world.codoh.store.load(cid).get("archived")


def test_one_that_still_has_something_to_do_stays(world):  # noqa: F811
    codoh, cid = world.codoh, world.new_chat()
    codoh.send(cid, "work")
    assert "working" in codoh.archive(cid)["error"] and listed(world) == [cid]
    world.engines[-1].on_event({"type": "done"})
    chat = codoh._chat(cid)
    chat.data["goes_on_at"] = codoh._now() + 60
    codoh._save(chat)
    assert "limit" in codoh.archive(cid)["error"]
    chat.data["goes_on_at"] = 0.0
    chat.queue.append({"id": "q", "text": "later"})
    codoh._save(chat)
    assert "message" in codoh.archive(cid)["error"]
    codoh._chats.clear()  # the same for one that isn't open
    assert "message" in codoh.archive(cid)["error"]


def test_a_projects_older_chats_at_once_and_back(world):  # noqa: F811
    codoh = world.codoh
    old, older, new = aged(world, 31), aged(world, 90), aged(world, 29)
    asks = aged(world, 50)
    chat = codoh._chat(asks)
    chat.items.append({"id": "w", "kind": "approval", "by_text": True, "state": "waiting"})
    codoh._save(chat, touch=False)
    codoh._chats.pop(older)  # one that isn't open
    folder = str(world.project)
    assert codoh.archive_older(folder) == {"ok": True, "count": 2} and len(listed(world)) == 4
    done = codoh.archive_older(folder.replace("\\", "/") + "/", 30, True)
    assert done["count"] == 2 and set(listed(world)) == {new, asks}
    assert codoh.archive_older(folder, 30, True) == {"ok": True, "count": 0}
    assert codoh.undelete(done["undo"]) == {"ok": True}
    assert set(listed(world)) == {old, older, new, asks}


def test_the_phone_and_a_removed_project(world):  # noqa: F811
    cid = talked(world)
    assert views.post(world.codoh, "/api/codoh/archive", {"id": cid}, False) == {"ok": True}
    home = views.home(world.codoh)
    assert home["chats"] == [] and home["archived"] == 1
    shown = views.get(world.codoh, "/api/codoh/archived", {}, False)["chats"]
    assert [c["id"] for c in shown] == [cid]
    gone = world.codoh.remove_project(str(world.project))
    assert gone["chats"] == 1 and world.codoh.state()["archived"] == {}

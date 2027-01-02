"""Deleted chats go to a trash: Undo and Settings → General bring them back as they were."""

import json
import threading

from codoh.engine.store import TRASH_DAYS
from tests.codoh._helpers import codoh_world  # noqa: F401


def talked(world, words="hello"):
    cid = world.new_chat()
    assert world.codoh.send(cid, words)["ok"]
    engine = world.engines[-1]
    engine.on_event({"type": "text", "delta": f"Answer to {words}."})
    engine.on_event({"type": "done"})
    return cid


def files(root):
    """Everything kept, by name (the list of chats by what's in it: it has no order)."""
    found = {}
    for path in root.rglob("*"):
        if path.is_file():
            name = path.relative_to(root).as_posix()
            data = path.read_bytes()
            found[name] = json.loads(data) if name == "index.json" else data
    return found


def test_a_deleted_chat_is_back_as_it_was(world):
    codoh, root = world.codoh, world.codoh.store.root
    cid, other = talked(world), talked(world, "another")
    assert codoh.attach_data(cid, "notes.txt", "aGk=", "text/plain")["ok"]
    before = files(root)
    gone = codoh.delete(cid)
    assert [c["id"] for c in codoh.state()["chats"]] == [other]
    assert not codoh.chat(cid)["ok"] and not (root / "chats" / f"{cid}.json").exists()
    assert not (root / "attachments" / cid).exists()
    assert codoh.undelete(gone["undo"]) == {"ok": True}
    assert files(root) == before
    assert any(i.get("text") == "Answer to hello." for i in codoh.chat(cid)["items"])
    assert not codoh.undelete(gone["undo"])["ok"]


def test_a_late_save_does_not_bring_it_back_nor_change_it(world):
    codoh, root = world.codoh, world.codoh.store.root
    cid = talked(world)
    late = codoh._chat(cid)
    undo = codoh.delete(cid)["undo"]
    late.data["title"] = "A name that came late"
    codoh._save(late)
    codoh.store.save(late.data)
    assert not (root / "chats" / f"{cid}.json").exists() and codoh.store.chats() == []
    codoh.undelete(undo)
    codoh._save(late)  # still the old one: the chat that's back has its own
    assert codoh.store.load(cid)["title"] != "A name that came late"


def test_saves_and_a_delete_at_the_same_time(world):
    codoh, root = world.codoh, world.codoh.store.root
    cid = talked(world)
    data, stop = json.loads(json.dumps(codoh._chat(cid).data)), threading.Event()

    def saving():
        while not stop.is_set():
            codoh.store.save(data)

    threads = [threading.Thread(target=saving) for _ in range(3)]
    for t in threads:
        t.start()
    try:
        assert codoh.delete(cid)["ok"]
    finally:
        stop.set()
        for t in threads:
            t.join()
    assert not (root / "chats" / f"{cid}.json").exists() and codoh.store.chats() == []
    assert (root / "trash" / cid / "chat.json").exists()


def test_a_chat_nobody_said_anything_in_is_just_gone(world):
    cid = world.new_chat()
    assert world.codoh.delete(cid) == {"ok": True, "undo": ""}
    assert world.codoh.trash()["chats"] == []


def test_the_trash_is_listed_restored_and_emptied(world):
    codoh, root = world.codoh, world.codoh.store.root
    first, second = talked(world, "one"), talked(world, "two")
    codoh.delete(first)
    world.clock.now += 60
    codoh.delete(second)
    again = world.make_manager()  # also after a restart
    assert [c["id"] for c in again.trash()["chats"]] == [second, first]
    assert again.trash()["chats"][0]["folder"] == str(world.project)
    assert again.restore(first)["ok"] and again.state()["chats"][0]["id"] == first
    assert not again.restore(first)["ok"]
    assert again.forget_deleted(second)["ok"] and again.trash()["chats"] == []
    assert not (root / "trash" / second).exists()
    again.close_all()


def test_after_two_weeks_it_goes_for_good(world):
    codoh, dropped = world.codoh, []
    codoh._forget_checkpoints = lambda folder, cid, days=None: dropped.append((folder, cid))
    cid = talked(world)
    codoh.delete(cid)
    assert dropped == []  # its checkpoints wait with it
    codoh.empty_trash()
    assert codoh.trash()["chats"]
    world.clock.now += TRASH_DAYS * 86400 + 60
    codoh.empty_trash()
    assert codoh.trash()["chats"] == [] and dropped == [(str(world.project), cid)]


def test_a_removed_project_is_back_with_all_its_chats(world):
    codoh, root = world.codoh, world.codoh.store.root
    ids = {talked(world, f"nr {n}") for n in range(23)}  # more than Undo remembers one by one
    before = files(root)
    gone = codoh.remove_project(str(world.project))
    assert gone["chats"] == 23 and codoh.state()["chats"] == []
    assert [f["name"] for f in codoh.state()["folders"]] == ["No project"]  # always there
    assert codoh.undelete(gone["undo"]) == {"ok": True}
    assert files(root) == before and {c["id"] for c in codoh.state()["chats"]} == ids

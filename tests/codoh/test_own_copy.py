"""A chat that works in its own copy of the project (stories 371 and 372): real git, fake agents."""

import os
import shutil
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from codoh.engine import own_copy
from codoh.phone import views
from tests.codoh._helpers import codoh_world, items_of  # noqa: F401
from tests.codoh.test_as_it_is import git


@pytest.fixture
def own(world):  # noqa: F811
    project = world.project
    git(project, "init", "-q", "-b", "main")
    for name, value in (("user.name", "T"), ("user.email", "t@example.com"),
                        ("core.autocrlf", "false")):  # fmt: skip
        git(project, "config", name, value)
    (project / "app.py").write_bytes(b"one\ntwo\nthree\nfour\nfive\nsix\n")
    git(project, "add", "-A")
    git(project, "commit", "-q", "-m", "first")
    world.copies = world.codoh.copies
    world.todo = []  # the copies are made (and removed) when the test says so
    world.copies.background = world.todo.append

    def work():
        while world.todo:
            world.todo.pop(0)()

    world.work = work
    world.data = lambda cid: world.codoh._chat(cid).data
    world.shown = lambda cid: world.codoh.chat(cid, look=False)["copy"]
    world.cards = lambda cid: [i for i in items_of(world.codoh, cid, "copy") if i["state"] != "old"]

    def copied(text="Make it dark"):
        cid = world.new_chat()
        assert world.codoh.copy_start(cid)["ok"]
        work()
        assert world.codoh.send(cid, text)["ok"]
        return cid, Path(world.data(cid)["folder"])

    def reply(cid, text="Done."):
        engine = world.codoh._chat(cid).proc
        engine.on_event({"type": "text", "delta": text})
        engine.on_event({"type": "done"})

    world.copied, world.reply = copied, reply
    return world


def change(folder: Path, old: str, new: str, name="app.py") -> None:
    path = folder / name
    path.write_bytes(path.read_bytes().replace(old.encode(), new.encode()))


# ----- the copy -----


def test_the_first_message_waits_for_the_copy_and_goes_into_it(own):
    codoh, cid = own.codoh, own.new_chat()
    made = codoh.copy_start(cid)
    assert made["ok"] and own.shown(cid)["state"] == "making"
    sent = codoh.send(cid, "Make it dark")
    assert sent["ok"] and sent["queued"]
    assert codoh._chat(cid).proc is None and codoh.chat(cid, look=False)["queued"]
    assert codoh.queue_resume(cid)["ok"]  # nor by hand
    assert codoh._chat(cid).proc is None
    own.work()
    folder = Path(own.data(cid)["folder"])
    engine = own.engines[-1]
    assert folder != own.project and Path(engine.folder) == folder
    assert own.shown(cid)["state"] == "ready"
    assert [i["text"] for i in items_of(codoh, cid, "user")] == ["Make it dark"]
    assert engine.sent[0].startswith("Make it dark") and str(folder) in engine.sent[0]
    engine.on_event({"type": "done"})
    codoh.send(cid, "And the icons")
    assert str(folder) not in engine.sent[1]  # it was told once


def test_the_list_still_shows_it_under_its_project(own):
    cid, folder = own.copied()
    other = own.new_chat()
    row = next(c for c in own.codoh.state()["chats"] if c["id"] == cid)
    assert row["project"] == str(own.project) and row["folder"] == str(folder)
    shown = [f["path"] for f in own.codoh.state()["folders"] if not f.get("general")]
    assert shown == [str(own.project)]
    own.codoh.run_save(cid, {"name": "Dev", "command": "npm run dev"})
    assert [r["name"] for r in own.codoh.runs(other)["own"]] == ["Dev"]
    own.reply(cid)
    assert own.codoh.remove_project(str(own.project))["chats"] == 2


def test_one_that_cant_be_made_keeps_the_message_and_offers_the_project(own, monkeypatch):
    def no(*_):
        raise own_copy.CopyError("no space left")

    monkeypatch.setattr(own_copy.copies, "make", no)
    codoh, cid = own.codoh, own.new_chat()
    codoh.copy_start(cid)
    codoh.send(cid, "Make it dark")
    own.work()
    assert own.shown(cid)["state"] == "failed" and "no space" in own.shown(cid)["error"]
    assert codoh._chat(cid).proc is None
    refused = codoh.send(cid, "Hello?")
    assert not refused["ok"] and "couldn't be made" in refused["error"]
    assert codoh.copy_do(cid, "here")["ok"]
    assert Path(own.engines[-1].folder) == own.project
    assert own.engines[-1].sent[0].startswith("Make it dark")
    assert own.shown(cid) is None and "project" not in own.data(cid)


def test_codoh_closed_while_it_was_made(own):
    cid = own.new_chat()
    own.codoh.copy_start(cid)
    own.codoh.send(cid, "Make it dark")
    again = own.make_manager()  # a new start: nobody makes it any more
    again.copies.background = lambda work: work()
    assert again.chat(cid, look=False)["copy"]["error"] == own_copy.CUT
    assert again.copy_start(cid)["ok"]
    assert again.chat(cid, look=False)["copy"]["state"] == "ready"
    assert own.engines[-1].sent[0].startswith("Make it dark")
    again.close_all()


def test_a_chat_that_cant_have_one(own, tmp_path):
    codoh = own.codoh
    plain = tmp_path / "plain"
    plain.mkdir()
    cid = codoh.new_chat(str(plain))["chat"]["id"]
    assert "Git repository" in codoh.where_info(cid)["copy_why_not"]
    assert not codoh.copy_start(cid)["ok"] and own.shown(cid) is None
    begun = own.new_chat()
    codoh.send(begun, "hello")
    assert "fork it" in codoh.copy_start(begun)["error"]
    mine, _ = own.copied()
    assert "already" in codoh.copy_start(mine)["error"]


def test_a_chat_that_has_begun_goes_on_in_a_copy(own):
    codoh, cid = own.codoh, own.new_chat()
    codoh.send(cid, "Look at the app")
    engine = own.engines[-1]
    engine.on_event({"type": "session", "id": "s-1"})
    own.reply(cid, f"See {own.project / 'app.py'}")
    made = codoh.copy_fork(cid)
    new = made["chat"]["id"]
    assert own.shown(new)["state"] == "making" and codoh.send(new, "Make it dark")["queued"]
    own.work()
    folder = Path(own.data(new)["folder"])
    assert Path(own.engines[-1].folder) == folder
    said = own.engines[-1].sent[0]
    assert "Look at the app" in said and "Make it dark" in said  # a summary: no session here
    answer = items_of(codoh, new, "assistant")[0]["text"]
    assert str(folder / "app.py") in answer  # its links open in the copy
    assert own.data(cid)["folder"] == str(own.project) and own.shown(cid) is None
    # and a fork of that one gets a copy of its copy
    (folder / "dark.css").write_bytes(b"dark")
    own.reply(new)
    third = codoh.fork(new)["chat"]["id"]
    own.work()
    there = Path(own.data(third)["folder"])
    assert there != folder and (there / "dark.css").exists()
    assert own.data(third)["project"] == str(own.project)
    assert own_copy.copies.look(own.data(third)["copy"])["files"] == ["dark.css"]


def test_private_files_are_offered_once(own):
    codoh, project = own.codoh, own.project
    (project / ".env").write_bytes(b"KEY=1")
    (project / "node_modules").mkdir()
    (project / "package.json").write_bytes(b"{}")
    (project / ".gitignore").write_bytes(b"node_modules\n.env\n")
    ran = []
    codoh.term_run = lambda cid, command, term_id="": ran.append(command) or {"ok": True}
    codoh.term_new = lambda cid, name="": {"ok": True, "terminal": {"id": "t1"}}
    cid, folder = own.copied()
    assert own.shown(cid)["offer"] == {"files": [".env"], "packages": "npm install"}
    assert codoh.copy_do(cid, "files") == {"ok": True, "files": 1}
    assert (folder / ".env").read_bytes() == b"KEY=1"
    assert own.shown(cid)["offer"] == {"packages": "npm install"}
    assert codoh.copy_do(cid, "install")["term_id"] == "t1" and ran == ["npm install"]
    assert own.shown(cid)["offer"] == {}


# ----- bringing it back -----


def test_a_card_after_each_reply_that_changed_something(own):
    codoh = own.codoh
    cid, folder = own.copied()
    own.reply(cid)
    assert own.cards(cid) == []
    codoh.send(cid, "Really")
    change(folder, "one", "ONE")
    own.reply(cid)
    codoh.send(cid, "More")
    (folder / "dark.css").write_bytes(b"dark\n")
    own.reply(cid)
    (card,) = own.cards(cid)
    assert (card["files"], card["added"], card["removed"]) == (2, 2, 1)
    assert codoh._chat(cid).items[-1]["id"] == card["id"]
    assert "ONE" not in (own.project / "app.py").read_text()

    done = codoh.copy_do(cid, "bring")
    assert done["ok"] and done["files"] == 2
    assert "ONE" in (own.project / "app.py").read_text()
    assert [c["state"] for c in own.cards(cid)] == ["brought"]
    assert "nothing new" in codoh.copy_do(cid, "bring")["error"]
    # its checkpoint, in case
    assert "bring-" in git(own.project, "for-each-ref", "--format=%(refname)", "refs/codoh")
    # Undo, and once more
    assert codoh.copy_do(cid, "undo")["ok"]
    assert "ONE" not in (own.project / "app.py").read_text()
    assert [c["state"] for c in own.cards(cid)] == ["ready"]
    assert not codoh.copy_do(cid, "undo")["ok"]
    assert codoh.copy_do(cid, "bring")["ok"]
    # the next reply brings only what's new
    codoh.send(cid, "One more")
    (folder / "last.txt").write_bytes(b"x")
    own.reply(cid)
    assert [(c["state"], c["files"]) for c in own.cards(cid)] == [("brought", 2), ("ready", 1)]


def test_not_while_it_works(own):
    cid, _ = own.copied()
    for action in ("bring", "undo", "sort", "throw"):
        assert own.codoh.copy_do(cid, action)["error"] == own_copy.WORKING


def test_the_chat_sorts_out_what_meets(own):
    codoh = own.codoh
    cid, folder = own.copied()
    change(folder, "two", "ITS")
    (folder / "new.py").write_bytes(b"new")
    own.reply(cid)
    change(own.project, "two", "YOURS")
    refused = codoh.copy_do(cid, "bring")
    assert refused["meets"] == ["app.py"] and not (own.project / "new.py").exists()
    (card,) = own.cards(cid)
    assert card["state"] == "meets" and card["meets"] == ["app.py"]
    sent = codoh.copy_do(cid, "sort")
    assert sent["ok"] and sent["sorting"] == 1
    said = own.codoh._chat(cid).proc.sent[-1]
    assert "app.py" in said and "conflict markers" in said
    own.reply(cid)  # it didn't do it
    assert own.shown(cid)["open"] == ["app.py"]
    assert "Both versions" in codoh.copy_do(cid, "bring")["error"]
    codoh.send(cid, "Really")
    (folder / "app.py").write_bytes(b"one\nBOTH\nthree\nfour\nfive\nsix\n")
    own.reply(cid)
    assert own.shown(cid)["open"] == []
    assert codoh.copy_do(cid, "bring")["ok"]
    assert "BOTH" in (own.project / "app.py").read_text() and (own.project / "new.py").exists()


def test_what_git_can_merge_alone_needs_no_agent(own):
    cid, folder = own.copied()
    for place in (folder, own.project):
        change(place, "two", "SAME")
    (folder / "new.py").write_bytes(b"new")
    own.reply(cid)
    assert own.codoh.copy_do(cid, "bring")["meets"] == ["app.py"]
    assert own.codoh.copy_do(cid, "sort")["files"] == 1
    assert (own.project / "new.py").exists() and len(items_of(own.codoh, cid, "user")) == 1


# ----- away with it -----


def test_thrown_away_the_chat_goes_on_in_the_project(own):
    codoh = own.codoh
    cid, folder = own.copied()
    change(folder, "one", "ONE")
    own.reply(cid, f"I changed {folder / 'app.py'}")
    asked = codoh.copy_do(cid, "throw")
    assert not asked["ok"] and asked["unsaved"] == 1 and folder.exists()
    assert codoh.copy_do(cid, "throw", True)["ok"]
    own.work()
    assert not folder.exists() and git(own.project, "branch", "--list", "codoh/*") == ""
    assert own.data(cid)["folder"] == str(own.project) and own.shown(cid) is None
    assert own.cards(cid) == [] and own.data(cid)["checkpoints"] == []
    assert str(own.project / "app.py") in items_of(codoh, cid, "assistant")[0]["text"]
    codoh.send(cid, "Go on")
    assert Path(own.engines[-1].folder) == own.project
    assert "Make it dark" in own.engines[-1].sent[-1]  # it's told what was said


def test_a_deleted_chat_keeps_its_copy_as_long_as_the_trash(own):
    codoh = own.codoh
    cid, folder = own.copied()
    change(folder, "one", "ONE")
    own.reply(cid)
    undo = codoh.delete(cid)["undo"]
    own.work()
    assert folder.exists()
    codoh.undelete(undo)
    assert codoh.copy_do(cid, "bring")["ok"]
    codoh.delete(cid)
    assert [(c["title"], c["deleted"]) for c in codoh.copies_list()["copies"]] == [
        ("Make it dark", True)
    ]
    codoh.forget_deleted(cid)
    own.work()
    assert not folder.exists() and not list(own.copies.room.iterdir())


@pytest.mark.skipif(os.name != "nt", reason="only Windows holds a folder in use")
def test_one_in_use_is_tried_again_later(own, monkeypatch):
    # Only there: without time.sleep itself, threads other tests left behind never rest, and
    # this took minutes
    quick = SimpleNamespace(**{**vars(time), "sleep": lambda _: None})
    monkeypatch.setattr(own_copy.copies, "time", quick)
    cid, folder = own.copied()
    own.reply(cid)
    with open(folder / "app.py", "rb"):
        assert own.codoh.copy_do(cid, "throw")["ok"]
        own.work()
        assert folder.exists() and own.copies._going.exists()
    own.make_manager().copies.tidy()  # also after a new start
    assert not folder.exists() and not own.copies._going.exists()


def test_a_copy_somebody_removed(own):
    cid, folder = own.copied()
    own.reply(cid)
    own.codoh._chat(cid).proc = None
    shutil.rmtree(folder)
    assert own.codoh.send(cid, "Go on")["ok"]
    assert Path(own.engines[-1].folder) == own.project
    assert own_copy.LOST in [i["text"] for i in items_of(own.codoh, cid, "note")]


def test_every_copy_with_its_size(own):
    cid, folder = own.copied()
    (listed,) = own.codoh.copies_list()["copies"]
    assert listed["chat"] == cid and listed["project"] == "project" and listed["bytes"] > 20
    own.reply(cid)
    change(folder, "one", "ONE")
    assert own.codoh.copies_remove(cid)["unsaved"] == 1
    assert own.codoh.copies_remove(cid, True)["ok"]
    own.work()
    assert own.codoh.copies_list()["copies"] == []


def test_it_cant_go_to_the_cloud_or_another_computer_and_says_so(own):
    cid, _ = own.copied()
    assert own.codoh.where_info(cid)["why_not"] == own_copy.NOT_AWAY
    from codoh.engine.moving import Moves

    assert Moves(own.codoh, own.tmp_path / "m").look(cid)["why_not"] == own_copy.NOT_AWAY


# ----- the phone -----


def test_a_new_chat_from_the_phone_in_its_own_copy(own, monkeypatch):
    codoh, folder = own.codoh, str(own.project)
    own.new_chat()  # a project Codoh knows
    made = views.new_chat(codoh, folder, "Make it dark", own_copy=True)
    assert made["ok"]
    cid = made["chat"]
    assert own.shown(cid)["state"] == "making"
    own.work()
    copy = Path(own.data(cid)["folder"])
    assert [i["text"] for i in items_of(codoh, cid, "user")] == ["Make it dark"]
    assert views.known_folder(codoh, str(copy)) == str(copy)  # its files can be looked at
    with pytest.raises(LookupError):
        views.known_folder(codoh, str(copy.parent))

    monkeypatch.setattr(own_copy.copies, "why_not", lambda folder: "There's no Git here.")
    before = {c["id"] for c in codoh.store.chats()}
    refused = views.new_chat(codoh, folder, "Another", own_copy=True)
    assert not refused["ok"] and refused["error"] == "There's no Git here."
    assert {c["id"] for c in codoh.store.chats()} == before
    assert not list(codoh.store.trashed())


def test_the_cards_buttons_on_the_phone(own):
    codoh = own.codoh
    cid, copy = own.copied()
    change(copy, "two", "TWO")
    own.reply(cid)

    def do(action, terminal=False, **more):
        return views.post(codoh, "/api/codoh/copy", {"id": cid, "action": action, **more}, terminal)

    seen = do("look")
    assert seen["ok"] and seen["files"] == 1 and seen["view"]
    there = views.chat(codoh, cid, 0)
    card = next(i for i in there["items"] if i["kind"] == "copy")
    assert there["copy"]["state"] == "ready"
    assert (card["state"], card["files"], card["added"], card["removed"]) == ("ready", 1, 1, 1)
    assert do("bring")["ok"] and b"TWO" in (own.project / "app.py").read_bytes()
    assert do("undo")["ok"] and b"TWO" not in (own.project / "app.py").read_bytes()
    assert do("throw")["unsaved"] == 1
    with pytest.raises(PermissionError):
        do("install")  # it runs a command: only if you allowed the terminal
    assert do("fork")["chat"]["id"] != cid
    own.work()
    assert do("throw", value=True)["ok"]
    own.work()
    assert not copy.exists()
    assert not do("format the disk")["ok"]


def test_pressed_twice_it_gets_one_copy(own, monkeypatch):
    """Before: two copies were made, and the first one stayed on the disk for ever."""
    cid = own.new_chat()
    look, second = own.copies.why_not, []

    def slow(data):
        cant = look(data)
        if not second:  # the second press, while the first one still looks
            second.append(None)
            second[0] = own.codoh.copy_start(cid)
        return cant

    monkeypatch.setattr(own.copies, "why_not", slow)
    first = own.codoh.copy_start(cid)
    assert second[0]["ok"] and not first["ok"] and len(own.todo) == 1
    own.work()
    assert own.shown(cid)["state"] == "ready"


def test_read_in_two_places_at_once(own, monkeypatch):
    cid = own.new_chat()
    chat = own.codoh._chat(cid)
    chat.data["unread"] = True

    def seen(_):  # the phone was faster
        chat.data.pop("unread", None)
        return True

    monkeypatch.setattr(own.codoh, "seen", seen)
    assert own.codoh.chat(cid)["ok"]

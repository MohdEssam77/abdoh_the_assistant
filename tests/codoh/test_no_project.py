"""Chats without a project (codoh/engine/no_project.py): always in the list, in a folder of their
own that's made when it's needed, and not told about each other."""

import json
from pathlib import Path

import pytest

from codoh import pins
from codoh.engine import digests, no_project, voice
from codoh.phone import views
from tests.codoh._helpers import World, codoh_world  # noqa: F401


@pytest.fixture
def documents(tmp_path, monkeypatch):
    monkeypatch.setattr(no_project, "documents", lambda: tmp_path / "Documents")
    return tmp_path / "Documents"


def general(codoh) -> dict:
    (found,) = [f for f in codoh.state()["folders"] if f.get("general")]
    return found


def reply(world: World, chat: str, text: str, answer: str) -> str:
    """What the agent got for `text`; it answers."""
    assert world.codoh.send(chat, text)["ok"]
    engine = world.engines[-1]
    got = engine.sent[-1]
    engine.on_event({"type": "text", "delta": answer})
    engine.on_event({"type": "done"})
    return got


def test_its_always_in_the_list_and_made_with_the_first_chat(world: World, documents):
    row = general(world.codoh)
    assert row["name"] == "No project" and row["exists"] and not row["made"]
    assert Path(row["path"]) == documents / "Codoh" / "No project"
    assert not documents.exists()  # looking at the list makes nothing
    made = world.codoh.new_chat(row["path"])
    assert made["ok"] and made["chat"]["folder"] == row["path"] and Path(row["path"]).is_dir()
    world.new_chat()
    folders = world.codoh.state()["folders"]
    assert [f["name"] for f in folders] == ["project", "No project"]  # the latest first
    assert general(world.codoh)["made"]


def test_its_folder_stays_where_it_was_made(world: World, documents, monkeypatch):
    first = world.codoh.new_chat(general(world.codoh)["path"])["chat"]["folder"]
    monkeypatch.setattr(no_project, "documents", lambda: world.tmp_path / "OneDrive")
    again = world.make_manager()
    assert general(again)["path"] == first
    Path(first).rmdir()  # tidied away: a message makes it again
    chat = again.store.chats()[0]["id"]
    assert again.send(chat, "Hello")["ok"] and Path(first).is_dir()
    again.close_all()


def test_never_inside_a_repository_or_where_windows_refuses(world: World, documents, monkeypatch):
    (documents / "Codoh" / ".git").mkdir(parents=True)  # someone's own "Codoh" project
    own = world.codoh.store.root / "No project"
    assert no_project.NoProject(world.codoh.store.root).path == own

    monkeypatch.setattr(no_project, "documents", lambda: world.tmp_path / "Other")
    there, mkdir = world.tmp_path / "Other" / "Codoh" / "No project", Path.mkdir

    def refuse(self, *args, **more):
        if self == there:
            raise PermissionError("controlled folder access")
        return mkdir(self, *args, **more)

    monkeypatch.setattr(Path, "mkdir", refuse)
    kept = no_project.NoProject(world.codoh.store.root)
    assert kept.path == there and kept.make() == own and kept.path == own
    assert json.loads((world.codoh.store.root / no_project.FILE).read_text()) == {"path": str(own)}


def test_its_agent_knows_it_once_and_hears_nothing_of_the_others(world: World, documents):
    world.cfg.chat_summaries = True
    world.codoh.digests.after = lambda work, wait: work()
    world.codoh.summarize = lambda prompt, seconds=0: "A summary"
    folder = general(world.codoh)["path"]
    first = world.codoh.new_chat(folder)["chat"]["id"]
    got = reply(world, first, "What's a good name for a cat?", "Minka.")
    assert "belongs to no project" in got and folder in got
    assert "belongs to no project" not in reply(world, first, "Another one", "Momo.")
    second = world.codoh.new_chat(folder)["chat"]["id"]
    got = reply(world, second, "Write a birthday card", "Happy birthday!")
    assert "belongs to no project" in got and "other chats" not in got and "cat" not in got
    assert digests.read(folder) == {} and not any(Path(folder).iterdir())
    assert "belongs to no project" not in reply(world, world.new_chat(), "Fix the bug", "Done.")


def test_deleting_its_chats_leaves_its_line_and_the_files(world: World, documents):
    folder = general(world.codoh)["path"]
    chat = world.codoh.new_chat(folder)["chat"]["id"]
    reply(world, chat, "Write a birthday card", "Here it is.")
    (Path(folder) / "card.html").write_text("hi")
    done = world.codoh.remove_project(folder)
    assert done["ok"] and done["chats"] == 1 and not world.codoh.store.chats()
    assert general(world.codoh)["path"] == folder and (Path(folder) / "card.html").exists()
    assert world.codoh.undelete(done["undo"])["ok"]
    assert [c["id"] for c in world.codoh.store.chats()] == [chat]
    assert general(world.codoh)["path"] == folder


@pytest.mark.parametrize("said", ["no project", "No Project", "none", "without a project",
                                  "not in any project", "no folder"])  # fmt: skip
def test_by_voice(world: World, documents, said):
    done = voice.act(world.codoh, f"new | {said} | Plan my week", roots=[])
    assert done.chat and world.codoh.store.load(done.chat)["folder"].endswith("No project")
    assert not no_project.meant("nonesuch") and not no_project.meant("project notes")


def test_on_the_phone_its_first_and_can_be_picked_before_its_made(world: World, documents):
    world.new_chat()
    home = views.home(world.codoh)
    assert [f["name"] for f in home["folders"]] == ["No project", "project"]
    row = home["folders"][0]
    assert row["general"] and views.known_folder(world.codoh, row["path"]) == row["path"]
    where = world.codoh.where_preview(row["path"])
    assert where["why_not"] == where["copy_why_not"] == no_project.ONLY_HERE
    assert views.new_chat(world.codoh, row["path"], "Hello")["ok"] and Path(row["path"]).is_dir()
    pins.pin(world.codoh.layout, "projects", str(world.project))  # your own order counts
    assert [f["name"] for f in views.home(world.codoh)["folders"]] == ["project", "No project"]

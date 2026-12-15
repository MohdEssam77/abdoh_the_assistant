"""Codoh, epic 17 (ABDOH_EPIC_17.md): removing a project, AI names, @ mentions, routing messages
written while Codoh works, and more. The fakes are test_codoh_manager.py's."""

import pytest

from tests.test_codoh_manager import World


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


# ----- story 233: removing a project removes its chats -----


def test_removing_a_project_deletes_its_chats_and_stops_the_running_one(world, tmp_path):
    codoh = world.codoh
    first, second = world.chat(), world.chat()
    other = tmp_path / "other"
    other.mkdir()
    kept = codoh.new_chat(str(other))["chat"]["id"]
    assert codoh.send(first, "fix the bug")["ok"]  # it runs now
    engine = world.engines[0]
    (world.folder / "keep.txt").write_text("mine", encoding="utf-8")

    # the path as typed differently (case, slashes) is the same project
    done = codoh.remove_project(str(world.folder).upper().replace("\\", "/"))

    assert done == {"ok": True, "chats": 2, "stopped": 1}
    assert engine.closed
    state = codoh.state()
    assert [c["id"] for c in state["chats"]] == [kept]
    assert all(f["path"] != str(world.folder) for f in state["folders"])
    assert codoh.chat(second)["ok"] is False
    assert (world.folder / "keep.txt").read_text(encoding="utf-8") == "mine"  # files untouched
    # it stays gone after a restart (a new Codoh on the same store)
    again = world.make().state()
    assert [c["id"] for c in again["chats"]] == [kept]


def test_removing_a_project_without_chats(world):
    world.codoh.open_folder(str(world.folder))
    assert world.codoh.remove_project(str(world.folder)) == {"ok": True, "chats": 0, "stopped": 0}
    assert world.codoh.state()["folders"] == []

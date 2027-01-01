"""One task in several chats: races and workspaces (codoh/engine/fanout.py), with real copies."""

from pathlib import Path

from codoh.engine import workspaces
from tests.codoh._helpers import codoh_world, items_of  # noqa: F401
from tests.codoh.test_as_it_is import git
from tests.codoh.test_own_copy import change, own  # noqa: F401

TWO = [
    {"account": "claude", "model": "opus", "name": "Opus"},
    {"account": "claude", "model": "sonnet", "name": "Sonnet"},
]


def test_a_race_from_start_to_the_one_you_take(own):  # noqa: F811
    codoh = own.codoh
    made = codoh.together.race(str(own.project), "Make it dark", TWO)
    assert made["ok"]
    a, b = (r["chat"] for r in made["groups"][0]["chats"])
    assert [r["state"] for r in made["groups"][0]["chats"]] == ["making", "making"]
    own.work()
    assert [r["state"] for r in codoh.together.list()[0]["chats"]] == ["working", "working"]
    assert [e.settings["model"] for e in own.engines] == ["opus", "sonnet"]
    folders = [Path(own.data(c)["folder"]) for c in (a, b)]
    assert len({*folders, own.project}) == 3
    for folder, word in zip(folders, ("dark", "black"), strict=True):
        change(folder, "three", word)
    own.reply(a)
    rows = codoh.together.list()[0]["chats"]
    assert (rows[0]["state"], rows[0]["files"], rows[0]["added"]) == ("done", 1, 1)
    assert rows[1]["state"] == "working"
    own.reply(b)
    taken = codoh.together.take(made["id"], a)
    own.work()
    assert taken["ok"] and taken["left"] == []
    assert "dark" in (own.project / "app.py").read_text()
    assert codoh.together.list()[0]["taken"] == a
    assert own.data(b)["archived"] and not own.data(b).get("copy") and not folders[1].exists()


def test_a_race_that_cant_start_leaves_nothing(own):  # noqa: F811
    race = own.codoh.together.race
    assert "2 to 4" in race(str(own.project), "x", TWO[:1])["error"]
    assert "2 to 4" in race(str(own.project), "x", [TWO[0], TWO[0]])["error"]
    assert not race(str(own.project), " ", TWO)["ok"]
    other = {"account": "chatgpt", "model": "", "name": "GPT"}
    assert not race(str(own.project), "x", [TWO[0], other])["ok"]  # not signed in
    plain = own.tmp_path / "plain"
    plain.mkdir()
    assert not race(str(plain), "x", TWO)["ok"]  # no git: no copies
    assert not [c for c in own.codoh.store.chats()] and own.codoh.together.list() == []


def test_when_taking_fails_the_others_keep_their_work(own):  # noqa: F811
    codoh = own.codoh
    made = codoh.together.race(str(own.project), "Make it dark", TWO)
    own.work()
    a, b = (r["chat"] for r in made["groups"][0]["chats"])
    own.reply(a)
    own.reply(b)  # neither changed anything: there's nothing to bring
    folder = Path(own.data(b)["folder"])
    assert not codoh.together.take(made["id"], a)["ok"]
    assert folder.exists() and not own.data(b).get("archived")


def test_a_workspaces_task(own):  # noqa: F811
    api = own.tmp_path / "api"
    api.mkdir()
    git(api, "init", "-q", "-b", "main")
    (api / "a.py").write_text("1\n")
    git(api, "add", "-A")
    git(api, "-c", "user.name=T", "-c", "user.email=t@example.com", "commit", "-qm", "first")
    app_dir = own.cfg.app_dir
    assert not workspaces.save_workspace(app_dir, "Shop", [str(api)])["ok"]
    assert not workspaces.save_workspace(app_dir, "Shop", [str(api), "C:/nope"])["ok"]
    ws = workspaces.save_workspace(app_dir, "Shop", [str(api), str(own.project)])["workspace"]
    status = workspaces.workspace_status(app_dir, ws["id"])
    assert [(r["branch"], r["changed"]) for r in status["repos"]] == [("main", 0), ("main", 0)]
    made = own.codoh.workspace_task(ws["id"], "Add a login")
    own.work()
    assert made["ok"] and len(own.engines) == 2
    first, second = (e.sent[0] for e in own.engines)
    assert first.startswith("Add a login") and "part of this project, api" in first
    assert f"part of this project, {own.project.name}" in second and str(api) in second
    assert items_of(own.codoh, made["id"], "user")
    assert workspaces.delete_workspace(app_dir, ws["id"])["workspaces"] == [] and api.exists()

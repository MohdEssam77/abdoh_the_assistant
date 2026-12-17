"""Codoh on the phone, rebuilt (ABDOH_EPIC_17.md, stories 241-242): home and chats as long
polls, story 240's routes, models, chats configured, the queue, and the workspace (Changes,
Files, History, the Terminal), every folder checked against Codoh's own."""

import json
import shutil
import subprocess
from pathlib import Path
from urllib.parse import quote

import pytest
from test_codoh_gitops import git, make_repo
from test_codoh_manager import World
from test_phone import call, paired
from test_phone_codoh import make_app_with

from abdoh.phone import codoh as desk


def setup(tmp_path):
    world = World(tmp_path)
    codoh = world.codoh
    codoh._background = lambda work: work()
    _, hub, phones, app = make_app_with(tmp_path, codoh)
    return world, codoh, app, paired(app, phones)


def q(path):
    return quote(str(path))


def test_home_shows_what_runs_and_the_cards_that_wait(tmp_path):
    world, codoh, app, key = setup(tmp_path)
    chat = world.chat()
    codoh.send(chat, "fix it")
    engine = world.engines[0]
    engine.on_event({"type": "approval", "id": "r1", "tool": "Bash", "input": {"command": "ls"}})
    _, data = call(app, "GET", "/api/codoh", key=key)
    live = data["live"][0]
    assert live["id"] == chat and live["status"] == "Waiting for you"
    assert live["needs"][0]["kind"] == "approval" and live["needs"][0]["state"] == "waiting"
    assert data["chats"][0]["waiting"] and data["folders"][0]["chats"] == 1
    assert data["pulse"]


def test_home_and_chat_long_polls_return_on_a_change_and_on_timeout(tmp_path):
    world, codoh, app, key = setup(tmp_path)
    chat = world.chat()
    codoh.send(chat, "fix it")
    rev = codoh.chat(chat, 0)["rev"]
    clock = [0.0]
    slept = []

    def sleep(seconds):  # the agent writes while the phone waits
        slept.append(seconds)
        clock[0] += seconds
        if len(slept) == 2:
            world.engines[0].on_event({"type": "text", "delta": "Looking."})

    got = desk.chat(codoh, chat, rev, wait=25, sleep=sleep, clock=lambda: clock[0])
    assert len(slept) == 2 and got["items"][-1]["text"] == "Looking."

    clock[0], slept[:] = 0.0, []
    tick = lambda s: clock.__setitem__(0, clock[0] + s)  # noqa: E731
    got = desk.chat(codoh, chat, got["rev"], wait=1, sleep=tick, clock=lambda: clock[0])
    assert got["ok"] and got["items"] == []  # nothing new: after the wait

    pulse = desk.home(codoh)["pulse"]
    clock[0] = 0.0
    same = desk.home_wait(codoh, pulse, 1, sleep=lambda s: clock.__setitem__(0, clock[0] + s),
                          clock=lambda: clock[0])  # fmt: skip
    assert same["pulse"] == pulse and clock[0] >= 1
    codoh.rename(chat, "A new name")
    assert desk.home_wait(codoh, pulse, 25)["pulse"] != pulse  # at once


def test_send_takes_a_route_and_messages_can_move(tmp_path):
    world, codoh, app, key = setup(tmp_path)
    chat = world.chat()
    call(app, "POST", "/api/codoh/send", key=key, body={"id": chat, "text": "fix it"})
    _, data = call(app, "POST", "/api/codoh/send", key=key,
                   body={"id": chat, "text": "thanks!", "route": "auto"})  # fmt: skip
    assert data["route"] == "noted"
    _, data = call(app, "POST", "/api/codoh/send", key=key,
                   body={"id": chat, "text": "lint it", "route": "after"})  # fmt: skip
    assert data["queued"]
    noted = [i for i in codoh.chat(chat)["items"] if i.get("text") == "thanks!"][0]
    _, data = call(app, "POST", "/api/codoh/route", key=key,
                   body={"id": chat, "item": noted["id"], "route": "after"})  # fmt: skip
    assert data["ok"] and codoh.chat(chat)["queued"] == ["lint it", "thanks!"]
    entry = codoh.chat(chat)["queue_items"][1]["id"]
    for op in (
        {"op": "move", "entry": entry, "index": 0},
        {"op": "edit", "entry": entry, "text": "ty"},
    ):
        _, data = call(app, "POST", "/api/codoh/queue", key=key, body={"id": chat, **op})
        assert data["ok"]
    assert codoh.chat(chat)["queued"] == ["ty", "lint it"]
    response, _ = call(app, "POST", "/api/codoh/queue", key=key, body={"id": chat, "op": "hack"})
    assert response.status == 400
    _, data = call(app, "POST", "/api/codoh/queue", key=key, body={"id": chat, "op": "clear"})
    assert codoh.chat(chat)["queued"] == []
    # slimmed items keep what the phone shows of a route
    item = [i for i in call(app, "GET", f"/api/codoh/chat?id={chat}", key=key)[1]["items"]
            if i["kind"] == "user"][-1]  # fmt: skip
    assert {"route", "state", "reaction"} <= set(item)


def test_chats_are_configured_renamed_and_deleted_from_the_phone(tmp_path):
    world, codoh, app, key = setup(tmp_path)
    world.chat()  # its folder is one of Codoh's
    _, data = call(app, "POST", "/api/codoh/new", key=key,
                   body={"folder": str(world.folder), "mode": "plan", "text": ""})  # fmt: skip
    chat = data["chat"]
    assert codoh._chat(chat).data["mode"] == "plan"
    _, data = call(
        app, "POST", "/api/codoh/configure", key=key, body={"id": chat, "effort": "high"}
    )
    assert data["ok"] and codoh._chat(chat).data["effort"] == "high"
    call(app, "POST", "/api/codoh/rename", key=key, body={"id": chat, "title": "Mine"})
    assert codoh._chat(chat).data["title"] == "Mine"
    _, data = call(app, "GET", "/api/codoh/models", key=key)
    assert data["ok"] and {g["account"] for g in data["accounts"]} >= {"claude", "chatgpt"}
    call(app, "POST", "/api/codoh/delete", key=key, body={"id": chat})
    assert codoh._chat(chat) is None


def test_unknown_folders_are_refused(tmp_path):
    world, codoh, app, key = setup(tmp_path)
    world.chat()
    other = tmp_path / "secret"
    other.mkdir()
    for path in (
        f"/api/codoh/tree?folder={q(other)}",
        f"/api/codoh/file?folder={q(other)}&path=a",
        f"/api/codoh/changes?folder={q(other)}",
        f"/api/codoh/log?folder={q(other)}",
    ):
        assert call(app, "GET", path, key=key)[0].status == 403
    response, _ = call(app, "POST", "/api/codoh/git", key=key,
                       body={"folder": str(other), "op": "status"})  # fmt: skip
    assert response.status == 403
    response, _ = call(
        app, "POST", "/api/codoh/remove_project", key=key, body={"folder": str(other)}
    )
    assert response.status == 403
    assert call(app, "GET", "/api/codoh/nope", key=key)[0].status == 404
    assert call(app, "GET", f"/api/codoh/tree?folder={q(world.folder)}")[0].status == 401


def test_the_workspace_reads_the_project_and_passes_git_through(tmp_path):
    world, codoh, app, key = setup(tmp_path)
    world.chat()
    folder = make_repo(world.folder)
    (folder / "README.md").write_text("# Hi\n\nThere.\n", encoding="utf-8")
    git(folder, "add", ".")
    git(folder, "commit", "-qm", "first")
    (folder / "README.md").write_text("# Hi\n\nThere, again.\n", encoding="utf-8")
    f = q(folder)
    _, data = call(app, "GET", f"/api/codoh/tree?folder={f}", key=key)
    assert any(e["name"] == "README.md" for e in data["entries"])
    _, data = call(app, "GET", f"/api/codoh/file?folder={f}&path=README.md&as=doc", key=key)
    assert data["ok"] and "There, again." in data["text"]
    _, data = call(app, "GET", f"/api/codoh/changes?folder={f}", key=key)
    assert data["ok"] and [c["path"] for c in data["unstaged"]] == ["README.md"]
    _, data = call(app, "GET", f"/api/codoh/diff?folder={f}&path=README.md", key=key)
    assert data["ok"] and "+There, again." in data["text"]
    _, data = call(app, "POST", "/api/codoh/git", key=key,
                   body={"folder": str(folder), "op": "commit",
                         "args": {"message": "Say it again", "all": True}})  # fmt: skip
    assert data["ok"]
    _, data = call(app, "GET", f"/api/codoh/log?folder={f}", key=key)
    assert [c["subject"] for c in data["commits"]][:2] == ["Say it again", "first"]
    _, shown = call(app, "GET", f"/api/codoh/show?folder={f}&commit={data['commits'][0]['hash']}",
                    key=key)  # fmt: skip
    assert shown["ok"] and shown["files"][0]["path"] == "README.md"
    _, data = call(app, "GET", f"/api/codoh/find?folder={f}&q=read", key=key)
    assert data["ok"]


def test_the_terminal_needs_phone_control(tmp_path):
    world, codoh, app, key = setup(tmp_path)
    chat = world.chat()
    codoh.cfg.phone_control = False
    response, data = call(app, "GET", f"/api/codoh/term/list?id={chat}", key=key)
    assert response.status == 403 and "Control the computer from the phone" in data["error"]
    response, _ = call(app, "POST", "/api/codoh/term", key=key,
                       body={"id": chat, "op": "run", "command": "echo hi"})  # fmt: skip
    assert response.status == 403
    codoh.cfg.phone_control = True
    response, data = call(app, "GET", f"/api/codoh/term/list?id={chat}", key=key)
    assert response.status == 200 and data["ok"]


def test_dictation_is_only_text_for_the_box(tmp_path):
    world, codoh, app, key = setup(tmp_path)
    app.hub._hear = lambda audio: "add a test"
    response, data = call(app, "POST", "/api/codoh/dictate", key=key, body=b"\0\0" * 100)
    assert response.status == 200 and data["text"] == "add a test"


def test_the_windows_scripts_the_phone_uses_are_served(tmp_path):
    world, codoh, app, key = setup(tmp_path)
    for name in ("markdown.js", "mentions.js", "graph.js", "logos.js"):
        response, _ = call(app, "GET", f"/{name}")
        assert response.status == 200, name
    assert call(app, "GET", "/codoh.js")[0].status in (200, 404)


DEMO_ROUTES = r"""
global.window = {};
global.location = { search: "?demo", href: "http://demo/" };
global.document = { getElementById: () => null, createElement: () => ({}),
  head: { appendChild() {} } };
require(process.argv[1]);
const api = window.AbdohDemo.api;
const F = "folder=C:/code/portfolio";
const css = "path=src/styles/theme.css";
const calls = [
  ["GET", "/api/codoh"],
  ["GET", "/api/codoh/chat?id=c1&since=0"],
  ["GET", "/api/codoh/models"],
  ["GET", `/api/codoh/folder?${F}`],
  ["GET", `/api/codoh/find?${F}&all=1`],
  ["GET", `/api/codoh/tree?${F}&rel=src`],
  ["GET", `/api/codoh/file?${F}&path=README.md&as=doc`],
  ["GET", `/api/codoh/file?${F}&${css}`],
  ["GET", `/api/codoh/changes?${F}`],
  ["GET", `/api/codoh/diff?${F}&${css}`],
  ["GET", `/api/codoh/log?${F}`],
  ["GET", `/api/codoh/show?${F}&commit=x`],
  ["GET", "/api/codoh/term/list?id=c1"],
  ["GET", "/api/codoh/term/poll?id=c1&term=t1&since=0"],
  ["POST", "/api/codoh/git", { op: "branches" }],
  ["POST", "/api/codoh/send", { id: "c1", text: "and a test", route: "side" }],
  ["POST", "/api/codoh/queue", { id: "c1", op: "clear" }],
  ["POST", "/api/codoh/answer", { id: "c1", item: "i10", decision: "allow" }],
  ["POST", "/api/codoh/new", { folder: "C:/code/portfolio", text: "hello", mode: "ask" }],
  ["POST", "/api/codoh/dictate", {}],
];
(async () => {
  const out = {};
  for (const [method, path, body] of calls) {
    out[`${method} ${path.split("?")[0]}`] = await api(method, path, body);
  }
  console.log(JSON.stringify(out));
  process.exit(0);
})();
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js isn't installed")
def test_the_phone_demo_answers_every_codoh_route():
    demo = Path(__file__).parents[1] / "src" / "abdoh" / "phone" / "web" / "demo.js"
    command = ["node", "-e", DEMO_ROUTES, str(demo)]
    done = subprocess.run(command, capture_output=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert all(r["ok"] for r in out.values()), [k for k, r in out.items() if not r["ok"]]
    home = out["GET /api/codoh"]
    assert {c["id"] for c in home["chats"]} >= {"c1", "c2", "c3"} and home["live"][0]["needs"]
    assert out["GET /api/codoh/chat"]["items"] and out["GET /api/codoh/models"]["accounts"]
    assert out["GET /api/codoh/log"]["commits"][0]["graph"]["lane"] == 1
    assert out["GET /api/codoh/term/poll"]["lines"] and out["POST /api/codoh/new"]["chat"]

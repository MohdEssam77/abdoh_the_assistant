"""Two whole Codohs, linked and talking over HTTP on this computer (codoh/machines.py): chats seen
and used on the other one, and moved there and back with their code (codoh/engine/moving.py)."""

from __future__ import annotations

import http.client
import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import pytest

from abdoh_core.phone.tailscale import Tailscale
from codoh import machines as machines_module
from codoh.engine import moving
from codoh.machines import Desk, Line, Machines, Refused, clean_address, mark, unmark
from codoh.phone import views
from codoh.phone.server import CodohPhoneServer
from codoh.ui.api import CodohApi, CodohUiState
from tests.codoh._helpers import World, items_of

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")


def until(what, seconds: float = 20.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        found = what()
        if found:
            return found
        time.sleep(0.02)
    raise AssertionError("it didn't happen")


def git(folder: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "user.name=T", "-c", "user.email=t@t", "-c", "core.autocrlf=false",
         "-C", str(folder), *args], capture_output=True, text=True,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr
    return done.stdout


class Computer(World):
    """A Codoh with its server, as on a computer of its own."""

    def __init__(self, root: Path, name: str):
        root.mkdir()
        super().__init__(root)
        self.cfg.phone_port = 0
        self.server = CodohPhoneServer(
            self.cfg, self.codoh, tailscale=Tailscale(exe="", find=lambda: None)
        )
        self.links: Machines = self.server.machines
        self.links.local = True
        self.links.me["name"] = name
        self.links.moves.parent = root / "Codoh"
        self.server.start()
        self.links.start()
        self.desk = self.links.desk

    @property
    def id(self) -> str:
        return self.links.me["id"]

    def close(self) -> None:
        self.links.stop()
        self.server.stop()
        self.codoh.close_all()

    def reply(self, cid: str, text: str, session: str = "", answer: str = "") -> None:
        assert self.codoh.send(cid, text)["ok"]
        self.end(answer or f"Did: {text}", session)

    def end(self, answer: str, session: str = "") -> None:
        eng = self.engines[-1]
        if session:
            eng.on_event({"type": "session", "id": session})
        eng.on_event({"type": "text", "delta": answer})
        eng.on_event({"type": "done", "ok": True, "uuid": "u-1"})


@pytest.fixture
def pair(tmp_path, monkeypatch):
    short = Path(tempfile.mkdtemp(prefix="cx"))  # (its names hold a whole path: Windows' limit)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(short))
    monkeypatch.setattr(machines_module, "RETRY", (0.05,))
    here, there = Computer(tmp_path / "a", "Laptop"), Computer(tmp_path / "b", "Desktop")
    made = here.links.connect(there.server._address(), there.links.code()["code"])
    assert made == {"ok": True, "id": there.id, "name": "Desktop"}
    until(lambda: here.links.all[there.id].online and there.links.all[here.id].online)
    yield here, there
    here.close()
    there.close()
    shutil.rmtree(short, ignore_errors=True)


def ask(server, method: str, path: str, key: str = "", body: bytes = b"") -> tuple[int, dict]:
    line = http.client.HTTPConnection("127.0.0.1", server.port, timeout=10)
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    line.request(method, path, body, headers)
    got = line.getresponse()
    raw = got.read()
    line.close()
    return got.status, json.loads(raw or b"{}")


# ----- linking -----


def test_only_a_computer_in_the_private_network_is_ever_asked():
    assert clean_address("desk.tail12.ts.net") == "https://desk.tail12.ts.net:8443"
    assert clean_address("https://desk.tail12.ts.net:9443/") == "https://desk.tail12.ts.net:9443"
    for bad in ("http://desk.tail12.ts.net", "https://evil.com", "https://ts.net",
                "http://127.0.0.1:5", "https://a.b.ts.net@evil.com",
                "https://evil.com/a.b.ts.net", "file:///c:/x", ""):  # fmt: skip
        assert clean_address(bad) == "", bad
    assert clean_address("http://127.0.0.1:5", local=True) == "http://127.0.0.1:5"
    assert unmark(mark("3f9a01bc", "C:\\x~y")) == ("3f9a01bc", "C:\\x~y")
    assert unmark("0123456789ab") == ("", "0123456789ab")


def test_the_door_opens_with_a_linked_computers_key_only(pair):
    here, there = pair
    phone = there.server.phones.pair(there.server.phones.new_code(), "iPhone")
    call = json.dumps({"name": "models", "args": [], "kw": {}}).encode()
    for key in ("", "wrong", phone):  # a phone's key isn't one
        assert ask(there.server, "POST", "/api/machine/call", key, call)[0] == 401
        assert ask(there.server, "GET", "/api/machine/watch", key)[0] == 401
        assert (
            ask(there.server, "POST", "/api/machine/upload?move=" + "a" * 16, key, b"x")[0] == 401
        )
        assert ask(there.server, "GET", "/api/machine/parcel?move=" + "a" * 16, key)[0] == 401
    key = here.links.all[there.id].link["key"]
    assert ask(there.server, "POST", "/api/machine/call", key, call)[0] == 200
    assert ask(there.server, "GET", "/api/codoh", key)[0] == 401  # nor does it open the phone's
    for name in ("close_all", "_save", "change_settings", "accounts", "open_folder"):
        call = json.dumps({"name": name, "args": [], "kw": {}}).encode()
        assert ask(there.server, "POST", "/api/machine/call", key, call)[0] == 404, name
    for move in ("../../x", "", "zz"):
        assert ask(there.server, "POST", f"/api/machine/upload?move={move}", key, b"x")[0] == 400
    assert (
        "key_hash" in there.links.keys.path.read_text()
        and key not in there.links.keys.path.read_text()
    )


def test_a_wrong_code_links_nothing_and_unlinking_works_on_both(pair, tmp_path):
    here, there = pair
    third = Computer(tmp_path / "c", "Server")
    try:
        there.links.code()
        bad = third.links.connect(there.server._address(), "AAAA-AAAA")
        assert not bad["ok"] and "code" in bad["error"] and not third.links.all
        assert third.links.keys.own() == []  # the key made for it is gone again
        assert not third.links.connect("https://evil.com", "AAAA-AAAA")["ok"]
    finally:
        third.close()
    key = here.links.all[there.id].link["key"]
    assert here.links.forget(there.id)["ok"]
    until(lambda: not there.links.all)
    assert not there.links.keys.own() and not here.links.keys.own()
    with pytest.raises(Refused):
        Line(there.server._address(), key).ask("GET", "/api/machine/watch")


def test_the_links_are_there_after_a_restart(pair):
    here, there = pair
    again = Machines(here.cfg.app_dir, here.codoh, local=True)
    assert again.me == here.links.me and again.list()[0]["name"] == "Desktop"


# ----- using a chat there -----


def test_a_chat_there_is_listed_and_used_here(pair):
    here, there = pair
    mine, theirs = here.new_chat(), there.new_chat()
    shown = mark(there.id, theirs)
    row = until(lambda: next((c for c in here.desk.state()["chats"] if c["id"] == shown), None))
    assert row["machine"] == there.id and unmark(row["folder"]) == (there.id, str(there.project))
    assert {c["id"] for c in here.desk.state()["chats"]} == {mine, shown}
    assert here.desk.state()["machines"][0]["name"] == "Desktop"

    before = here.desk.list_mark()
    assert here.desk.send(shown, "make it blue")["ok"]
    assert there.engines[-1].sent[-1].startswith("make it blue") and not here.engines
    until(lambda: here.desk.list_mark() != before)
    until(lambda: any(c["id"] == shown and c.get("running") for c in here.desk.state()["chats"]))
    seen = here.desk.chat(shown, 0)
    assert seen["running"] and seen["chat"]["id"] == shown and seen["chat"]["machine"] == there.id
    began = time.monotonic()  # the answer is here as soon as it's there
    there.end("It's blue.")
    news = here.desk.chat(shown, seen["rev"], wait=10, seen=seen["mark"])
    assert time.monotonic() - began < 3 and any(
        i.get("text") == "It's blue." for i in news["items"]
    )

    made = here.desk.new_chat(row["folder"], "claude", "opus", "plan")
    assert made["ok"] and made["chat"]["machine"] == there.id
    assert there.codoh.store.load(unmark(made["chat"]["id"])[1])["mode"] == "plan"
    assert here.desk.rename(shown, "Blue")["ok"]
    assert there.codoh.store.load(theirs)["title"] == "Blue"
    (there.project / "a.py").write_text("print(1)\n")
    assert here.desk.read_file(row["folder"], "a.py", 1, outside=True)["ok"]
    assert here.desk.models(False, shown)["accounts"]


def test_files_picked_here_go_to_the_chat_there(pair, tmp_path):
    here, there = pair
    cid = there.new_chat()
    note = tmp_path / "note.txt"
    note.write_text("x" * 3_000_000)  # more than the phone's requests may be
    got = here.desk.attach_paths(mark(there.id, cid), [str(note), str(tmp_path / "gone.txt")])
    assert got["ok"] and len(got["errors"]) == 1
    assert Path(got["attachments"][0]["path"]).is_relative_to(there.tmp_path)


def test_a_chat_there_is_saved_here(pair, tmp_path):
    here, there = pair
    cid = there.new_chat()
    there.reply(cid, "Räume gezählt.")
    there.codoh.rename(cid, "Räume zählen")
    shown, target = mark(there.id, cid), tmp_path / "saved.html"
    done = here.desk.export_chat(shown, "html", False, target)
    assert done == {"ok": True, "name": "Räume zählen.html"}
    assert "Räume gezählt." in target.read_text(encoding="utf-8")
    assert "Räume gezählt." in here.desk.export_text(shown)["text"]
    assert not here.desk.export_chat(mark(there.id, "nope"), "md", False, target)["ok"]
    assert target.exists() and not list(tmp_path.glob("*.part"))  # the one from before stays

    got = here.server.app._raw({"export": "md", "chat": shown})  # the phone's share menu
    assert got.headers["Content-Disposition"].endswith("R%C3%A4ume%20z%C3%A4hlen.md")
    assert "Räume gezählt." in got.path.read_text(encoding="utf-8")


def test_the_window_and_the_phone_use_the_same_list(pair):
    here, there = pair
    cid = there.new_chat()
    shown = mark(there.id, cid)
    until(lambda: any(c["id"] == shown for c in here.desk.state()["chats"]))
    api = CodohApi(here.cfg, here.codoh, _Voice(), state=CodohUiState(), phone_server=here.server)
    assert api.codoh_chat(shown)["ok"] and api.machines_state()["machines"][0]["online"]
    assert not api.codoh_reveal(mark(there.id, str(there.project)))
    home = views.home(here.desk)
    row = next(c for c in home["chats"] if c["id"] == shown)
    assert row["on"] == "Desktop" and row["where"] == "project"
    folder = mark(there.id, str(there.project))
    assert views.known_folder(here.desk, folder) == folder
    with pytest.raises(LookupError):
        views.known_folder(here.desk, mark(there.id, "C:\\Windows"))
    (there.project / "big.bin").write_bytes(b"\0\1" * 200_000)
    got = here.server.app._raw({"folder": folder, "path": "big.bin", "chat": shown})
    assert got.path.read_bytes() == b"\0\1" * 200_000
    made = views.new_chat(here.desk, folder, "hello")
    assert made["ok"] and unmark(made["chat"])[0] == there.id


class _Voice:
    talk = None


@needs_git
def test_the_phone_moves_a_chat_too(pair):
    here, there = pair
    chat = here.new_chat()
    here.reply(chat, "hello", answer="Hi")
    home = views.home(here.desk)
    assert home["machines"] == [
        {"id": there.id, "name": "Desktop", "online": True, "search": True, "archive": True}
    ]
    assert home["here"] == "Laptop"
    ask_ = {"id": chat, "to": there.id}
    assert views.get(here.desk, "/api/codoh/move_look", ask_, False)["ok"]
    got = views.post(here.desk, "/api/codoh/move", {**ask_, "private": "x"}, False)
    jobs = lambda: views.get(here.desk, "/api/codoh/moving", {}, False)["jobs"]  # noqa: E731
    job = until(lambda: next((j for j in jobs() if j["state"] in ("done", "failed")), None))
    assert job["id"] == got["move"] and job["state"] == "done", job
    row = until(lambda: next((c for c in views.home(here.desk)["chats"] if c.get("on")), None))
    assert row["id"] == job["new"] and row["on"] == "Desktop"
    assert views.models(here.desk, job["new"])["accounts"]


def test_a_computer_that_is_off_never_makes_you_wait(pair):
    here, there = pair
    cid = there.new_chat()
    shown = mark(there.id, cid)
    until(lambda: any(c["id"] == shown for c in here.desk.state()["chats"]))
    there.server.stop()
    until(lambda: not here.links.all[there.id].online)
    began = time.monotonic()
    got = here.desk.send(shown, "hello?")
    assert not got["ok"] and got["offline"] and "Desktop" in got["error"]
    assert time.monotonic() - began < 0.5
    row = next(c for c in here.desk.state()["chats"] if c["id"] == shown)
    assert row["offline"] and not row["running"]  # still in the list
    there.cfg.phone_port = there.server.port
    there.server.start()
    until(lambda: here.links.all[there.id].online)
    assert here.desk.send(shown, "hello?")["ok"]


# ----- moving -----


def project(computer: Computer) -> Path:
    folder = computer.project
    git(folder, "init", "-q", "-b", "main")
    (folder / "app.py").write_text("one\n")
    (folder / ".gitignore").write_text(".env\n")
    git(folder, "add", "-A")
    git(folder, "commit", "-qm", "first")
    (folder / "app.py").write_text("unsaved\n")
    (folder / ".env").write_text("KEY=1\n")
    return folder


def memory(folder: Path, sid: str) -> Path:
    return moving.claude_home() / "projects" / moving.claude_folder(folder) / f"{sid}.jsonl"


def moved(computer: Computer, chat: str, to: str, **kw) -> dict:
    made = computer.links.move(chat, to, **kw)
    assert made["ok"], made
    find = lambda: next(j for j in computer.links.moving() if j["id"] == made["move"])  # noqa: E731
    until(lambda: find()["state"] in ("done", "failed"), 40)
    return find()


@needs_git
def test_a_chat_moves_with_its_code_and_comes_back(pair):
    here, there = pair
    folder, cid = project(here), here.new_chat()
    sid = "11111111-2222-3333-4444-555555555555"
    here.reply(cid, "make it blue", sid, f"See {folder}\\app.py")
    memory(folder, sid).parent.mkdir(parents=True)
    memory(folder, sid).write_text('{"said": "blue"}\n')
    said = "(The summary above trims long replies. It is saved at: C:\\x.md; an earlier detail.)"
    here.codoh._chat(cid).data["handoff"] = f"What happened so far.\n\n{said}"
    look = here.links.move_look(cid, there.id)
    assert look["private"] == [".env"] and not look["running"] and look["to_name"] == "Desktop"
    job = moved(here, cid, there.id)
    assert job["state"] == "done", job
    new = mark(there.id, cid)
    assert job["new"] == new and job["size"] > 0 and job["sent"] == job["size"]

    copy = Path(job["folder"])
    assert copy.is_relative_to(there.tmp_path / "Codoh")
    assert (copy / "app.py").read_text() == "unsaved\n" and not (copy / ".env").exists()
    assert (folder / "app.py").read_text() == "unsaved\n"  # here it stays as it was
    chats = until(lambda: [c for c in here.desk.state()["chats"] if c["id"] == new])
    assert len(here.desk.state()["chats"]) == 1 and chats[0]["machine"] == there.id
    refused = here.codoh.send(cid, "and red")
    assert not refused["ok"] and "Desktop" in refused["error"]

    data = there.codoh.store.load(cid)
    assert data["sessions"]["claude:claude"] == {"session": sid, "at": "u-1", "cut": {"fork": True}}
    assert memory(copy, sid).read_text() == '{"said": "blue"}\n'
    assert any(f"{copy}\\app.py" in (i.get("text") or "") for i in data["items"])
    assert here.desk.send(new, "now red")["ok"]
    eng = there.engines[-1]
    assert eng.fork and Path(eng.folder) == copy
    assert "What happened so far." in eng.sent[-1] and "x.md" not in eng.sent[-1]  # a file here
    assert "moved to another computer" in eng.sent[-1] and eng.sent[-1].rstrip().endswith("now red")
    (copy / "app.py").write_text("red\n")
    there.end("It's red.")

    back = moved(here, new, "")
    assert back["state"] == "done", back
    assert back["new"] == cid and back["home"] and Path(back["folder"]) == folder.resolve()
    assert (folder / "app.py").read_text() == "red\n" and (folder / ".env").exists()
    assert [c["id"] for c in here.desk.state()["chats"]] == [cid]
    assert not here.codoh.store.load(cid).get("moved")
    assert [i["text"] for i in items_of(here.codoh, cid, "user")] == ["make it blue", "now red"]
    assert here.codoh.send(cid, "thanks")["ok"]
    for computer in pair:
        assert not list(computer.links.moves.room.glob("*"))  # no copy stays anywhere


@needs_git
def test_work_done_here_meanwhile_is_kept_when_the_chat_comes_back(pair):
    here, there = pair
    folder, cid = project(here), here.new_chat()
    here.reply(cid, "hi")
    job = moved(here, cid, there.id, private=[".env"])
    assert (Path(job["folder"]) / ".env").read_text() == "KEY=1\n"
    (folder / "app.py").write_text("mine meanwhile\n")
    back = moved(here, job["new"], "")
    assert back["state"] == "done" and not back["home"]
    assert (folder / "app.py").read_text() == "mine meanwhile\n"
    assert (Path(back["folder"]) / "app.py").read_text() == "unsaved\n"
    assert Path(back["folder"]) != folder


@needs_git
def test_it_waits_for_the_reply_and_what_is_queued_goes_there(pair):
    here, there = pair
    project(here)
    cid = here.new_chat()
    here.codoh.send(cid, "long job")
    assert here.codoh.send(cid, "and then this", route="after")["queued"]
    made = here.links.move(cid, there.id)
    assert here.links.move(cid, there.id)["ok"] is False
    time.sleep(0.6)
    assert here.links.moving()[0]["state"] == "waiting"
    here.end("Done.")
    find = lambda: next(j for j in here.links.moving() if j["id"] == made["move"])  # noqa: E731
    until(lambda: find()["state"] in ("done", "failed"))
    job = find()
    assert job["state"] == "done", job
    assert len(here.engines[-1].sent) == 1
    until(lambda: there.engines and "and then this" in there.engines[-1].sent[-1])
    told = there.engines[-1].sent[-1]
    assert "long job" in told  # no memory of Claude's own: it reads the conversation


@needs_git
def test_a_move_that_fails_changes_nothing(pair, monkeypatch):
    here, there = pair
    folder, cid = project(here), here.new_chat()
    here.reply(cid, "hi")

    def full(*_args):
        raise OSError("full")

    monkeypatch.setattr(there.links.moves, "_save_chat", full)
    job = moved(here, cid, there.id, private=[".env"])
    assert job["state"] == "failed" and job["error"]
    assert not here.codoh.store.load(cid).get("moved")
    assert here.codoh.send(cid, "go on")["ok"] and not there.codoh.store.chats()
    assert (folder / "app.py").read_text() == "unsaved\n"
    for computer in pair:
        assert not list(computer.links.moves.room.glob("*"))


@needs_git
def test_the_connection_breaks_while_it_is_sent(pair, monkeypatch):
    here, there = pair
    project(here)
    cid = here.new_chat()
    here.reply(cid, "hi")

    def cut(self, path, file, told):
        there.server.stop()
        raise machines_module.Unreachable("cut")

    monkeypatch.setattr(Line, "upload", cut)
    job = moved(here, cid, there.id)
    assert job["state"] == "failed" and "connection" in job["error"].lower()
    assert here.codoh.send(cid, "go on")["ok"]


@needs_git
def test_a_chat_goes_from_one_other_computer_to_another(pair, tmp_path):
    here, there = pair
    third = Computer(tmp_path / "c", "Server")
    try:
        assert here.links.connect(third.server._address(), third.links.code()["code"])["ok"]
        until(lambda: here.links.all[third.id].online)
        project(there)
        cid = there.new_chat()
        there.reply(cid, "hi")
        job = moved(here, mark(there.id, cid), third.id)
        assert job["state"] == "done", job
        assert third.codoh.store.load(cid)["title"] and there.codoh.store.load(cid)["moved"]
        assert not list(here.links.moves.room.glob("*"))
    finally:
        third.close()


@needs_git
def test_a_new_chat_takes_the_project_along(pair):
    """Nothing was said yet: it's the way to work on a project there that isn't there yet."""
    here, there = pair
    project(here)
    job = moved(here, here.new_chat(), there.id)
    assert job["state"] == "done" and (Path(job["folder"]) / "app.py").read_text() == "unsaved\n"


@needs_git
def test_a_moved_chat_can_be_used_here_again_and_deleted_for_good(pair):
    here, there = pair
    project(here)
    one, two = here.new_chat(), here.new_chat()
    first, second = moved(here, one, there.id), moved(here, two, there.id)
    assert here.links.moves.stay(one)["ok"] and here.codoh.send(one, "hi")["ok"]
    assert here.desk.delete(second["new"])["ok"]
    assert here.codoh.store.load(two) is None and there.codoh.store.load(two) is None
    assert there.codoh.store.load(unmark(first["new"])[1])


@needs_git
def test_a_chat_deleted_there_is_back_with_undo(pair):
    here, there = pair
    project(there)
    cid = there.new_chat()
    there.reply(cid, "hi")
    until(lambda: "undelete" in here.desk.state()["machines"][0]["can"])  # the page offers it
    gone = here.desk.delete(mark(there.id, cid))
    assert there.codoh.store.load(cid) is None and unmark(gone["undo"])[0] == there.id
    assert here.desk.undelete(gone["undo"]) == {"ok": True}
    assert there.codoh.store.load(cid)["id"] == cid


@needs_git
def test_undo_of_a_moved_chat_brings_back_its_mark_here_too(pair):
    here, there = pair
    project(here)
    cid = here.new_chat()
    here.reply(cid, "hi")
    job = moved(here, cid, there.id)
    gone = here.desk.delete(job["new"])
    assert here.codoh.store.load(cid) is None
    assert here.desk.undelete(gone["undo"])["ok"]
    assert here.codoh.store.load(cid)["moved"] and there.codoh.store.load(unmark(job["new"])[1])


@needs_git
def test_the_archive_there(pair):
    here, there = pair
    folder = project(there)
    cid = there.new_chat()
    there.reply(cid, "hi")
    until(lambda: len(here.desk.state()["chats"]) == 1)
    assert here.desk.archive(mark(there.id, cid)) == {"ok": True}
    until(lambda: here.desk.state()["chats"] == [])
    assert here.desk.state()["archived"] == {mark(there.id, str(folder)): 1}
    assert [c["id"] for c in here.desk.archived(there.id)["chats"]] == [mark(there.id, cid)]
    assert here.desk.archived()["chats"] == []
    assert here.desk.archive_older(mark(there.id, str(folder)))["count"] == 0


def test_an_older_codoh_there_gives_no_undo():
    assert Desk._undoable("3f9a01bc", {"ok": True}) == {"ok": True}
    assert Desk._undoable("3f9a01bc", {"ok": True, "undo": "a"})["undo"] == "~3f9a01bc~a"


@needs_git
def test_a_chat_moved_away_from_the_other_computer_is_used_there_again(pair):
    """Before: "Use it here" on its page did nothing: this computer has no such chat."""
    here, there = pair
    project(there)
    cid = there.new_chat()
    there.reply(cid, "hi")
    assert moved(here, mark(there.id, cid), "")["state"] == "done"
    assert there.codoh.store.load(cid)["moved"]
    assert here.desk.move_stay(mark(there.id, cid))["ok"]
    assert not there.codoh.store.load(cid).get("moved")

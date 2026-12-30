"""Offline tests for standalone Codoh Phone PWA workspace endpoints:
Changes, Diff, Git ops, Files, History, and Terminal (`phone_terminal` guard).
"""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import quote

from PIL import Image

from abdoh_core.phone.tailscale import Tailscale
from codoh.config import CodohConfig
from codoh.engine import workspace
from codoh.phone.server import CodohPhoneServer


class WorkspaceFakeManager:
    """Fake CodohManager exposing workspace, git, files, history, and terminal methods."""

    def __init__(self, folder: Path) -> None:
        self.folder = str(folder)
        self.git_calls: list[tuple] = []
        self.term_calls: list[tuple] = []

    def state(self) -> dict:
        return {
            "chats": [{"id": "c1", "title": "Work", "folder": self.folder}],
            "folders": [{"path": self.folder, "exists": True}],
        }

    def folder_info(self, folder: str) -> dict:
        return {"ok": True, "git": {"branch": "main", "changed": 2}}

    def paths(self, folder: str) -> dict:
        return {"ok": True, "files": ["README.md", "src/app.py"], "folders": ["src/"]}

    def find_files(self, folder: str, query: str, limit: int = 40) -> dict:
        return {"ok": True, "files": [p for p in ("README.md", "src/app.py") if query in p][:limit]}

    def tree(self, folder: str, rel: str = "") -> dict:
        entries = (
            [{"name": "app.py", "path": "src/app.py", "kind": "file", "size": 120}]
            if rel == "src"
            else [
                {"name": "src", "path": "src", "kind": "dir", "size": 0},
                {"name": "README.md", "path": "README.md", "kind": "file", "size": 42},
            ]
        )
        return {"ok": True, "entries": entries}

    def read_file(self, folder: str, path: str, line: int = 1, limit: int = 400) -> dict:
        return {
            "ok": True,
            "lines": ["print('hello')"],
            "lang": "py",
            "start": line,
            "end": line,
            "total": 1,
            "truncated": False,
        }

    def read_document(self, folder: str, path: str) -> dict:
        return {"ok": True, "text": "# Readme\n\nHello"}

    def read_image(self, folder: str, path: str) -> dict:
        return {"ok": True, "url": "data:image/png;base64,iVBORw0KGgo="}

    def whole_file(self, folder: str, path: str, side: int = 0, chat_id: str = "") -> dict:
        return workspace.whole_file(Path(folder), path, side, outside=chat_id == "c1")

    def git_op(self, folder: str, repo: str, op: str, args: dict) -> dict:
        self.git_calls.append((folder, repo, op, args))
        if op == "status":
            return {
                "ok": True,
                "branch": "main",
                "ahead": 1,
                "behind": 0,
                "staged": [],
                "unstaged": [{"path": "src/app.py", "status": "M"}],
                "untracked": [],
                "conflicts": [],
            }
        if op in ("diff", "commit_diff"):
            return {"ok": True, "text": "@@ -1 +1 @@\n-old\n+new"}
        if op == "log":
            return {
                "ok": True,
                "commits": [{"hash": "abc1234", "subject": "Init"}],
                "more": False,
                "width": 1,
            }
        if op == "show":
            return {"ok": True, "hash": args.get("ref"), "subject": "Init", "files": []}
        return {"ok": True, "op": op, "args": args}

    def term_list(self, chat_id: str) -> dict:
        self.term_calls.append(("list", chat_id))
        return {"ok": True, "terminals": [{"id": "t1", "name": "shell"}], "active_id": "t1"}

    def term_poll(self, chat_id: str, since: int = 0, term_id: str = "") -> dict:
        self.term_calls.append(("poll", chat_id, since, term_id))
        return {"ok": True, "cwd": self.folder, "lines": [{"n": 1, "text": "ok"}]}

    def term_run(self, chat_id: str, command: str, term_id: str = "") -> dict:
        self.term_calls.append(("run", chat_id, command, term_id))
        return {"ok": True}

    def term_stop(self, chat_id: str, term_id: str = "") -> dict:
        self.term_calls.append(("stop", chat_id, term_id))
        return {"ok": True}

    def term_clear(self, chat_id: str, term_id: str = "") -> dict:
        self.term_calls.append(("clear", chat_id, term_id))
        return {"ok": True}

    def term_new(self, chat_id: str, name: str = "") -> dict:
        self.term_calls.append(("new", chat_id, name))
        return {"ok": True, "id": "t2"}

    def term_close(self, chat_id: str, term_id: str = "") -> dict:
        self.term_calls.append(("close", chat_id, term_id))
        return {"ok": True}


def _setup(tmp_path, *, phone_terminal: bool = False):
    project = tmp_path / "proj"
    project.mkdir()
    cfg = CodohConfig(app_dir=tmp_path / "codoh", phone=True, phone_terminal=phone_terminal)
    mgr = WorkspaceFakeManager(project)
    srv = CodohPhoneServer(cfg, mgr, tailscale=Tailscale(exe=None, https_port=8443))
    code = srv.phones.new_code()
    key = srv.phones.pair(code, "iPhone")
    auth = {"authorization": f"Bearer {key}"}
    return srv, mgr, project, auth


def test_changes_diff_git_files_and_history(tmp_path):
    srv, mgr, project, auth = _setup(tmp_path)
    q_folder = f"folder={project}"

    # Folder info & Changes
    info = json.loads(srv.app.handle("GET", f"/api/codoh/folder?{q_folder}", auth).body)
    assert info["git"]["branch"] == "main"

    changes = json.loads(srv.app.handle("GET", f"/api/codoh/changes?{q_folder}", auth).body)
    assert changes["unstaged"][0]["path"] == "src/app.py"

    diff = json.loads(
        srv.app.handle("GET", f"/api/codoh/diff?{q_folder}&path=src/app.py", auth).body
    )
    assert "+new" in diff["text"]

    cdiff = json.loads(
        srv.app.handle(
            "GET", f"/api/codoh/diff?{q_folder}&path=src/app.py&commit=abc1234", auth
        ).body
    )
    assert cdiff["ok"] is True
    assert mgr.git_calls[-1][2] == "commit_diff"

    # Git stage + commit
    staged = srv.app.handle(
        "POST",
        "/api/codoh/git",
        auth,
        json.dumps(
            {"folder": str(project), "op": "stage", "args": {"paths": ["src/app.py"]}}
        ).encode(),
    )
    assert staged.status == 200
    assert mgr.git_calls[-1][2] == "stage"

    # Files tree, find, read, doc, image
    tree = json.loads(srv.app.handle("GET", f"/api/codoh/tree?{q_folder}&rel=src", auth).body)
    assert tree["entries"][0]["name"] == "app.py"

    all_paths = json.loads(srv.app.handle("GET", f"/api/codoh/find?{q_folder}&all=1", auth).body)
    assert "src/app.py" in all_paths["files"]

    found = json.loads(srv.app.handle("GET", f"/api/codoh/find?{q_folder}&q=app", auth).body)
    assert found["files"] == ["src/app.py"]

    code = json.loads(
        srv.app.handle("GET", f"/api/codoh/file?{q_folder}&path=src/app.py", auth).body
    )
    assert code["lines"] == ["print('hello')"]

    doc = json.loads(
        srv.app.handle("GET", f"/api/codoh/file?{q_folder}&path=README.md&as=doc", auth).body
    )
    assert "# Readme" in doc["text"]

    img = json.loads(
        srv.app.handle("GET", f"/api/codoh/file?{q_folder}&path=a.png&as=image", auth).body
    )
    assert img["url"].startswith("data:image/png")

    # History log & show
    hist = json.loads(srv.app.handle("GET", f"/api/codoh/log?{q_folder}", auth).body)
    assert hist["commits"][0]["hash"] == "abc1234"

    show = json.loads(
        srv.app.handle("GET", f"/api/codoh/show?{q_folder}&commit=abc1234", auth).body
    )
    assert show["hash"] == "abc1234"


def test_unknown_folder_refused_with_403(tmp_path):
    srv, _mgr, _project, auth = _setup(tmp_path)
    secret = tmp_path / "outside"
    secret.mkdir()
    resp = srv.app.handle("GET", f"/api/codoh/tree?folder={secret}", auth)
    assert resp.status == 403


def test_terminal_guard_respects_phone_terminal_setting(tmp_path):
    srv, mgr, _project, auth = _setup(tmp_path, phone_terminal=False)

    # Disabled -> 403 on GET and POST
    r_list = srv.app.handle("GET", "/api/codoh/term/list?id=c1", auth)
    assert r_list.status == 403
    assert "Allow terminal from phone" in json.loads(r_list.body)["error"]

    r_run = srv.app.handle(
        "POST",
        "/api/codoh/term",
        auth,
        json.dumps({"id": "c1", "op": "run", "command": "echo hi"}).encode(),
    )
    assert r_run.status == 403
    assert mgr.term_calls == []

    # Enable live via cfg.phone_terminal -> 200
    srv.cfg.phone_terminal = True
    assert srv.app.handle("GET", "/api/codoh/term/list?id=c1", auth).status == 200
    assert srv.app.handle("GET", "/api/codoh/term/poll?id=c1&since=0&term=t1", auth).status == 200
    r_run2 = srv.app.handle(
        "POST",
        "/api/codoh/term",
        auth,
        json.dumps({"id": "c1", "op": "run", "term": "t1", "command": "pytest -q"}).encode(),
    )
    assert r_run2.status == 200
    assert ("run", "c1", "pytest -q", "t1") in mgr.term_calls


def test_a_saved_file_is_the_whole_file_whatever_it_is(tmp_path):
    srv, _, project, auth = _setup(tmp_path)
    app_data = bytes(range(256)) * 2400  # 600 KB, not text
    (project / "app ü.zip").write_bytes(app_data)
    long = "line\n" * 200_000  # 1 MB of text: a document is shown to 512 KB only
    (project / "log.txt").write_text(long, encoding="utf-8", newline="")
    (tmp_path / "secret.txt").write_text("no", encoding="utf-8")

    def ask(path, folder=project):
        where = f"/api/codoh/raw?folder={quote(str(folder))}&path={quote(path, safe='&=')}"
        return srv.app.handle("GET", where, auth)

    got = ask("app ü.zip")
    assert got.status == 200 and got.path.read_bytes() == app_data and got.size == len(app_data)
    assert got.headers["Content-Disposition"] == "attachment; filename*=UTF-8''app%20%C3%BC.zip"
    assert "sandbox" in got.headers["Content-Security-Policy"]
    Image.effect_noise((900, 900), 80).save(project / "photo.png")
    photo = ask("photo.png")
    assert photo.size == (project / "photo.png").stat().st_size and photo.type == "image/png"
    seen = ask("photo.png&side=500")  # to look at, not to save
    assert seen.type == "image/jpeg" and 0 < len(seen.body) < photo.size
    text = ask("log.txt")
    assert text.type == "text/plain" and text.size == len(long)
    assert ask("../secret.txt").status == 404 and ask("gone.txt").status == 404
    Image.new("RGB", (9, 9)).save(tmp_path / "shot.png")  # one an answer in that chat shows
    assert ask(f"{tmp_path / 'shot.png'}&chat=c1").status == 200
    assert ask(str(tmp_path / "shot.png")).status == 404
    assert ask("secret.txt", tmp_path).status == 403  # not a folder Codoh works in
    assert srv.app.handle("GET", "/api/codoh/raw?path=log.txt", {}).status == 401


def test_a_video_has_a_secret_link_that_gives_pieces(tmp_path):
    srv, _, project, auth = _setup(tmp_path)
    (project / "clip.mov").write_bytes(bytes(range(100)))
    (project / "old.avi").write_bytes(b"avi")

    def ask(path, folder=project, headers=auth):
        where = f"/api/codoh/video?folder={quote(str(folder))}&path={quote(path)}"
        return srv.app.handle("GET", where, headers)

    url = "/" + json.loads(ask("clip.mov").body)["url"]
    whole = srv.app.handle("GET", url, {})  # a player can't send the phone's key
    assert (whole.status, whole.type, whole.size) == (200, "video/mp4", 100)
    piece = srv.app.handle("GET", url, {"range": "bytes=10-19"})
    assert (piece.status, piece.start, piece.size) == (206, 10, 10)
    assert piece.headers["Content-Range"] == "bytes 10-19/100"
    assert srv.app.handle("GET", url, {"range": "bytes=100-"}).status == 416
    assert srv.app.handle("GET", url[:-1], {}).status == 404
    assert srv.app.handle("POST", url, {}).status == 404
    assert ask("old.avi").status == ask("gone.mp4").status == 404
    assert ask("clip.mov", tmp_path).status == 403  # not a folder Codoh works in
    assert ask("clip.mov", headers={}).status == 401

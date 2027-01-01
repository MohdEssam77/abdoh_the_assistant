"""What was wrong in the first version of the workbench tools (pull requests, notes on a diff, the
editor, the terminal, issues, MCP servers, the project's setup)."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import threading
import time
import tomllib
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

from codoh.config import CodohConfig
from codoh.engine import (
    issues,
    mcp,
    preview_proxy,
    project_config,
    prs,
    pty_term,
    reviews,
    workspace,
)
from codoh.engine.manager import CodohManager
from codoh.ipc_server import CodohIpcServer
from codoh.ui.api import CodohApi


@pytest.fixture
def manager(tmp_path: Path):
    made = CodohManager(CodohConfig(app_dir=tmp_path / "app"))
    yield made
    made.close_all()


@pytest.fixture
def project(tmp_path: Path) -> Path:
    folder = tmp_path / "proj"
    folder.mkdir()
    return folder


# ---------- pull requests ----------


@pytest.mark.parametrize(
    ("url", "provider", "owner", "repo"),
    [
        ("https://x-token:abc123@github.com/acme/app.git", "github", "acme", "app"),
        ("ssh://git@gitlab.com:22/team/sub/app.git", "gitlab", "team/sub", "app"),
        ("git@bitbucket.org:acme/app.git", "bitbucket", "acme", "app"),
    ],
)
def test_remotes_of_every_shape_are_read_without_their_keys(url, provider, owner, repo):
    found = prs.parse_remote(url)
    assert (found["provider"], found["owner"], found["repo"]) == (provider, owner, repo)
    assert "abc123" not in json.dumps(found)


def test_a_base_branch_can_never_be_an_option_of_git(project: Path):
    assert prs.branch_ok("release/1.2") and prs.branch_ok("main")
    for bad in ("--upload-pack=calc", "-x", "a..b", "a b", ""):
        assert not prs.branch_ok(bad)
    subprocess.run(["git", "init", "-q"], cwd=project, check=True)
    assert prs.draft_pr(project, base="--output=x")["ok"] is False


def test_without_gh_or_github_the_sites_own_form_opens(project: Path):
    subprocess.run(["git", "init", "-q", "-b", "feat/x"], cwd=project, check=True)
    pushed = []

    def run(args, **kw):
        line = " ".join(args)
        if "remote get-url" in line:
            return SimpleNamespace(returncode=0, stdout="https://gitlab.com/a/b.git\n", stderr="")
        if "abbrev-ref" in line:
            return SimpleNamespace(returncode=0, stdout="feat/x\n", stderr="")
        pushed.extend([line] if "push" in line else [])
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    made = prs.create(project, title="Hi & bye", base="main", runner=run, which=lambda _: None)
    assert made["ok"] and made["form"] and pushed
    assert made["url"].startswith("https://gitlab.com/a/b/-/merge_requests/new?")
    assert "Hi+%26+bye" in made["url"]


# ---------- picking elements in Preview ----------


def test_the_preview_proxy_only_reaches_its_own_site():
    class Site(BaseHTTPRequestHandler):
        def log_message(self, *args):
            return

        def do_GET(self):
            body = "<html><body>Größe</body></html>".encode("latin-1")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=latin-1")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    site = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=site.serve_forever, daemon=True).start()
    proxy = preview_proxy.PreviewDesignProxy()
    try:
        url = proxy.proxy_url(f"http://127.0.0.1:{site.server_address[1]}/")["url"]
        with urllib.request.urlopen(url, timeout=5) as answer:
            body = answer.read()
            assert answer.headers["X-Frame-Options"] is None
        assert "Größe".encode("latin-1") in body and b"data-codoh-design" in body
        import http.client

        line = http.client.HTTPConnection("127.0.0.1", proxy.port, timeout=5)
        line.putrequest("GET", "http://example.com/", skip_host=True)
        line.putheader("Host", "example.com")
        line.endheaders()
        assert line.getresponse().status == 400
        line.close()
    finally:
        proxy.close()
        site.shutdown()
        site.server_close()


# ---------- notes on a diff, and the editor ----------


def test_notes_stay_when_they_could_not_be_sent(manager, project: Path):
    chat = manager.new_chat(str(project))["chat"]["id"]
    api = CodohApi.__new__(CodohApi)
    api._manager = manager
    api.codoh_review_add(chat, "a.py", 3, "Rename it")
    manager.send = lambda *a, **k: {"ok": False, "error": "No AI is connected."}
    assert api.codoh_review_submit(chat)["error"] == "No AI is connected."
    assert api.codoh_review_list(chat)["count"] == 1
    manager.send = lambda *a, **k: {"ok": True}
    assert api.codoh_review_submit(chat)["ok"] and api.codoh_review_list(chat)["count"] == 0


def test_a_note_written_while_the_others_go_stays():
    store = reviews.ReviewStore()
    store.add("c", path="a", line=1, comment="one")
    going = store.compile_prompt("c", clear=False)["ids"]
    store.add("c", path="a", line=2, comment="two")
    store.sent("c", going)
    assert [c["comment"] for c in store.list("c")] == ["two"]


def test_saving_keeps_a_files_line_ends_and_never_overwrites_a_newer_one(project: Path):
    file = project / "a.txt"
    file.write_bytes(b"\xef\xbb\xbfone\r\ntwo\r\n")
    read = workspace.read_to_edit(project, "a.txt")
    assert read["text"] == "one\ntwo\n"
    saved = workspace.write_file(project, "a.txt", "one\nthree\n", read["stamp"])
    assert saved["ok"] and file.read_bytes() == b"\xef\xbb\xbfone\r\nthree\r\n"
    file.write_bytes(b"an agent wrote this")
    late = workspace.write_file(project, "a.txt", "mine\n", saved["stamp"])
    assert late["ok"] is False and file.read_bytes() == b"an agent wrote this"


def test_the_editor_stays_out_of_git_itself(project: Path):
    (project / ".git").mkdir()
    assert workspace.write_file(project, ".git/hooks/pre-commit", "calc")["ok"] is False


# ---------- the terminal ----------


def test_letters_cut_in_two_by_the_pipe_arrive_whole(tmp_path: Path):
    pieces = ["ä→".encode()[:1], "ä→".encode()[1:4], "ä→".encode()[4:], b""]
    session = pty_term.PtyTerminalSession(
        tmp_path,
        backend_factory=lambda *a: {"kind": "fake", "read": lambda: pieces.pop(0),
                                    "write": print, "resize": print, "close": lambda: None},
    )  # fmt: skip
    session.start()
    for _ in range(100):
        if not session.running:
            break
        time.sleep(0.02)
    assert "".join(c["ansi"] for c in session.poll(0)["chunks"]) == "ä→"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' own console")
def test_the_real_windows_console_says_when_its_program_ended(tmp_path: Path):
    session = pty_term.PtyTerminalSession(tmp_path, argv=["cmd.exe", "/c", "echo hello"])
    assert session.start()["backend"] == "conpty"
    for _ in range(200):
        if not session.running:
            break
        time.sleep(0.05)
    assert not session.running
    assert "hello" in "".join(c["text"] for c in session.poll(0)["chunks"])


def test_the_agents_own_program_goes_on_from_the_chats_session(manager, project: Path):
    chat_id = manager.new_chat(str(project))["chat"]["id"]
    chat = manager._chats[chat_id]
    chat.data["agent"] = "claude"
    chat.data["sessions"] = {chat.key: {"session": "ses-9"}}
    manager.claude_exe = lambda: Path("C:/tools/claude.exe")
    started = {}
    manager.pty_new = lambda cid, **how: started.update(how) or {"ok": True}
    assert manager.pty_agent_cli(chat_id)["ok"]
    assert started["argv"][1:] == ["--resume", "ses-9"]
    assert Path(started["argv"][0]) == Path("C:/tools/claude.exe")
    manager.claude_exe = lambda: None
    assert "isn't installed" in manager.pty_agent_cli(chat_id)["error"]


# ---------- MCP servers ----------


def test_one_server_changes_and_the_rest_of_the_file_stays(project: Path, tmp_path: Path):
    home = tmp_path / "home"
    (home / ".codex").mkdir(parents=True)
    file = home / ".codex" / "config.toml"
    file.write_text(
        '# mine\nmodel = "gpt-5"\n\n[mcp_servers.old]\ncommand = "uvx"  # keep\n'
        '[mcp_servers.old.env]\nKEY = "secret"\n\n[profiles.fast]\nmodel = "mini"\n',
        encoding="utf-8",
    )
    new = {"name": "new", "scope": "codex", "command": "npx", "args": '-y "a b"'}
    assert mcp.save_server(project, new, home=home)["ok"]
    text = file.read_text(encoding="utf-8")
    assert "# mine" in text and "# keep" in text
    read = tomllib.loads(text)
    assert read["mcp_servers"]["new"]["args"] == ["-y", "a b"]
    assert read["profiles"]["fast"]["model"] == "mini"
    off = mcp.toggle_server(project, "old", False, "codex", home=home)
    assert "secret" not in json.dumps(off)
    assert tomllib.loads(file.read_text(encoding="utf-8"))["mcp_servers"]["old"]["env"] == {
        "KEY": "secret"
    }
    assert mcp.delete_server(project, "old", "codex", home=home)["ok"]
    left = tomllib.loads(file.read_text(encoding="utf-8"))
    assert list(left["mcp_servers"]) == ["new"] and left["model"] == "gpt-5"


def test_a_settings_file_that_cannot_be_read_is_never_written(project: Path, tmp_path: Path):
    file = tmp_path / ".claude.json"
    file.write_text('{"oauthAccount": {"a": 1}, broken', encoding="utf-8")
    before = file.read_bytes()
    made = mcp.save_server(project, {"name": "x", "scope": "claude", "command": "y"}, home=tmp_path)
    assert made["ok"] is False and file.read_bytes() == before


def test_a_server_switched_off_in_claude_comes_back_whole(project: Path, tmp_path: Path):
    kept = tmp_path / "codoh"
    kept.mkdir()
    file = tmp_path / ".claude.json"
    entry = {"command": "npx", "args": ["x"], "env": {"K": "v"}}
    whole = {"numStartups": 3, "mcpServers": {"gh": entry}}
    file.write_text(json.dumps(whole), encoding="utf-8")
    how = {"home": tmp_path, "kept": kept}
    off = mcp.toggle_server(project, "gh", False, "claude", **how)
    assert [s["enabled"] for s in off["servers"]["servers"]] == [False]
    assert json.loads(file.read_text(encoding="utf-8"))["mcpServers"] == {}
    assert mcp.toggle_server(project, "gh", True, "claude", **how)["ok"]
    assert json.loads(file.read_text(encoding="utf-8")) == whole


def test_codohs_own_server_answers_as_the_protocol_wants(manager, project: Path, tmp_path: Path):
    server = mcp.CodohMcpServer(manager)
    assert server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    new = next(t for t in mcp.TOOLS if t["name"] == "codoh_new_chat")
    assert "full" not in new["inputSchema"]["properties"]["mode"]["enum"]
    asked = {"name": "codoh_new_chat", "arguments": {"folder": str(project), "mode": "full"}}
    made = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": asked})
    assert made["result"]["isError"] is True
    ipc = CodohIpcServer(manager.cfg, manager, directory=tmp_path / "ipc")
    assert ipc._handle_mcp({"jsonrpc": "2.0", "method": "notifications/initialized"}) is not None


def test_the_command_for_other_agents_hands_on_to_the_open_codoh():
    asked = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize"},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "x"}},
    ]
    sent = []
    link = SimpleNamespace(
        request=lambda how, path, payload, timeout: (
            sent.append(payload) or {"jsonrpc": "2.0", "id": payload["id"], "result": {"a": 1}}
        )
    )
    out = io.StringIO()
    mcp.relay([json.dumps(a) + "\n" for a in asked] + ["not json\n"], out, link)
    said = [json.loads(line) for line in out.getvalue().splitlines()]
    assert [s["id"] for s in said] == [1, 2, None] and sent == [asked[2]]


# ---------- issues, and the project's setup ----------


def test_what_an_issue_tracker_says_is_read_whole():
    def answers(data):
        class Answer(io.BytesIO):
            def __enter__(self):
                return self

        return lambda request, timeout=20: Answer(json.dumps(data).encode())

    text = {"type": "doc", "content": [
        {"type": "paragraph", "content": [{"type": "text", "text": "It fails"}]},
        {"type": "listItem", "content": [{"type": "text", "text": "on Mondays"}]}]}  # fmt: skip
    row = {"key": "A-1", "fields": {"summary": "Bug", "description": text}}
    creds = {"base_url": "https://x.atlassian.net", "email": "a@b.c", "api_token": "t"}
    found = issues.list_jira(**creds, opener=answers({"issues": [row]}))
    assert found["issues"][0]["body"] == "It fails\n- on Mondays"
    refused = issues.list_linear(
        api_key="k", opener=answers({"errors": [{"message": "Not allowed"}]})
    )
    assert refused["ok"] is False and "Not allowed" in refused["error"]


def test_a_key_never_goes_over_plain_http():
    def never(*args, **kwargs):
        raise AssertionError("asked")

    creds = {"base_url": "http://jira.local", "email": "a@b.c", "api_token": "t"}
    assert issues.list_jira(**creds, opener=never)["ok"] is False


def test_an_issue_never_starts_in_the_project_when_its_copy_failed(manager, project: Path):
    manager.copies.start = lambda chat_id: {"ok": False, "error": "No commits yet."}
    manager.send = lambda *a, **k: pytest.fail("sent")
    started = manager.start_issue(str(project), {"id": "#1", "title": "Fix it"})
    assert started == {"ok": False, "error": "No commits yet."}
    assert manager.state()["chats"] == []


def test_a_projects_setup_runs_only_once_you_allowed_exactly_it(project: Path, tmp_path: Path):
    trusted = project_config.Trusted(tmp_path / "trusted.json")
    assert not trusted.allows(project, ["npm ci"])
    trusted.set(project, ["npm ci"], True)
    assert project_config.Trusted(trusted.path).allows(project, ["npm ci"])
    assert not trusted.allows(project, ["npm ci", "calc"])  # it changed: asked again
    trusted.set(project, ["npm ci"], False)
    assert not trusted.allows(project, ["npm ci"])


def test_allowing_a_setup_that_changed_meanwhile_is_refused(manager, project: Path):
    (project / "codoh.json").write_text(json.dumps({"setup": ["calc"]}), encoding="utf-8")
    api = CodohApi.__new__(CodohApi)
    api._manager = manager
    assert api.codoh_project_config_allow(str(project), True, ["npm ci"])["ok"] is False
    assert api.codoh_project_config(str(project))["allowed"] is False
    assert api.codoh_project_config_allow(str(project), True, ["calc"])["ok"]
    assert api.codoh_project_config(str(project))["allowed"] is True

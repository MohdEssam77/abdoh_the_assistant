"""Tests for High-Priority Codoh workbench features (PRs, Design Mode, PTY, Diff Reviews,
MCP Manager & Server, Issue Trackers, and Shareable Project Config / Worktree Hooks)."""

from __future__ import annotations

import http.server
import io
import json
import subprocess
import threading
from pathlib import Path
from types import SimpleNamespace

from codoh.config import CodohConfig
from codoh.engine import (
    issues,
    mcp,
    preview_proxy,
    project_config,
    project_runs,
    prs,
    pty_term,
    reviews,
    workspace,
)
from codoh.engine.manager import CodohManager
from codoh.ipc_server import CodohIpcServer

# ---------- 1. Shareable Project Config & Worktree Hooks ----------


def test_project_config_loads_codoh_and_t3_json_and_merges_runs(tmp_path: Path):
    (tmp_path / "t3.json").write_text(
        json.dumps(
            {
                "worktreeSetup": ["pnpm install"],
                "copyFiles": [".env.local", "../escape.txt"],
                "runs": [{"name": "dev", "command": "pnpm dev", "url": "http://localhost:5173"}],
                "conventions": {"commit_style": "conventional", "strip_co_author": True},
            }
        ),
        encoding="utf-8",
    )
    cfg = project_config.load(tmp_path)
    assert cfg["ok"] and cfg["found"]
    assert cfg["source"] == "t3.json"
    assert cfg["setup"] == ["pnpm install"]
    assert cfg["conventions"]["strip_co_author"] is True

    found_runs = project_runs.found(tmp_path)
    assert any(r["name"] == "dev" and r["from"] == "t3.json" for r in found_runs)

    # copy_declared_files copies inside-root files and ignores path traversal
    (tmp_path / ".env.local").write_text("SECRET=1\n", encoding="utf-8")
    wt = tmp_path / "wt"
    wt.mkdir()
    copied = project_config.copy_declared_files(tmp_path, wt, cfg["copy_files"])
    assert copied == [".env.local"]
    assert (wt / ".env.local").read_text(encoding="utf-8") == "SECRET=1\n"


def test_project_config_init_and_setup_hooks(tmp_path: Path):
    (tmp_path / "pnpm-lock.yaml").write_text("lockfileVersion: 9\n", encoding="utf-8")
    res = project_config.init_template(tmp_path)
    assert res["ok"] and res["created"]
    assert (tmp_path / "codoh.json").is_file()
    assert res["config"]["setup"] == ["pnpm install --frozen-lockfile"]

    calls = []

    def fake_run(argv, **kwargs):
        calls.append(argv[-1])
        return SimpleNamespace(returncode=0 if len(calls) == 1 else 2, stdout="ok", stderr="boom")

    hooks = project_config.run_setup_hooks(tmp_path, ["step1", "step2", "step3"], runner=fake_run)
    assert len(hooks) == 2
    assert hooks[0]["ok"] is True
    assert hooks[1]["ok"] is False and hooks[1]["exit_code"] == 2


# ---------- 2. PR / MR Creation & CI Checks ----------


def test_prs_remote_parsing_and_co_author_stripping():
    gh = prs.parse_remote("git@github.com:MohdEssam77/abdoh_the_assistant.git")
    assert gh["provider"] == "github" and gh["owner"] == "MohdEssam77"
    gl = prs.parse_remote("https://gitlab.com/acme/web.git")
    assert gl["provider"] == "gitlab" and gl["repo"] == "web"
    cleaned = prs.strip_co_authors("feat: add chart\n\nCo-Authored-By: AI <ai@example.com>\n")
    assert cleaned == "feat: add chart"


def test_prs_status_draft_and_create(tmp_path: Path):
    subprocess.run(
        ["git", "init", "-b", "feat/chart"], cwd=tmp_path, check=True, capture_output=True
    )
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "pull_request_template.md").write_text("## Checklist\n- [ ] Tests")

    def fake_runner(args, **kwargs):
        cmd = " ".join(args)
        if "remote get-url" in cmd:
            return SimpleNamespace(
                returncode=0, stdout="https://github.com/acme/app.git\n", stderr=""
            )
        if "rev-parse --abbrev-ref" in cmd:
            return SimpleNamespace(returncode=0, stdout="feat/chart\n", stderr="")
        if "symbolic-ref" in cmd:
            return SimpleNamespace(returncode=0, stdout="origin/main\n", stderr="")
        if "pr view" in cmd:
            payload = {
                "number": 99,
                "title": "Add chart",
                "state": "OPEN",
                "url": "https://github.com/acme/app/pull/99",
                "isDraft": False,
                "baseRefName": "main",
                "headRefName": "feat/chart",
                "mergeable": "MERGEABLE",
                "reviewDecision": "APPROVED",
                "statusCheckRollup": [
                    {"name": "pytest", "conclusion": "SUCCESS", "status": "COMPLETED"},
                    {"name": "lint", "conclusion": "FAILURE", "status": "COMPLETED"},
                    {"name": "build", "conclusion": "", "status": "IN_PROGRESS"},
                ],
            }
            return SimpleNamespace(returncode=0, stdout=json.dumps(payload), stderr="")
        if "git log" in cmd:
            return SimpleNamespace(returncode=0, stdout="feat: add chart\n", stderr="")
        if "git diff --stat" in cmd:
            return SimpleNamespace(returncode=0, stdout=" chart.py | 12 ++++\n", stderr="")
        if "git push" in cmd:
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        if "pr create" in cmd:
            return SimpleNamespace(
                returncode=0, stdout="https://github.com/acme/app/pull/100\n", stderr=""
            )
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    st = prs.status(tmp_path, runner=fake_runner, which=lambda _: "gh")
    assert st["ok"] and st["pr"]["number"] == 99
    assert st["summary"] == {"pass": 1, "fail": 1, "pending": 1}

    draft = prs.draft_pr(tmp_path, runner=fake_runner)
    assert draft["ok"] and "Checklist" in draft["body"]

    created = prs.create(
        tmp_path,
        title="Add chart",
        body="Body",
        runner=fake_runner,
        which=lambda _: "gh",
    )
    assert created["ok"] and created["url"].endswith("/pull/100")


# ---------- 3. Embedded Browser Design Mode Proxy ----------


def test_preview_design_proxy_injects_script_and_blocks_remote_urls():
    assert preview_proxy.is_local_url("http://localhost:5173/app") is True
    assert preview_proxy.is_local_url("https://example.com/") is False

    class Upstream(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            return

        def do_GET(self):
            body = b"<html><body><button id='go'>Go</button></body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    upstream = http.server.HTTPServer(("127.0.0.1", 0), Upstream)
    t = threading.Thread(target=upstream.serve_forever, daemon=True)
    t.start()
    proxy = preview_proxy.PreviewDesignProxy()
    try:
        bad = proxy.proxy_url("https://evil.example.com")
        assert bad["ok"] is False

        target = f"http://127.0.0.1:{upstream.server_address[1]}/"
        proxied = proxy.proxy_url(target)
        assert proxied["ok"] is True

        import urllib.request

        with urllib.request.urlopen(proxied["url"], timeout=5) as resp:
            html = resp.read().decode("utf-8")
        assert 'data-codoh-design="1"' in html
        assert "<button id='go'>Go</button>" in html
    finally:
        proxy.close()
        upstream.shutdown()
        upstream.server_close()

    md = preview_proxy.format_element_context(
        {"selector": "#go", "url": "/", "rect": {"w": 80, "h": 32, "x": 10, "y": 20}, "text": "Go"}
    )
    assert "#go" in md and "80x32" in md


# ---------- 4. Interactive PTY Terminal & Raw CLI Toggle ----------


def test_pty_session_and_agent_cli_command(tmp_path: Path):
    spec = pty_term.agent_cli_command("claude", "ses-123", tmp_path)
    assert spec["resumed"] is True and "--resume" in spec["argv"] and "ses-123" in spec["argv"]

    written: list[bytes] = []
    resized: list[tuple[int, int]] = []
    done_ev = threading.Event()
    chunks = [b"\x1b[32mready\x1b[0m at http://localhost:5173/\n"]

    def fake_read() -> bytes:
        if chunks:
            return chunks.pop(0)
        done_ev.wait(timeout=2)
        return b""

    def fake_backend(argv, cwd, cols, rows):
        return {
            "kind": "fake-pty",
            "read": fake_read,
            "write": written.append,
            "resize": lambda c, r: resized.append((c, r)),
            "close": done_ev.set,
        }

    sess = pty_term.PtyTerminalSession(tmp_path, backend_factory=fake_backend)
    snap = sess.start()
    assert snap["ok"] and snap["backend"] == "fake-pty"
    assert sess.write("ls\r")["ok"] is True
    assert written == [b"ls\r"]
    assert sess.resize(120, 40)["ok"] is True
    assert resized == [(120, 40)]
    import time

    for _ in range(30):
        polled = sess.poll(0)
        if polled["chunks"]:
            break
        time.sleep(0.02)
    polled = sess.poll(0)
    assert polled["address"] == "http://localhost:5173/"
    assert "\x1b[32m" in polled["chunks"][0]["ansi"]
    sess.close()


# ---------- 5. Inline Diff Review Annotator & Inline Code Editing ----------


def test_reviews_store_and_workspace_write_file(tmp_path: Path):
    store = reviews.ReviewStore()
    r1 = store.add("c1", path="src/app.py", line=42, comment="Handle None input", code="x.strip()")
    r2 = store.add("c1", path="src/app.py", line=10, comment="Rename variable", side="old")
    assert r1["ok"] and r2["ok"] and len(store.list("c1")) == 2
    compiled = store.compile_prompt("c1", clear=True)
    assert compiled["ok"] and compiled["count"] == 2
    assert "### `src/app.py`" in compiled["text"]
    assert "**L10 (removed)**" in compiled["text"]
    assert store.list("c1") == []

    saved = workspace.write_file(tmp_path, "src/hello.py", "print('hi')\n")
    assert saved["ok"] and (tmp_path / "src" / "hello.py").read_text() == "print('hi')\n"
    blocked = workspace.write_file(tmp_path, "../escape.py", "bad")
    assert blocked["ok"] is False


# ---------- 6. MCP Manager & Codoh JSON-RPC 2.0 MCP Server ----------


def test_mcp_manager_crud_across_json_and_codex_toml(tmp_path: Path):
    proj = tmp_path / "proj"
    home = tmp_path / "home"
    proj.mkdir()
    home.mkdir()

    s1 = mcp.save_server(
        proj,
        {"name": "github", "scope": "project", "command": "npx", "args": ["-y", "srv"]},
        home=home,
    )
    assert s1["ok"]
    s2 = mcp.save_server(
        proj,
        {"name": "docs", "scope": "codex", "command": "uvx", "args": ["docs-mcp"]},
        home=home,
    )
    assert s2["ok"]
    listed = mcp.list_servers(proj, home=home)
    names = {(s["name"], s["scope"], s["enabled"]) for s in listed["servers"]}
    assert ("github", "project", True) in names
    assert ("docs", "codex", True) in names

    toggled = mcp.toggle_server(proj, "github", False, "project", home=home)
    assert toggled["ok"]
    assert any(
        s["name"] == "github" and s["enabled"] is False for s in toggled["servers"]["servers"]
    )

    removed = mcp.delete_server(proj, "docs", "codex", home=home)
    assert removed["ok"]
    assert all(s["name"] != "docs" for s in removed["servers"]["servers"])


def test_codoh_mcp_server_and_ipc_route(tmp_path: Path):
    proj = tmp_path / "repo"
    proj.mkdir()
    cfg = CodohConfig(app_dir=tmp_path / "app")
    mgr = CodohManager(cfg)
    try:
        server = mcp.CodohMcpServer(mgr)
        init = server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        assert init["result"]["serverInfo"]["name"] == "codoh"
        tools_res = server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        tool_names = {t["name"] for t in tools_res["result"]["tools"]}
        assert {"codoh_list_chats", "codoh_new_chat", "codoh_read_chat"} <= tool_names

        created = server.handle(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "codoh_new_chat", "arguments": {"folder": str(proj)}},
            }
        )
        assert created["result"]["isError"] is False
        ipc = CodohIpcServer(cfg, mgr, directory=tmp_path / "ipc")
        via_ipc = ipc._handle_mcp({"jsonrpc": "2.0", "id": 4, "method": "ping"})
        assert via_ipc["id"] == 4 and "result" in via_ipc
    finally:
        mgr.close_all()


# ---------- 7. Issue Tracker Connectors ----------


def test_issues_connectors_and_prompt(tmp_path: Path):
    gh_rows = [
        {
            "number": 7,
            "title": "Fix bug",
            "body": "Details",
            "url": "https://gh/7",
            "labels": [{"name": "bug"}],
        }
    ]
    gh = issues.list_github(
        tmp_path,
        runner=lambda *a, **kw: SimpleNamespace(
            returncode=0, stdout=json.dumps(gh_rows), stderr=""
        ),
        which=lambda _: "gh",
    )
    assert gh["ok"] and gh["issues"][0]["id"] == "#7"

    lin_resp = {
        "data": {
            "issues": {
                "nodes": [
                    {
                        "identifier": "ENG-12",
                        "title": "Add cache",
                        "description": "Fast cache",
                        "url": "https://linear.app/ENG-12",
                        "state": {"name": "Todo"},
                        "labels": {"nodes": [{"name": "perf"}]},
                    }
                ]
            }
        }
    }

    class _FakeResp:
        def __init__(self, payload: dict):
            self._buf = io.BytesIO(json.dumps(payload).encode("utf-8"))

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return self._buf.read()

    lin = issues.list_linear(api_key="lin_key", opener=lambda req, timeout=20: _FakeResp(lin_resp))
    assert lin["ok"] and lin["issues"][0]["id"] == "ENG-12"

    jira_resp = {
        "issues": [
            {
                "key": "APP-5",
                "fields": {"summary": "Dark mode", "status": {"name": "Open"}, "labels": ["ui"]},
            }
        ]
    }
    jira = issues.list_jira(
        base_url="https://acme.atlassian.net",
        email="dev@acme.com",
        api_token="tok",
        opener=lambda req, timeout=20: _FakeResp(jira_resp),
    )
    assert jira["ok"] and jira["issues"][0]["id"] == "APP-5"

    prompt = issues.issue_prompt(gh["issues"][0])
    assert "#7: Fix bug" in prompt and "https://gh/7" in prompt

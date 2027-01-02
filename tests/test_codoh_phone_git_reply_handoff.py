"""Tests for Phone git subfolder repos, Phone Cloud/Where parity, Reply here opts/layout,
update release notes, full-transcript model handoff, and Customize sidebar CSS fixes."""

from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from abdoh_core import updates as core_updates
from abdoh_core.ai.agents.claude import ClaudeChat
from codoh import self_layout
from codoh.config import CodohConfig
from codoh.engine.manager import (
    HANDOFF_TOOL_CHARS,
    TRANSCRIPT,
    Codoh,
    render_transcript,
    summary_trimmed,
    without_transcript,
)
from codoh.phone import views as phone_views


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    )


def _init_repo(path: Path, filename: str, content: str, msg: str) -> None:
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-b", "main")
    _git(path, "config", "user.email", "test@example.com")
    _git(path, "config", "user.name", "Test User")
    (path / filename).write_text(content, encoding="utf-8")
    _git(path, "add", filename)
    _git(path, "commit", "-m", msg)


class _DummyRunner:
    kind = "local"

    def supports(self, agent: str, target) -> bool:
        return True

    def start(self, **kwargs):
        return SimpleNamespace(
            agent=kwargs["agent"],
            extra_dirs=[],
            alive=lambda: False,
            close=lambda: None,
        )


def _make_codoh(tmp_path: Path) -> Codoh:
    cfg = CodohConfig(app_dir=tmp_path / "app")
    codoh = Codoh(cfg, runner=_DummyRunner())
    codoh.accounts = lambda: {
        "claude": {"ready": True, "why": ""},
        "chatgpt": {"ready": True, "why": ""},
        "gemini": {"ready": True, "why": ""},
        "openrouter": {"ready": True, "why": ""},
    }
    return codoh


# ----- 1. Update release notes -----


def test_latest_release_keeps_notes_title_and_published_at():
    payload = {
        "tag_name": "v0.27.0",
        "name": "Codoh v0.27.0",
        "body": "### What's new\n- Phone cloud runs\n- Nested git repos",
        "published_at": "2026-12-31T15:00:00Z",
        "html_url": "https://github.com/MohdEssam77/abdoh_the_assistant/releases/tag/v0.27.0",
        "assets": [],
    }
    found = core_updates.latest_release(fetch=lambda url: payload)
    assert found is not None
    assert found["version"] == "0.27.0"
    assert found["title"] == "Codoh v0.27.0"
    assert "Phone cloud runs" in found["notes"]
    assert found["published_at"] == "2026-12-31T15:00:00Z"


def test_codoh_install_update_works_when_check_updates_setting_is_off(tmp_path):
    from codoh.ui.api import CodohApi, CodohUiState

    cfg = CodohConfig(app_dir=tmp_path / "app", check_updates=False)
    latest = {
        "version": "99.0.0",
        "url": "https://github.com/MohdEssam77/abdoh_the_assistant/releases/tag/v99.0.0",
        "download": "https://github.com/MohdEssam77/abdoh_the_assistant/releases/download/v99.0.0/Codoh-Setup.exe",
        "notes": "- Fix",
    }
    started = []

    class _FakeUpdater:
        status = {"state": "idle"}

        def install(self, info):
            started.append(info["version"])
            return {"state": "downloading", "version": info["version"], "percent": 0}

    api = CodohApi(
        cfg,
        manager=_make_codoh(tmp_path),
        voice=SimpleNamespace(),
        state=CodohUiState(),
        check_for_update=lambda force=False: latest,
    )
    api._updater = _FakeUpdater()
    assert api.check_update(force=False)["available"] is False
    assert api.check_update(force=True)["available"] is True
    res = api.install_update()
    assert res["state"] == "downloading"
    assert started == ["99.0.0"]


# ----- 2. Phone Git subfolder repos -----


def test_phone_changes_and_log_resolve_subfolder_repos(tmp_path):
    parent = tmp_path / "workspace"
    web = parent / "apps" / "web"
    api_repo = parent / "apps" / "api"
    _init_repo(web, "index.ts", "export const a = 1;\n", "init web")
    _init_repo(api_repo, "server.py", "print('ok')\n", "init api")
    # Make a change in apps/api so it's picked first when active_repo is empty
    (api_repo / "server.py").write_text("print('changed')\n", encoding="utf-8")

    codoh = _make_codoh(tmp_path)
    codoh.open_folder(str(parent))

    st = phone_views.get(codoh, "/api/codoh/changes", {"folder": str(parent)}, False)
    assert st["ok"] is True
    assert st["active_repo"] == "apps/api"
    assert {r["rel"] for r in st["repos"]} == {"apps/web", "apps/api"}
    assert any(f["path"] == "server.py" for f in st.get("unstaged", []))

    st_web = phone_views.get(
        codoh, "/api/codoh/changes", {"folder": str(parent), "repo": "apps/web"}, False
    )
    assert st_web["ok"] is True
    assert st_web["active_repo"] == "apps/web"
    assert st_web["branch"] == "main"

    log_auto = phone_views.get(codoh, "/api/codoh/log", {"folder": str(parent)}, False)
    assert log_auto["ok"] is True
    assert log_auto["active_repo"] == "apps/api"
    assert log_auto["commits"][0]["subject"] == "init api"

    # older commits and a search: the page has the repositories already
    look, codoh.changes = codoh.changes, lambda *a: pytest.fail("looked for them again")
    asked = {"folder": str(parent), "known": "1"}
    assert "repos" not in phone_views.get(codoh, "/api/codoh/log", asked, False)
    codoh.changes = look

    log_web = phone_views.get(
        codoh, "/api/codoh/log", {"folder": str(parent), "repo": "apps/web"}, False
    )
    assert log_web["ok"] is True
    assert log_web["commits"][0]["subject"] == "init web"


# ----- 3. Phone Cloud / Where / configure account parity -----


def test_phone_where_preview_and_new_chat_with_where_cloud(tmp_path):
    proj = tmp_path / "proj"
    proj.mkdir()
    codoh = _make_codoh(tmp_path)
    codoh.open_folder(str(proj))

    preview = phone_views.get(codoh, "/api/codoh/where", {"folder": str(proj)}, False)
    assert preview["ok"] is True
    assert "why_not" in preview and "copy_why_not" in preview

    made = phone_views.new_chat(codoh, str(proj), "", where="cloud")
    assert made["ok"] is True
    chat = codoh._chat(made["chat"])
    assert chat is not None
    assert chat.data["where"] == "cloud"

    # Switching provider via separate account + model keys in configure()
    cfg_res = codoh.configure(made["chat"], {"account": "chatgpt", "model": "gpt-5"})
    assert cfg_res["ok"] is True
    assert chat.data["account"] == "chatgpt"
    assert chat.data["model"] == "gpt-5"


# ----- 4. Reply here box options & Arrange layout -----


def test_reply_here_box_saves_opts_and_layout_has_reply_box(tmp_path):
    proj = tmp_path / "proj"
    proj.mkdir()
    codoh = _make_codoh(tmp_path)
    codoh.open_folder(str(proj))
    chat_id = codoh.new_chat(str(proj))["chat"]["id"]
    chat = codoh._chat(chat_id)
    assert chat is not None
    ans = chat.add("assistant", text="Here is an explanation.")
    # Prevent background thread from trying to invoke real agents
    codoh._background = lambda fn: None

    res = phone_views.post(
        codoh,
        "/api/codoh/box",
        {
            "id": chat_id,
            "box": "12345678-1234-1234-1234-1234567890ab",
            "parent": ans["id"],
            "quote": "explanation",
            "spot": 0,
            "text": "Explain more",
            "effort": "high",
            "account": "chatgpt",
            "model": "gpt-5",
        },
        False,
    )
    assert res["ok"] is True
    box = chat.by_id["12345678-1234-1234-1234-1234567890ab"]
    assert box["opts"] == {"effort": "high", "account": "chatgpt", "model": "gpt-5"}
    slimmed = phone_views.slim(box)
    assert slimmed["opts"] == box["opts"]

    place_ids = {p.id for p in self_layout.PLACES}
    assert "reply_box" in place_ids


# ----- 5. Full transcript on model switch -----


def test_model_switch_writes_full_transcript_when_trimmed_and_cleans_up(tmp_path):
    proj = tmp_path / "proj"
    proj.mkdir()
    codoh = _make_codoh(tmp_path)
    codoh.open_folder(str(proj))
    chat_id = codoh.new_chat(str(proj))["chat"]["id"]
    chat = codoh._chat(chat_id)
    assert chat is not None

    # Short chat: nothing trimmed, no transcript file needed
    chat.add("user", text="hi")
    chat.add("assistant", text="hello")
    assert summary_trimmed(chat.items) is False
    codoh._move(chat, "chatgpt", "gpt-5")
    assert not codoh.store.handoff_path(chat_id).exists()
    assert "full chat transcript" not in chat.data.get("handoff", "")

    # Add a long reply + tool with big output -> should write full transcript on switch
    long_reply = "DECISION-XYZ: " + ("detail " * 400)
    big_output = "LOG-LINE\n" * 2000
    chat.add("user", text="debug the crash")
    chat.add(
        "tool",
        kind_of="command",
        title="pytest",
        output=big_output,
        diff="--- a/x.py\n+++ b/x.py\n@@ -1 +1 @@\n-old\n+new\n",
    )
    chat.add("assistant", text=long_reply)

    codoh._move(chat, "gemini", "gemini-2.5-pro")
    snap = codoh.store.handoff_path(chat_id)
    assert snap.is_file()
    handoff = chat.data["handoff"]
    assert str(snap) in handoff
    # ... but on another computer that file isn't there (codoh/engine/moving.py)
    elsewhere = without_transcript(handoff)
    assert str(snap) not in elsewhere and "full chat transcript" not in elsewhere
    assert elsewhere.replace("\n", "") in handoff.replace("\n", "").replace(
        TRANSCRIPT.search(handoff).group(0).replace("\n", ""), ""
    )
    md = snap.read_text(encoding="utf-8")
    assert "DECISION-XYZ:" in md
    assert long_reply.strip() in md
    assert "truncated from" in md
    assert "--- a/x.py" in md

    # Cloud chat switch must NOT embed a local file path
    chat.data["where"] = "cloud"
    codoh._move(chat, "claude", "opus")
    assert "full chat transcript" not in chat.data.get("handoff", "")

    # /clear removes the handoff snapshot
    codoh.clear(chat_id)
    assert not snap.exists()

    # render_transcript caps huge tool output at max_tool_chars
    huge = "x" * (HANDOFF_TOOL_CHARS + 500)
    rendered = render_transcript(
        [{"kind": "tool", "kind_of": "command", "title": "run", "output": huge}]
    )
    assert "truncated from" in rendered


def test_claude_agent_adds_extra_dirs_flag(tmp_path):
    agent = ClaudeChat(Path("claude"), tmp_path, on_event=lambda e: None)
    agent.extra_dirs = [str(tmp_path / "handoffs")]
    cmd = agent.command()
    idx = cmd.index("--add-dir")
    assert cmd[idx + 1] == str(tmp_path / "handoffs")


# ----- 6. Customize sidebar CSS invariants -----


def test_customize_sidebar_css_prevents_stretched_bar_and_eye_overlap():
    shared_css = Path("src/abdoh_core/web/shared.css").read_text(encoding="utf-8")
    codoh_css = Path("src/codoh/ui/web/codoh.css").read_text(encoding="utf-8")
    assert ".ip-frame.inside > .ip-tools { top: 6px; bottom: auto; right: 6px; }" in shared_css
    assert ".ip-frame.inside.small > .ip-tools" in shared_css
    assert "body.customizing .cx-hidden-row { padding-right: 36px; }" in codoh_css

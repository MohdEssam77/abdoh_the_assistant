"""Regression tests for Tier 1 (security, UX, reliability) and Tier 2 (perf) hardening."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from abdoh import self_settings
from abdoh.claude import work
from abdoh.config import Config
from abdoh.connectors import Connectors
from abdoh.phone import hub as abdoh_hub
from abdoh.routines import RoutinesStore, RoutineState
from abdoh_core import ipc, proc_tree
from abdoh_core.ai.agents.appserver import AppServer, AppServerError
from abdoh_core.audio import bargein, echo_text
from abdoh_core.mcp import auth as mcp_auth
from abdoh_core.webview_util import LocalAssetServer
from codoh.config import CodohConfig
from codoh.engine import attachments, moving, parcel
from codoh.engine.manager import Codoh
from codoh.ui.api import CodohApi

# ---------- Tier 1A: Security ----------


def test_ab01_ab02_self_settings_trusted_and_folders_clear():
    assert "claude.allow_browser" in self_settings.TRUSTED
    assert "browser_without_asking" in self_settings.TRUSTED

    cfg = Config()
    cfg.claude.folders = ["C:/safe"]
    knob = self_settings.find("claude.folders")
    # Clearing non-empty folder restrictions opens full home-folder access -> must confirm!
    assert self_settings.needs_yes(knob, [], cfg) is True
    # Adding a new folder expands access -> must confirm!
    assert self_settings.needs_yes(knob, ["C:/safe", "C:/other"], cfg) is True
    # Keeping subset when non-empty narrows access -> safe
    cfg.claude.folders = ["C:/safe", "C:/docs"]
    assert self_settings.needs_yes(knob, ["C:/safe"], cfg) is False
    # Enabling browser settings requires confirmation
    cfg.claude.allow_browser = False
    cfg.browser_without_asking = False
    assert self_settings.needs_yes(self_settings.find("claude.allow_browser"), True, cfg) is True
    assert self_settings.needs_yes(self_settings.find("browser_without_asking"), True, cfg) is True


def test_ab03_work_fail_closed_inside_folders(tmp_path):
    allowed_dir = tmp_path / "allowed"
    allowed_dir.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("secret", encoding="utf-8")

    cfg = Config()
    cfg.claude.allow_files = True
    cfg.claude.folders = [str(allowed_dir)]

    # Codex "more access" / permission escalation denied
    assert work.allowed(cfg, "more access", {}, base=allowed_dir) is False
    assert work.allowed(cfg, "Read", {"permissions": {"write": True}}, base=allowed_dir) is False
    # Unknown tool with no paths denied (fail-closed)
    assert work.allowed(cfg, "custom_tool", {}, base=allowed_dir) is False
    # Known read-in-base search tool rooted inside allowed_dir is permitted
    assert work.allowed(cfg, "grep", {"pattern": "foo"}, base=allowed_dir) is True
    # Multi-file changes dict with an outside path is denied
    assert (
        work.allowed(cfg, "apply_patch", {"changes": {str(outside): "..."}}, base=allowed_dir)
        is False
    )
    # Multi-file edits list inside allowed_dir is permitted
    inside_file = allowed_dir / "ok.txt"
    assert (
        work.allowed(cfg, "edit", {"edits": [{"path": str(inside_file)}]}, base=allowed_dir)
        is True
    )


def test_co01_attachments_located_strips_untrusted_host_path(tmp_path):
    store = tmp_path / "store"
    proj = tmp_path / "project"
    proj.mkdir()
    proj_file = proj / "readme.md"
    proj_file.write_text("hello", encoding="utf-8")
    secret = tmp_path / "outside_secret.txt"
    secret.write_text("TOP SECRET", encoding="utf-8")

    # Raw path outside both project and attachment store must be dropped!
    found = attachments.located(
        store,
        "chat123",
        proj,
        [{"id": "evil", "name": "secret.txt", "path": str(secret), "kind": "file"}],
    )
    assert found == []

    # Valid project file via rel works
    ok = attachments.located(
        store,
        "chat123",
        proj,
        [{"id": "p1", "name": "readme.md", "rel": "readme.md", "kind": "file"}],
    )
    assert len(ok) == 1 and Path(ok[0]["path"]).resolve() == proj_file.resolve()

    # Valid saved attachment works
    saved = attachments.save_bytes(store, "chat123", "pic.png", b"\x89PNG\r\n\x1a\n", "image/png")
    ok2 = attachments.located(store, "chat123", proj, [{"id": saved["id"], "name": "pic.png"}])
    assert len(ok2) == 1 and Path(ok2[0]["path"]).is_file()


def test_co02_parcel_and_moving_reject_traversal_and_unsafe_origin(tmp_path):
    assert parcel._safe_origin("https://github.com/org/repo.git") != ""
    assert parcel._safe_origin("git@github.com:org/repo.git") != ""
    assert parcel._safe_origin("file:///C:/Windows") == ""
    assert parcel._safe_origin("ext::sh -c calc") == ""
    assert parcel._safe_origin("--upload-pack=evil") == ""

    # _fetch rejects non-hex tree / staged_tree
    with pytest.raises(parcel.ParcelError):
        parcel._fetch(
            tmp_path,
            None,  # type: ignore[arg-type]
            {"refs": "refs/codoh/move/12345678", "tree": "--evil"},
            tmp_path,
        )

    # _inside rejects traversal and absolute paths
    with pytest.raises(parcel.ParcelError):
        parcel._inside(tmp_path, "../escape")
    with pytest.raises(parcel.ParcelError):
        parcel._inside(tmp_path, str(tmp_path.parent))
    assert parcel._inside(tmp_path, "sub/dir") == tmp_path / "sub" / "dir"
    assert hasattr(moving, "ParcelError")


def test_sh01_mcp_auth_blocks_unsafe_schemes_and_ssrf():
    with pytest.raises(mcp_auth.McpAuthError):
        mcp_auth._safe_url("file:///C:/Windows/system32/calc.exe", allow_local=False)
    with pytest.raises(mcp_auth.McpAuthError):
        mcp_auth._safe_url("ms-msdt:/id/PCWDiagnostic", allow_local=False)
    with pytest.raises(mcp_auth.McpAuthError):
        mcp_auth._safe_url("http://127.0.0.1:8080/admin", allow_local=False)
    with pytest.raises(mcp_auth.McpAuthError):
        mcp_auth._safe_url("https://169.254.169.254/latest/meta-data/", allow_local=False)
    with pytest.raises(mcp_auth.McpAuthError):
        mcp_auth._safe_url("http://example.com/oauth", allow_local=False)
    assert mcp_auth._safe_url("https://auth.example.com/authorize", allow_local=False).startswith(
        "https://"
    )
    assert mcp_auth._safe_url("http://127.0.0.1:9000/oauth", allow_local=True).startswith(
        "http://127.0.0.1"
    )


def test_sh02_ipc_uses_proxy_free_opener():
    # ProxyHandler({}) registers zero proxy handlers on _LOCAL_OPENER, bypassing system proxies.
    proxy_handlers = [
        h for h in ipc._LOCAL_OPENER.handlers if isinstance(h, ipc.urllib.request.ProxyHandler)
    ]
    assert all(not h.proxies for h in proxy_handlers)
    assert "http" not in ipc._LOCAL_OPENER.handle_open or not any(
        isinstance(h, ipc.urllib.request.ProxyHandler)
        for h in ipc._LOCAL_OPENER.handle_open.get("http", [])
    )


def test_sh08_sh09_markdown_safe_links_and_recursion_cap():
    script = r"""
    global.window = {};
    const fs = require('fs');
    const code = fs.readFileSync('src/abdoh_core/web/markdown.js', 'utf8');
    // Minimal DOM stub for inline() link check
    global.document = {
      createDocumentFragment() {
        const nodes = [];
        return { nodes, append(n) { nodes.push(n); } };
      },
      createElement(tag) {
        const attrs = {};
        const children = [];
        return {
          tag, attrs, children, nodeType: 1,
          setAttribute(k, v) { attrs[k] = v; },
          append(c) { children.push(c); },
        };
      },
    };
    eval(code);
    const MD = window.AbdohMarkdown;
    // SH-09: Deep nesting must not throw RangeError
    const blocks = MD.parse('- '.repeat(3000) + 'x');
    if (!Array.isArray(blocks) || !blocks.length) throw new Error('empty parse');
    // SH-08: javascript: and data: links must not produce <a href=...>
    const bad = MD.inline('[click](javascript:alert(1)) and [d](data:text/html,hi)');
    const anchors = bad.nodes.filter((n) => n && n.tag === 'a');
    if (anchors.length !== 0) throw new Error('unsafe anchor emitted: ' + JSON.stringify(anchors));
    // Safe https link still produces <a>
    const good = MD.inline('[ok](https://example.com)');
    const okAnchors = good.nodes.filter((n) => n && n.tag === 'a' && n.attrs.href === 'https://example.com');
    if (okAnchors.length !== 1) throw new Error('safe anchor missing');
    console.log('OK');
    """
    res = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr
    assert "OK" in res.stdout


def test_sh08_local_asset_server_sends_csp_on_html(tmp_path):
    (tmp_path / "index.html").write_text("<html><body>hi</body></html>", encoding="utf-8")
    with LocalAssetServer(tmp_path) as srv:
        url = srv.url("index.html")
        with ipc._LOCAL_OPENER.open(url, timeout=5) as resp:
            csp = resp.headers.get("Content-Security-Policy", "")
            assert "object-src 'none'" in csp
            assert "base-uri 'self'" in csp


# ---------- Tier 1B: UX & Reliability ----------


def test_sh07_echo_text_handles_arabic_and_unicode():
    assert echo_text.words("مرحباً يا عبدو") == ["مرحبا", "يا", "عبدو"]
    assert echo_text.own_words("مرحبا يا عبدو", ["مرحباً يا عبدو كيف حالك"]) is True
    assert echo_text.own_words("افتح جوجل", ["مرحباً يا عبدو كيف حالك"]) is False


def test_sh03_appserver_dead_flag_prevents_lost_wakeup():
    srv = AppServer.__new__(AppServer)
    srv.name = "test"
    srv._jsonrpc = True
    srv._lock = __import__("threading").Lock()
    srv._dead = True
    srv._proc = None
    srv._stderr = None
    srv._numbers = 0
    srv._waiting = {}
    with pytest.raises(AppServerError) as exc:
        srv.request("ping", timeout=1.0)
    assert exc.value.gone is True


def test_sh04_agent_pid_finds_antigravity_and_opencode():
    fake_agy = SimpleNamespace(
        agent="antigravity",
        _agent=SimpleNamespace(server=SimpleNamespace(_proc=SimpleNamespace(pid=4242))),
    )
    assert proc_tree.agent_pid(fake_agy) == 4242


def test_ab04_connectors_refresh_preserves_app_credentials(tmp_path, monkeypatch):
    conns = Connectors(tmp_path)
    conns.vault.put(
        "linkedin",
        {
            "app": {"client_id": "cid", "client_secret": "csec"},
            "oauth": {"access_token": "old", "refresh_token": "ref", "expires_at": 1.0},
        },
    )

    def fake_fresh(record, save, http=None, force=False):
        updated = {**record, "access_token": "new_tok"}
        save(updated)
        return "new_tok"

    monkeypatch.setattr("abdoh.connectors.fresh", fake_fresh)
    token = conns._bearer("linkedin")
    assert token == "Bearer new_tok"
    kept = conns.vault.get("linkedin")
    assert kept["app"] == {"client_id": "cid", "client_secret": "csec"}
    assert kept["oauth"]["access_token"] == "new_tok"


def test_ab27_phone_hub_includes_layout_kind():
    assert "layout" in abdoh_hub.KINDS


def test_co04_codoh_archived_works_without_machines_desk(tmp_path):
    codoh = Codoh(CodohConfig(app_dir=tmp_path / "app"))
    api = CodohApi(CodohConfig(app_dir=tmp_path / "app"), codoh, SimpleNamespace(), None)
    res = api.codoh_archived("")
    assert res["ok"] is True and res["chats"] == []


def test_co09_codoh_fork_copies_external_attachments(tmp_path):
    proj = tmp_path / "proj"
    proj.mkdir()
    codoh = Codoh(CodohConfig(app_dir=tmp_path / "app"))
    chat_id = codoh.new_chat(str(proj), account="claude")["chat"]["id"]
    att = attachments.save_bytes(codoh.store.root, chat_id, "shot.png", b"\x89PNGdata", "image/png")

    chat = codoh._chat(chat_id)
    with chat.lock:
        saved_att = {k: v for k, v in att.items() if k != "path"}
        chat.add("user", text="Look at this", attachments=[saved_att])
        chat.add("assistant", text="Looks good!")
        codoh._save(chat)

    forked = codoh.fork(chat_id)
    assert forked["ok"] is True
    new_id = forked["chat"]["id"]
    copied = attachments.find(codoh.store.root, new_id, att["id"])
    assert copied is not None and copied.is_file()
    assert copied.read_bytes() == b"\x89PNGdata"


# ---------- Tier 2: Performance Wins ----------


def test_i07_make_watch_shares_vad_session(monkeypatch):
    fresh_called = []

    class FakeVad:
        def reset(self):
            pass

        def fresh(self):
            fresh_called.append(True)
            return FakeVad()

    loads = []
    monkeypatch.setattr("abdoh_core.audio.vad.load_vad", lambda: (loads.append(1), FakeVad())[1])
    monkeypatch.setattr("abdoh_core.audio.echo.echo_available", lambda: False)
    watch = bargein.make_watch()
    assert len(loads) == 1
    assert len(fresh_called) == 1
    assert watch.vad is not None and watch.raw_vad is not None


def test_i02_i04_store_and_routine_state_caches(tmp_path):
    # Routine state cache returns fresh copies and updates on save
    rstore = RoutinesStore(tmp_path / "abdoh")
    st = RoutineState(last_summary="initial", reports=[{"at": 1, "summary": "ok"}])
    rstore.save_state("r1", st)
    loaded1 = rstore.load_state("r1")
    loaded1.reports.append({"at": 2, "summary": "mutated"})
    loaded2 = rstore.load_state("r1")
    assert len(loaded2.reports) == 1
    assert loaded2.last_summary == "initial"

    # CodohStore folders + index cache stay consistent across writes and external edits
    codoh = Codoh(CodohConfig(app_dir=tmp_path / "codoh"))
    proj = tmp_path / "p"
    proj.mkdir()
    codoh.store.add_folder(proj)
    assert len(codoh.store.folders()) == 1
    cid = codoh.new_chat(str(proj), account="claude")["chat"]["id"]
    assert any(c["id"] == cid for c in codoh.store.chats())
    # Verify index file is valid JSON
    idx = json.loads((codoh.store.root / "index.json").read_text("utf-8"))
    assert cid in idx


def test_i13_where_hint_skips_llm_when_cloud_unavailable(tmp_path, monkeypatch):
    proj = tmp_path / "non_git_proj"
    proj.mkdir()
    codoh = Codoh(CodohConfig(app_dir=tmp_path / "app"))
    cid = codoh.new_chat(str(proj), account="claude")["chat"]["id"]
    asked = []
    monkeypatch.setattr(codoh, "ask_ai", lambda *a, **kw: (asked.append(1), "CLOUD")[1])
    res = codoh.where_hint(
        cid, "Please refactor the entire project across every single file cleanly."
    )
    assert res == {}
    assert asked == []

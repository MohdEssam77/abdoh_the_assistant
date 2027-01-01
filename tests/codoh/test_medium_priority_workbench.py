"""Tests for Medium-Priority Codoh features: Fan-Out Race worktrees, /goal loops &
Delegation DAG, Custom ACP/CLI Agent Registry, Multi-Repo Workspaces, Headless Serve & SSH
Remote Worktrees, Masked Secrets Vault (/secret), and Quick Tunnel Relay."""

from __future__ import annotations

import io
from pathlib import Path
from types import SimpleNamespace

from abdoh_core.ai.agents import custom
from codoh.config import CodohConfig
from codoh.engine import fanout, goals, secrets, ssh_remote, workspaces
from codoh.headless import HeadlessServer
from codoh.phone import tunnel

# ---------- 1. Isolated Worktree Fan-Out ("Race" Models) ----------


def test_fanout_race_start_pick_winner_and_cleanup(tmp_path: Path):
    created: list[dict] = []
    thrown: list[str] = []
    brought: list[str] = []

    def fake_make(folder, room):
        idx = len(created) + 1
        wt = tmp_path / f"wt{idx}"
        wt.mkdir()
        copy = {
            "id": f"k{idx}",
            "root": str(folder),
            "path": str(wt),
            "branch": f"codoh/copy-{idx}",
            "base": "",
        }
        created.append(copy)
        return copy, wt

    mgr = fanout.FanOutManager(
        tmp_path / "room",
        make_copy=fake_make,
        throw_away=lambda c: thrown.append(c["branch"]),
        bring=lambda c: (brought.append(c["branch"]), {"ok": True})[1],
    )
    res = mgr.start(
        tmp_path,
        "Build chart",
        [
            {"account": "code", "model": "opus", "label": "Opus"},
            {"account": "chatgpt", "model": "gpt", "label": "GPT"},
        ],
    )
    assert res["ok"] and len(res["race"]["candidates"]) == 2
    race_id = res["race"]["id"]

    mgr.update_candidate(race_id, "c1", status="done", summary="SVG chart")
    mgr.update_candidate(race_id, "c2", status="done", summary="Canvas chart")
    assert mgr.get(race_id)["state"] == "ready"

    win = mgr.pick_winner(race_id, "c1")
    assert win["ok"] and win["winner"] == "c1"
    assert brought == ["codoh/copy-1"]
    assert set(thrown) == {"codoh/copy-1", "codoh/copy-2"}


# ---------- 2. Autonomous /goal Loops & Cross-Agent Delegation DAG ----------


def test_goal_loop_parsing_verification_and_delegation_dag(tmp_path: Path):
    parsed = goals.parse_goal_command('/goal Fix auth --max-turns 4 --verify "pytest -q"')
    assert parsed == {"objective": "Fix auth", "max_turns": 4, "verify": "pytest -q"}
    assert goals.parse_delegations("[[delegate:codex|write tests]]") == [
        {"target": "codex", "task": "write tests"}
    ]

    attempts = [1, 0]

    def fake_run(argv, **kw):
        rc = attempts.pop(0)
        return SimpleNamespace(
            returncode=rc, stdout="ok" if rc == 0 else "", stderr="fail" if rc else ""
        )

    loop = goals.GoalLoopManager(runner=fake_run)
    started = loop.start("c1", "Fix auth", max_turns=3, verify="pytest -q")
    assert started["ok"] and "turn 1/3" in started["prompt"]

    t1 = loop.evaluate_turn("c1", tmp_path, "Tried fix")
    assert t1["continue"] is True and "turn 2/3" in t1["prompt"]

    t2 = loop.evaluate_turn("c1", tmp_path, "All fixed")
    assert t2["continue"] is False and t2["achieved"] is True

    dag = goals.DelegationGraph()
    n1 = dag.add("c1", "codex", "Write tests")["node"]
    n2 = dag.add("c1", "gemini", "Audit contrast", depends_on=[n1["id"]])["node"]
    assert [n["id"] for n in dag.ready_tasks("c1")] == [n1["id"]]
    dag.mark(n1["id"], "done", result="12 tests added")
    assert [n["id"] for n in dag.ready_tasks("c1")] == [n2["id"]]
    assert dag.add("c1", "codex", "too deep", depth=5)["ok"] is False


# ---------- 3. Custom ACP / CLI Agent Registry ----------


def test_custom_agents_presets_crud_and_cli_argv(tmp_path: Path):
    reg = custom.list_registry(
        tmp_path, which=lambda cmd: f"/usr/bin/{cmd}" if cmd == "copilot" else None
    )
    assert reg["ok"]
    cop = next(p for p in reg["presets"] if p["id"] == "copilot")
    assert cop["installed"] is True and cop["enabled"] is False

    enabled = custom.enable_preset(tmp_path, "copilot", which=lambda _: "/usr/bin/copilot")
    assert enabled["ok"] and any(a["id"] == "copilot" for a in enabled["registry"]["agents"])

    saved = custom.save_agent(
        tmp_path,
        {"id": "my-acp", "name": "My ACP", "protocol": "acp", "command": "myacp", "args": "--acp"},
    )
    assert saved["ok"] and saved["agent"]["args"] == ["--acp"]

    runner = custom.CliProcessAgent({"command": "echo", "args": ["-p", "{prompt}"]}, tmp_path)
    assert runner.build_argv("hello") == ["echo", "-p", "hello"]

    deleted = custom.delete_agent(tmp_path, "my-acp")
    assert deleted["ok"] and deleted["removed"] is True


# ---------- 4. Multi-Repo Workspaces ----------


def test_multi_repo_workspaces_and_coordinated_worktrees(tmp_path: Path):
    r1, r2 = tmp_path / "frontend", tmp_path / "backend"
    r1.mkdir()
    r2.mkdir()
    app_dir = tmp_path / "app"
    saved = workspaces.save_workspace(app_dir, "Fullstack", [str(r1), str(r2)])
    assert saved["ok"]
    wid = saved["workspace"]["id"]

    st = workspaces.workspace_status(app_dir, wid)
    assert st["ok"] and len(st["repos"]) == 2

    wt_res = workspaces.create_worktree_set(
        app_dir,
        wid,
        tmp_path / "room",
        make_copy=lambda p, room: ({"path": str(p), "branch": "codoh/copy-x"}, Path(p)),
    )
    assert wt_res["ok"] and len(wt_res["worktrees"]) == 2


# ---------- 5. Headless Server & SSH Remote Worktrees ----------


def test_ssh_remote_hosts_and_worktrees(tmp_path: Path):
    saved = ssh_remote.save_host(tmp_path, name="Build VPS", target="dev@10.0.0.5", port=2222)
    assert saved["ok"]
    host = saved["host"]

    def fake_ssh(argv, **kw):
        cmd = argv[-1]
        if "uname" in cmd:
            return SimpleNamespace(returncode=0, stdout="Linux\nbuild-01\n", stderr="")
        if "worktree add" in cmd:
            return SimpleNamespace(returncode=0, stdout="Preparing worktree\n", stderr="")
        if "worktree list" in cmd:
            out = (
                "worktree /srv/app\nbranch refs/heads/main\n\n"
                "worktree /srv/app-feat\nbranch refs/heads/feat/x\n"
            )
            return SimpleNamespace(returncode=0, stdout=out, stderr="")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    conn = ssh_remote.test_connection(host, runner=fake_ssh, which=lambda _: "ssh")
    assert conn["ok"] and conn["os"] == "Linux" and conn["hostname"] == "build-01"

    wt = ssh_remote.create_remote_worktree(
        host, "/srv/app", "feat/x", runner=fake_ssh, which=lambda _: "ssh"
    )
    assert wt["ok"] and wt["branch"] == "feat/x"

    listed = ssh_remote.list_remote_worktrees(
        host, "/srv/app", runner=fake_ssh, which=lambda _: "ssh"
    )
    assert listed["ok"] and len(listed["worktrees"]) == 2


def test_headless_server_status_and_lifecycle(tmp_path: Path):
    cfg = CodohConfig(app_dir=tmp_path / "app", phone_port=0)
    srv = HeadlessServer(cfg)
    try:
        st = srv.status()
        assert st["ok"] and st["running"] is False
    finally:
        srv.stop()


# ---------- 6. Masked Secrets Vault (/secret) ----------


def test_secrets_vault_encrypts_resolves_and_redacts(tmp_path: Path):
    vault = secrets.SecretVault(tmp_path)
    saved = vault.set_secret("API_TOKEN", "sk-super-secret-value-12345")
    assert saved["ok"]
    # Plaintext never stored on disk
    raw_disk = (tmp_path / "secrets.enc").read_bytes()
    assert b"sk-super-secret-value-12345" not in raw_disk

    resolved = vault.resolve_prompt("Call the API using {{secret:API_TOKEN}} and /secret API_TOKEN")
    assert resolved["ok"] is True
    assert "sk-super-secret-value-12345" not in resolved["prompt"]
    assert "$CODOH_SECRET_API_TOKEN" in resolved["prompt"]
    assert resolved["env"]["CODOH_SECRET_API_TOKEN"] == "sk-super-secret-value-12345"

    redacted = vault.redact("Debug log leaked sk-super-secret-value-12345 here")
    assert "sk-super-secret-value-12345" not in redacted
    assert "[REDACTED:API_TOKEN]" in redacted


# ---------- 7. Zero-Config Quick Tunnel & Active Mobile Previews ----------


def test_quick_tunnel_parses_trycloudflare_url_and_active_previews():
    class FakeProc:
        def __init__(self):
            self.stdout = io.StringIO(
                "INF Starting tunnel\nINF | https://swift-otter-42.trycloudflare.com |\n"
            )
            self._rc = None

        def poll(self):
            return self._rc

        def terminate(self):
            self._rc = 0

        def kill(self):
            self._rc = 0

    qt = tunnel.QuickTunnel(which=lambda _: "cloudflared", popen=lambda *a, **kw: FakeProc())
    started = qt.start(47821, wait_seconds=2.0)
    assert started["ok"] and started["url"] == "https://swift-otter-42.trycloudflare.com"
    qt.stop()
    assert qt.status()["running"] is False

    fake_mgr = SimpleNamespace(
        terminals=SimpleNamespace(
            _sessions={
                "c1": {
                    "t1": SimpleNamespace(
                        name="dev", address="http://localhost:5173/", running=True
                    )
                }
            }
        )
    )
    previews = tunnel.active_previews(fake_mgr)
    assert len(previews) == 1 and previews[0]["url"] == "http://localhost:5173/"

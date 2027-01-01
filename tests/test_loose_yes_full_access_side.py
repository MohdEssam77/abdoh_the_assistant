"""Tests for:
1. Loose "yes" confirmation matching & barge-in promotion in Abdoh.
2. Browser `full_access` trust tier (vault, policy, agent, voice warning confirmation).
3. Codoh `/side` (`/btw`) chat-level side conversation via `box_ask(parent="")`.
"""

from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from types import SimpleNamespace

from abdoh import system_skills
from abdoh.browser.agent import BrowserAgent
from abdoh.browser.engine import PageSnapshot
from abdoh.browser.policy import action_verdict
from abdoh.browser.vault import TRUST_TIERS, Site, SiteVault
from abdoh.commands.registry import CommandRegistry
from abdoh.config import Config
from abdoh.connector_actions import _linkedin_order
from abdoh.daemon import Daemon
from abdoh.events import Bus
from abdoh.local_skills import normalize
from abdoh.router import Router
from abdoh.speech.tts import FakeSpeaker
from codoh.config import CodohConfig
from codoh.engine import boxes
from codoh.engine.manager import Codoh
from codoh.phone.views import post as phone_post


def _make_daemon(tmp_path) -> Daemon:
    cfg = Config(app_dir=tmp_path)
    cfg.claude.backend = "off"
    router = Router(cfg, CommandRegistry(tmp_path / "none.yaml"))
    return Daemon(
        cfg,
        router,
        FakeSpeaker(),
        None,
        SimpleNamespace(detect=lambda b: False, reset=lambda: None),
        SimpleNamespace(transcribe=lambda audio: ""),
        bus=Bus(),
    )


# ---------- 1. Loose "yes" confirmations ----------


def test_loose_yes_accepts_natural_implied_phrases():
    phrases = [
        "proceed",
        "approve",
        "approved",
        "fire away",
        "go right ahead",
        "delete it",
        "repost it",
        "click it",
        "submit it",
        "works for me",
        "carry on",
        "please",
        "موافق",
    ]
    for phrase in phrases:
        assert system_skills.answer_to("Click Delete on LinkedIn?", normalize(phrase)) == "yes", (
            f"Expected loose yes for {phrase!r}"
        )


def test_loose_yes_delegates_indirect_confirmation_to_judge():
    seen: list[tuple[str, str]] = []

    def fake_judge(question: str, words: str) -> str:
        seen.append((question, words))
        return "yes"

    system_skills.set_judge(fake_judge)
    try:
        res = system_skills.answer_to(
            "Should I click Repost on LinkedIn?",
            normalize("I already told you to"),
        )
        assert res == "yes"
        assert seen and "already told you to" in seen[0][1]
    finally:
        system_skills.set_judge(None)


def test_bargein_promotes_implied_confirmations_while_waiting_for_ok(tmp_path, monkeypatch):
    daemon = _make_daemon(tmp_path)
    daemon.voice_watch = SimpleNamespace(
        pre_roll=lambda: b"",
        clean=lambda b, t: b,
        rearm=lambda: None,
        false_alarm=lambda: None,
    )
    daemon._answered = True
    monkeypatch.setattr("abdoh.daemon.record_until_silence", lambda *a, **kw: b"\x00\x01")
    daemon._browser_paused = SimpleNamespace(summary="click Delete")

    for spoken in ("Proceed", "Fire away", "Delete it", "Go"):
        daemon._you_stopped = False
        daemon.transcriber = SimpleNamespace(transcribe=lambda audio, s=spoken: s)
        assert daemon._heard_voice(SimpleNamespace(read=lambda: b"")) == spoken

    # Echo of Abdoh's own multi-word speech is still filtered out
    daemon._you_stopped = False
    daemon._said.append((time.monotonic(), "Abdoh waits for your OK to click Submit on Linkedin"))
    daemon.transcriber = SimpleNamespace(
        transcribe=lambda audio: "Abdoh waits for your OK to click"
    )
    assert daemon._heard_voice(SimpleNamespace(read=lambda: b"")) == ""


# ---------- 2. Browser full_access trust tier ----------


def test_browser_vault_and_policy_support_full_access(tmp_path):
    assert "full_access" in TRUST_TIERS
    vault = SiteVault(tmp_path)
    site = vault.register("https://example.com", name="Example", trust="ask_first")
    updated = vault.set_trust(site.id, "full_access")
    assert updated is not None and updated.trust == "full_access"
    assert vault.get(site.id).trust == "full_access"

    post_btn = {"tag": "button", "label": "Post", "role": "button"}
    pw_field = {"tag": "input", "input_type": "password", "label": "Password"}

    # Full access skips approval for mutating actions
    assert (
        action_verdict({"action": "click", "id": 1}, post_btn, False, full_access=True)[0] == "ok"
    )
    # Ask-first still requires approval
    assert (
        action_verdict({"action": "click", "id": 1}, post_btn, False, full_access=False)[0]
        == "approval"
    )
    # Read-only STILL blocks even if full_access=True were passed
    assert (
        action_verdict({"action": "click", "id": 1}, post_btn, True, full_access=True)[0]
        == "blocked"
    )
    # Password fields are ALWAYS blocked even in full_access
    assert (
        action_verdict(
            {"action": "type", "id": 2, "text": "secret"}, pw_field, False, full_access=True
        )[0]
        == "blocked"
    )


def test_browser_agent_runs_full_access_without_pausing_and_keeps_checks_read_only():
    acts: list[dict] = []
    opened_read_only: list[bool] = []
    snap_start = PageSnapshot(
        url="https://example.com/feed",
        title="Feed",
        text="Ready to post",
        elements=[{"id": 1, "tag": "button", "role": "button", "label": "Post"}],
    )
    snap_after = PageSnapshot(url="https://example.com/feed", title="Feed", text="Posted!")

    class FakeSession:
        def __init__(self, read_only: bool):
            self.read_only = read_only

        def goto(self, url: str) -> PageSnapshot:
            return snap_start

        def act(self, action: dict) -> PageSnapshot:
            acts.append(dict(action))
            return snap_after

    class FakeManager:
        vault = SimpleNamespace(get=lambda sid: None)

        @contextmanager
        def session(self, site, *, read_only=True, use_interactive=False, task=""):
            opened_read_only.append(read_only)
            yield FakeSession(read_only)

    replies = iter(
        [
            '{"action": "click", "id": 1}',
            '{"action": "done", "summary": "Posted it."}',
        ]
    )
    fake_brain = SimpleNamespace(
        account_id="test",
        stream=lambda prompt, **kw: [next(replies)],
    )
    site = Site(
        id="s1",
        name="Example",
        url="https://example.com",
        allowed_origins=["https://example.com"],
        trust="full_access",
    )
    agent = BrowserAgent(FakeManager(), fake_brain)
    res = agent.run(site, "Post my update")
    assert res["ok"] is True
    assert "paused" not in res
    assert opened_read_only == [False]
    assert len(acts) == 1 and acts[0].get("approved") is True
    assert agent.did

    # A background check (read_only=True) stays read-only even on a full_access site
    replies_ro = iter(['{"action": "done", "summary": "Checked."}'])
    fake_brain_ro = SimpleNamespace(
        account_id="test",
        stream=lambda prompt, **kw: [next(replies_ro)],
    )
    agent_ro = BrowserAgent(FakeManager(), fake_brain_ro)
    res_ro = agent_ro.run(site, "Check updates", read_only=True)
    assert res_ro["ok"] is True
    assert opened_read_only == [False, True]


def test_voice_full_access_requires_confirmation_with_warning(tmp_path):
    daemon = _make_daemon(tmp_path)
    vault = daemon.browser_manager().vault
    site = vault.register("https://www.linkedin.com", name="LinkedIn", trust="ask_first")

    reply = daemon._browser_action("trust | LinkedIn | full access")
    assert "warning" in reply.lower()
    assert "without asking" in reply.lower()
    # Not changed until confirmed
    assert vault.get(site.id).trust == "ask_first"

    # Loose confirmation ("proceed") enables full_access
    confirmed = daemon.router.handle("proceed")
    assert "full access" in confirmed.lower()
    assert vault.get(site.id).trust == "full_access"
    # LinkedIn connector order also recognizes full_access
    assert "ACTION browser first" in _linkedin_order(tmp_path)


# ---------- 3. Codoh /side (/btw) chat-level side conversation ----------


def test_codoh_side_panel_thread_via_box_ask_and_phone_api(tmp_path, monkeypatch):
    project = tmp_path / "proj"
    project.mkdir()
    codoh = Codoh(CodohConfig(app_dir=tmp_path / "app"))
    chat_id = codoh.new_chat(str(project), account="claude")["chat"]["id"]

    answered = threading.Event()

    def fake_side(chat, box, at, show):
        show("Here is how auth works in this project.", "done")
        answered.set()
        return "Here is how auth works in this project."

    monkeypatch.setattr(codoh, "_by_copy", lambda *a, **kw: "")
    monkeypatch.setattr(codoh, "_by_side", fake_side)

    box_id = "11111111-2222-3333-4444-555555555555"
    res = codoh.box_ask(chat_id, box_id, "How does auth work?", parent="", effort="high")
    assert res["ok"] is True
    assert answered.wait(3.0)

    # Wait briefly for _answer_boxes to finish saving
    deadline = time.monotonic() + 2.0
    box = None
    while time.monotonic() < deadline:
        snap = codoh.chat(chat_id)
        box = next((i for i in snap["items"] if i["id"] == box_id), None)
        if box and box["talk"][-1].get("state") == "done":
            break
        time.sleep(0.02)

    assert box is not None
    assert box["kind"] == "thread"
    assert box["parent"] == ""
    assert box["opts"] == {"effort": "high"}
    assert "auth works" in box["talk"][-1]["text"]

    # Formatting helpers handle chat-level side threads cleanly
    assert "Side panel" in boxes.about(box)
    assert boxes.line(box).startswith("- On the side they asked")
    task_text = boxes.task(box)
    assert not task_text.startswith(">")
    assert "Do this, as we said on the side:" in task_text

    # Phone API /api/codoh/box works with empty parent too
    answered.clear()
    phone_res = phone_post(
        codoh,
        "/api/codoh/box",
        {"id": chat_id, "box": box_id, "text": "And where are tokens stored?", "parent": ""},
        False,
    )
    assert phone_res["ok"] is True
    assert answered.wait(3.0)

    # Clear (delete) and undo (undelete)
    del_res = codoh.box_do(chat_id, box_id, "delete")
    assert del_res["ok"] is True
    snap2 = codoh.chat(chat_id)
    assert next(i for i in snap2["items"] if i["id"] == box_id).get("gone") is True

    undo_res = codoh.box_do(chat_id, box_id, "undelete")
    assert undo_res["ok"] is True
    snap3 = codoh.chat(chat_id)
    assert not next(i for i in snap3["items"] if i["id"] == box_id).get("gone")

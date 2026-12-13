"""Tests for Codoh voice dictation, attachments, model-targeted queue, and parallel
multi-agent orchestration (Stories 222 & 223)."""

import base64
import threading
import time
from pathlib import Path

from test_codoh_manager import items
from test_codoh_steps import GROUPS, finish, steps_world

from abdoh.codoh import attachments, steps
from abdoh.codoh.agents import acp
from abdoh.codoh.agents.codex import CodexChat

PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


# ----- Story 222: Attachments -----


def test_attachments_project_external_and_base64(tmp_path):
    store = tmp_path / "codoh"
    proj = tmp_path / "proj"
    proj.mkdir()
    in_proj = proj / "src" / "main.py"
    in_proj.parent.mkdir()
    in_proj.write_text("x = 1\n", encoding="utf-8")

    ext_file = tmp_path / "shot.png"
    ext_file.write_bytes(PNG_1X1)

    a1 = attachments.from_local_path(store, "c1", proj, str(in_proj))
    assert a1["rel"] == "src/main.py" and a1["kind"] == "file"

    a2 = attachments.from_local_path(store, "c1", proj, str(ext_file))
    assert a2["rel"] == "" and a2["kind"] == "image" and a2["mime"] == "image/png"
    assert Path(a2["path"]).is_file() and Path(a2["path"]) != ext_file

    b64 = base64.b64encode(PNG_1X1).decode("ascii")
    a3 = attachments.save_base64(store, "c1", "clip.png", f"data:image/png;base64,{b64}")
    assert a3["kind"] == "image" and Path(a3["path"]).is_file()

    prompt, images = attachments.prepare_prompt("Check these", [a1, a2])
    assert "src/main.py" in prompt and "shot.png" in prompt
    assert len(images) == 1 and images[0]["mime"] == "image/png"

    attachments.cleanup_chat(store, "c1")
    assert not attachments.attachments_dir(store, "c1").exists()


def test_codex_and_acp_support_image_attachments(tmp_path):
    img_path = tmp_path / "ui.png"
    img_path.write_bytes(PNG_1X1)
    chat = CodexChat(tmp_path / "codex.exe", tmp_path, lambda ev: None)
    chat.session_id = "th-1"
    params = chat._turn_params("look", [{"path": str(img_path), "mime": "image/png"}])
    assert params["input"][0] == {"type": "localImage", "path": str(img_path)}
    assert params["input"][1] == {"type": "text", "text": "look"}

    block = acp.image_block(PNG_1X1, "image/jpeg")
    assert block["type"] == "image" and block["mimeType"] == "image/jpeg"


# ----- Story 222: Model-targeted queue -----


def test_model_targeted_queue_and_remove_clear(tmp_path):
    world = steps_world(tmp_path)
    codoh = world.codoh
    chat_id = world.chat()

    assert codoh.send(chat_id, "first task")["ok"]
    first_engine = world.engines[0]

    # Queue two messages while busy: one explicitly targeted to GPT-6.2, one removable
    assert codoh.send(chat_id, "review it", target="chatgpt:gpt-6.2") == {
        "ok": True,
        "queued": True,
    }
    assert codoh.send(chat_id, "temp note") == {"ok": True, "queued": True}

    snap = codoh.chat(chat_id)
    assert len(snap["queue_items"]) == 2
    assert snap["queue_items"][0]["target"]["name"] == "GPT-6.2"
    temp_id = snap["queue_items"][1]["id"]

    # Remove the second queued item
    assert codoh.queue_remove(chat_id, temp_id)["ok"]
    assert len(codoh.chat(chat_id)["queue_items"]) == 1

    # Finishing first turn automatically switches to GPT-6.2 and runs queued message
    first_engine.on_event({"type": "done", "ok": True, "seconds": 2.0})
    assert len(world.engines) == 2
    assert world.engines[1].agent == "codex"
    assert world.engines[1].settings["model"] == "gpt-6.2"
    assert world.engines[1].sent[-1].endswith("review it")

    # Queue and clear all
    codoh.send(chat_id, "one more")
    assert len(codoh.chat(chat_id)["queue_items"]) == 1
    assert codoh.queue_clear(chat_id)["ok"]
    assert codoh.chat(chat_id)["queue_items"] == []


# ----- Story 222: Voice dictation (local STT without router/TTS) -----


def test_daemon_dictation_transcribes_without_calling_router(tmp_path):
    from abdoh.config import Config
    from abdoh.daemon import Daemon

    class FakeMic:
        def clear(self):
            pass

        def read(self):
            time.sleep(0.01)
            return b"\x10\x00" * 1600

    class FakeTranscriber:
        def transcribe(self, audio):
            assert len(audio) >= 1600
            return "refactor the parser helper"

    from types import SimpleNamespace

    router_called = []
    fake_router = SimpleNamespace(
        add_builtin=lambda *a, **k: None,
        handle=lambda *a, **k: router_called.append(a),
    )
    cfg = Config(app_dir=tmp_path)
    d = Daemon(
        cfg,
        router=fake_router,
        speaker=SimpleNamespace(),
        mic_factory=lambda: FakeMic(),
        engine=None,
        transcriber=FakeTranscriber(),
    )
    assert d.start_dictation()["ok"] is True

    # Simulate main loop servicing _capture on background thread
    mic = FakeMic()
    t = threading.Thread(target=d._record_capture, args=(mic,), daemon=True)
    t.start()
    time.sleep(0.08)
    res = d.stop_dictation(cancel=False)
    t.join(timeout=2)
    assert res == {"ok": True, "text": "refactor the parser helper"}
    assert router_called == []

    # Cancel path returns empty text cleanly
    assert d.start_dictation()["ok"] is True
    t2 = threading.Thread(target=d._record_capture, args=(mic,), daemon=True)
    t2.start()
    time.sleep(0.04)
    cancelled = d.stop_dictation(cancel=True)
    t2.join(timeout=2)
    assert cancelled == {"ok": True, "text": ""}


# ----- Story 223: Flexible parallel & hybrid parsing -----


def test_parse_parallel_then_combine():
    found = steps.parse(
        "Use Opus 5.5 for the backend and use GPT-6.2 for the frontend, "
        "then combine them using Sonnet 5.5",
        GROUPS,
    )
    assert found is not None and len(found) == 3
    assert found[0]["model"]["name"] == "Opus 5.5"
    assert found[1]["model"]["name"] == "GPT-6.2"
    assert found[2]["model"]["name"] == "Sonnet 5.5"
    assert found[0]["stage"] == 0 and found[1]["stage"] == 0
    assert found[0]["parallel"] is True and found[1]["parallel"] is True
    assert found[2]["stage"] == 1 and found[2]["parallel"] is False
    assert found[2]["kind"] == steps.COMBINE


def test_parse_comma_chained_plan_verify_implement_stays_sequential():
    found = steps.parse(
        "Plan with Opus 5.5, verify with GPT-6.2, and then implement with Sonnet 5.5",
        GROUPS,
    )
    assert found is not None and len(found) == 3
    assert [s["stage"] for s in found] == [0, 1, 2]
    assert [s["parallel"] for s in found] == [False, False, False]
    assert [s["kind"] for s in found] == [steps.PLAN, steps.REVIEW, steps.CHANGE]


def test_parse_same_model_parallel_workers_and_broadcast():
    same = steps.parse(
        "Have two Sonnet agents work in parallel: one on auth and one on billing",
        GROUPS,
    )
    assert same is not None and len(same) == 2
    assert same[0]["parallel"] is True and same[1]["parallel"] is True
    assert same[0]["stage"] == same[1]["stage"] == 0
    assert same[0]["label"] == "Sonnet 5.5 #1"
    assert same[1]["label"] == "Sonnet 5.5 #2"

    bcast = steps.parse("Have both Opus 5.5 and GPT-6.2 review the architecture", GROUPS)
    assert bcast is not None and len(bcast) == 2
    assert bcast[0]["parallel"] is True and bcast[1]["parallel"] is True
    assert bcast[0]["stage"] == bcast[1]["stage"] == 0


def test_parallel_stage_handoff_gives_combine_both_outputs_in_full():
    plan = [
        {"model": {"name": "Opus 5.5"}, "kind": "plan", "task": "Backend", "stage": 0,
         "parallel": True, "answer": "A" * 4000, "state": "done"},
        {"model": {"name": "GPT-6.2"}, "kind": "plan", "task": "Frontend", "stage": 0,
         "parallel": True, "answer": "B" * 4000, "state": "done"},
        {"model": {"name": "Sonnet 5.5"}, "kind": "combine", "task": "Combine them", "stage": 1,
         "parallel": False},
    ]  # fmt: skip
    h0 = steps.handoff("Build feature", plan, 0)
    assert "in parallel alongside GPT-6.2" in h0

    h2 = steps.handoff("Build feature", plan, 2)
    assert "A" * 4000 in h2 and "B" * 4000 in h2


# ----- Story 223: Concurrent execution + per-worker approvals + stage advancement -----


def test_parallel_workers_run_simultaneously_route_approvals_and_advance_to_combine(tmp_path):
    world = steps_world(tmp_path)
    codoh = world.codoh
    chat_id = world.chat()

    prompt = (
        "Use Opus 5.5 to design the backend and GPT-6.2 to design the frontend, "
        "then combine them using Sonnet 5.5"
    )
    assert codoh.send(chat_id, prompt)["ok"]
    assert codoh.steps_action(chat_id, "run")["ok"]

    # Both Stage 0 workers spawned concurrently!
    assert len(world.engines) == 2
    opus_eng, gpt_eng = world.engines[0], world.engines[1]
    assert opus_eng.agent == "claude" and gpt_eng.agent == "codex"
    assert len(opus_eng.sent) == 1 and len(gpt_eng.sent) == 1

    state = codoh.chat(chat_id)
    assert state["running"] is True
    assert "2 agents working" in state["status"]

    # Worker 1 asks an approval; answering it routes ONLY to opus_eng, not gpt_eng
    opus_eng.on_event(
        {"type": "approval", "id": "req-1", "tool": "Bash", "input": {"command": "pytest"}}
    )
    assert codoh.chat(chat_id)["status"] == "Waiting for you"
    ask = items(codoh, chat_id, "approval")[0]
    assert codoh.answer(chat_id, ask["id"], "allow")["ok"]
    assert len(opus_eng.answers) == 1 and gpt_eng.answers == []

    # Worker 1 finishes -> Stage 1 must NOT start until Worker 2 also finishes!
    finish(opus_eng, "Backend architecture ready.")
    assert len(world.engines) == 2
    assert codoh.chat(chat_id)["running"] is True

    # Worker 2 finishes -> Stage 1 (Sonnet combine) automatically launches with BOTH outputs!
    finish(gpt_eng, "Frontend architecture ready.")
    assert len(world.engines) == 3
    sonnet_eng = world.engines[2]
    assert sonnet_eng.settings["model"] == "sonnet"
    assert "Backend architecture ready." in sonnet_eng.sent[-1]
    assert "Frontend architecture ready." in sonnet_eng.sent[-1]

    finish(sonnet_eng, "Combined backend and frontend cleanly.")
    final = codoh.chat(chat_id)
    assert final["running"] is False
    run = items(codoh, chat_id, "steps")[-1]["run"]
    assert run["state"] == "done"
    assert [s["state"] for s in run["steps"]] == ["done", "done", "done"]

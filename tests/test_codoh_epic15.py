"""Tests for Codoh voice dictation, attachments, model-targeted queue, and parallel
multi-agent orchestration (Stories 222 & 223)."""

import base64
import threading
import time
from pathlib import Path

from test_codoh_manager import items
from test_codoh_steps import GROUPS, finish, steps_world

from abdoh_core.ai.agents import acp
from abdoh_core.ai.agents.codex import CodexChat
from codoh.engine import attachments, steps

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
            heard.append(1)
            return b"\x10\x00" * 1600

    heard = []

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
    deadline = time.monotonic() + 10
    while len(heard) < 4 and time.monotonic() < deadline:  # (a busy computer takes its time)
        time.sleep(0.01)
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


# ----- AI orchestrator planner & steps splitting bug fixes -----


def test_openrouter_provider_prefix_and_bare_company_name_do_not_falsely_split():
    from abdoh_core.ai.agents import models as model_list

    assert model_list.norm("OpenAI: GPT-5") == "gpt5"
    assert model_list.norm("Anthropic: Claude Opus 5.5") == "opus55"

    groups_with_openrouter = [
        *GROUPS,
        {
            "account": "openrouter",
            "agent": "opencode",
            "ready": True,
            "models": [
                {"id": "openai/gpt-5", "name": "OpenAI: GPT-5"},
                {"id": "google/gemini-3-pro", "name": "Google: Gemini 3 Pro"},
            ],
        },
    ]
    own = {"account": "chatgpt", "agent": "codex", "model": "gpt-6.2", "name": "GPT-6.2"}
    prompt = (
        "Abdoh having its own browser where I can log into my university accounts. "
        + ("Keep checking my assignments and wake up automatically. " * 14)
        + "So basically similar to what Dot is doing in OpenAI. "
        "Just tell me how we can do it. I want you to discuss this point and the idea "
        "and how we can build this in the best way ever with Opus 5.5. "
        "So have a discussion and tell me the plan in simple words."
    )
    parsed = steps.parse(prompt, groups_with_openrouter, own=own)
    assert parsed is not None
    assert len(parsed) == 1
    assert parsed[0]["kind"] == steps.DISCUSS
    assert [m["name"] for m in parsed[0]["with"]] == ["GPT-6.2", "Opus 5.5"]
    assert "in OpenAI" in parsed[0]["task"]
    assert len(parsed[0]["task"]) > 600  # no longer truncated at 600 chars


def test_ai_planner_pre_filter_and_json_parser():
    own = {"account": "claude", "agent": "claude", "model": "opus", "name": "Opus 5.5"}

    assert steps.needs_planner("Fix the login bug in auth.py", GROUPS) is False
    assert steps.needs_planner("@GPT-6.2 fix the typo in README", GROUPS) is False
    assert steps.needs_planner("Brainstorm this idea and discuss it with GPT-6.2", GROUPS) is True
    assert steps.needs_planner("Plan with Opus 5.5 and implement with GPT-6.2", GROUPS) is True

    mode, parsed = steps.parse_planner_json('{"mode": "single"}', GROUPS, own)
    assert mode == "single" and parsed is None

    raw_multi = """```json
    {
      "mode": "steps",
      "steps": [
        {"model": "Opus 5.5", "kind": "plan", "stage": 0, "task": "Design backend API"},
        {"model": "GPT-6.2", "kind": "plan", "stage": 0, "task": "Design frontend UI"},
        {"model": "Sonnet 5.5", "kind": "combine", "stage": 1, "task": "Merge both plans"}
      ]
    }
    ```"""
    mode, parsed = steps.parse_planner_json(raw_multi, GROUPS, own)
    assert mode == "steps" and parsed is not None and len(parsed) == 3
    assert parsed[0]["parallel"] is True and parsed[1]["parallel"] is True
    assert parsed[2]["parallel"] is False and parsed[2]["stage"] == 1
    assert parsed[0]["model"]["name"] == "Opus 5.5"
    assert parsed[1]["model"]["name"] == "GPT-6.2"
    assert parsed[2]["model"]["name"] == "Sonnet 5.5"

    # Malformed JSON triggers clean fallback signal
    assert steps.parse_planner_json("not valid json at all", GROUPS, own) == ("error", None)


def test_codoh_send_uses_ai_planner_and_single_escape_hatch(tmp_path):
    world = steps_world(tmp_path)
    codoh = world.codoh
    chat_id = world.chat()

    # 1. AI planner says "single" -> bypasses regex splitting and sends as one normal prompt
    calls = []

    def say_single(prompt):
        calls.append(prompt)
        return '{"mode": "single"}'

    codoh.plan_with_ai = say_single
    msg = "Explain what Dot in OpenAI does and compare it to Opus 5.5"
    assert codoh.send(chat_id, msg)["ok"]
    assert len(calls) == 1
    assert items(codoh, chat_id, "steps") == []
    assert len(world.engines) == 1
    finish(world.engines[0], "Here is the comparison.")

    # 2. AI planner proposes steps -> user clicks "Send as one message" ("single")
    codoh.plan_with_ai = lambda _p: (
        '{"mode":"steps","steps":['
        '{"model":"Opus 5.5","kind":"plan","stage":0,"task":"Plan it"},'
        '{"model":"GPT-6.2","kind":"do","stage":1,"task":"Build it"}]}'
    )
    assert codoh.send(chat_id, "Plan with Opus 5.5 then build with GPT-6.2")["ok"]
    assert len(items(codoh, chat_id, "steps")) == 1
    assert items(codoh, chat_id, "steps")[0]["run"]["state"] == "planned"

    assert codoh.steps_action(chat_id, "single")["ok"]
    assert items(codoh, chat_id, "steps")[0]["run"]["state"] == "cancelled"
    assert world.engines[0].sent[-1] == "Plan with Opus 5.5 then build with GPT-6.2"


def test_discuss_parallel_first_runs_both_agents_concurrently_then_discusses(tmp_path):
    world = steps_world(tmp_path)
    codoh = world.codoh
    chat_id = world.chat()

    assert codoh.send(chat_id, "Discuss how to design a browser runner with GPT-6.2")["ok"]
    card = items(codoh, chat_id, "steps")[0]
    assert len(card["run"]["steps"]) == 1
    assert card["run"]["steps"][0]["kind"] == steps.DISCUSS

    # Expand with "Plan in parallel first"
    assert codoh.steps_edit(chat_id, 0, {"parallel_first": True})["ok"]
    run = items(codoh, chat_id, "steps")[0]["run"]
    assert len(run["steps"]) == 3
    assert [s["stage"] for s in run["steps"]] == [0, 0, 1]
    assert [s["parallel"] for s in run["steps"]] == [True, True, False]
    assert run["steps"][2]["kind"] == steps.DISCUSS

    # Start -> both Stage 0 agents launch in parallel right away
    assert codoh.steps_action(chat_id, "run")["ok"]
    assert len(world.engines) == 2
    assert "2 agents working" in codoh.chat(chat_id)["status"]
    step_items = items(codoh, chat_id, "step")
    assert len(step_items) == 2
    assert all(s["parallel"] and s["run_id"] for s in step_items)

    finish(world.engines[0], "Opus proposal: Playwright persistent profile.")
    finish(world.engines[1], "GPT proposal: CDP browser + scheduler daemon.")

    # Stage 1 discussion starts with BOTH parallel proposals included
    assert len(world.engines) == 3
    discuss_prompt = world.engines[2].sent[-1]
    assert "Playwright persistent profile" in discuss_prompt
    assert "CDP browser + scheduler daemon" in discuss_prompt
    assert "compare the independent proposals" in discuss_prompt


def test_at_the_same_time_runs_parallel_even_across_plan_and_review_and_when_queued(tmp_path):
    world = steps_world(tmp_path)
    codoh = world.codoh
    chat_id = world.chat()

    # Verify explicit "and at the same time" makes Stage 0 parallel even when Step 1 is
    # plan ("analyze") and Step 2 is review ("review"), and prefers chat's own variant
    groups_multi_gem = [
        {
            "account": "gemini",
            "agent": "gemini",
            "ready": True,
            "models": [
                {"id": "gemini-4-neon-xhigh", "name": "Gemini 4 Neon (XHigh)"},
                {"id": "gemini-4-neon-high", "name": "Gemini 4 Neon (High)"},
            ],
        },
        *GROUPS,
    ]
    own = {
        "account": "gemini",
        "agent": "gemini",
        "model": "gemini-4-neon-xhigh",
        "name": "Gemini 4 Neon (XHigh)",
    }
    prompt = (
        "Use Gemini 4 Neon to analyze the architecture of this repo and list the 3 biggest "
        "risks, and at the same time use Opus 5.5 to review the UI code and suggest the 3 "
        "biggest UX improvements — do not edit any files — then combine both reports using "
        "Sonnet 5.5."
    )
    parsed = steps.parse(prompt, groups_multi_gem, own=own)
    assert parsed is not None and len(parsed) == 3
    assert [s["stage"] for s in parsed] == [0, 0, 1]
    assert [s["parallel"] for s in parsed] == [True, True, False]
    assert parsed[0]["model"]["name"] == "Gemini 4 Neon (XHigh)"
    assert not parsed[0]["task"].endswith("and")

    # Queuing a multi-agent prompt while busy must STILL produce a plan card when dequeued!
    assert codoh.send(chat_id, "Quick first turn")["ok"]
    first_eng = world.engines[0]
    queued_prompt = (
        "Use Opus 5.5 to analyze backend risks, and at the same time use GPT-6.2 to review "
        "UI code, then combine both reports using Sonnet 5.5"
    )
    assert codoh.send(chat_id, queued_prompt) == {"ok": True, "queued": True}
    finish(first_eng, "First turn finished.")
    plan_cards = items(codoh, chat_id, "steps")
    assert len(plan_cards) == 1
    run = plan_cards[0]["run"]
    assert run["state"] == "planned"
    assert [s["stage"] for s in run["steps"]] == [0, 0, 1]
    assert [s["parallel"] for s in run["steps"]] == [True, True, False]


def test_parallel_worker_mode_and_effort_mid_chat_ui_and_voice(tmp_path):
    from codoh.engine import voice

    world = steps_world(tmp_path)
    codoh = world.codoh
    chat_id = world.chat()
    codoh.viewing = chat_id

    prompt = (
        "Use Opus 5.5 to analyze backend risks, and at the same time use GPT-6.2 to review "
        "UI code, then combine both reports using Sonnet 5.5"
    )
    assert codoh.send(chat_id, prompt)["ok"]
    assert codoh.steps_action(chat_id, "run")["ok"]

    opus_eng, gpt_eng = world.engines[0], world.engines[1]
    step_items = items(codoh, chat_id, "step")
    opus_sec, gpt_sec = step_items[0]["id"], step_items[1]["id"]
    assert step_items[0]["mode"] == "plan" and step_items[1]["mode"] == "plan"

    # Both workers ask for command approval while in plan mode
    opus_eng.on_event(
        {"type": "approval", "id": "req-opus", "tool": "Bash", "input": {"command": "dir"}}
    )
    gpt_eng.on_event(
        {"type": "approval", "id": "req-gpt", "tool": "Bash", "input": {"command": "dir"}}
    )

    # 1. Per-pane UI change on ONLY Opus -> sets Opus to full + high effort and auto-approves
    #    ONLY Opus's waiting approval (GPT stays in plan mode waiting!)
    assert codoh.configure(chat_id, {"section": opus_sec, "mode": "full", "effort": "high"})["ok"]
    assert ("mode", "full") in opus_eng.changes
    assert ("effort", "high") in opus_eng.changes
    assert ("mode", "full") not in gpt_eng.changes
    assert len(opus_eng.answers) == 1 and opus_eng.answers[0][:2] == ("req-opus", True)
    assert gpt_eng.answers == []

    # 2. Abdoh voice command targeting one active agent ("set | GPT-6.2 | max effort")
    res = voice.act(codoh, "set | GPT-6.2 | max effort")
    assert res.said == ""
    assert ("effort", "max") in gpt_eng.changes
    updated = {s["id"]: s for s in items(codoh, chat_id, "step")}
    assert updated[opus_sec]["mode"] == "full" and updated[opus_sec]["effort"] == "high"
    assert updated[gpt_sec]["mode"] == "plan" and updated[gpt_sec]["effort"] == "max"

    # 3. Abdoh voice chat-wide mid-chat command ("set | full access") -> switches GPT too,
    #    auto-approves GPT's waiting approval, and carries full access into subsequent steps!
    res = voice.act(codoh, "set | full access")
    assert res.said == ""
    assert ("mode", "full") in gpt_eng.changes
    assert len(gpt_eng.answers) == 1 and gpt_eng.answers[0][:2] == ("req-gpt", True)

    finish(opus_eng, "Opus done.")
    finish(gpt_eng, "GPT done.")
    assert len(world.engines) == 3
    assert world.engines[2].settings["mode"] == "full"

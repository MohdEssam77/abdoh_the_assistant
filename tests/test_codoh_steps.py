"""One task, several agents (codoh/steps.py, and the runs in codoh/manager.py)."""

from test_codoh_manager import World, items

from abdoh.codoh import steps
from abdoh.codoh.manager import EXIT_PLAN, STEP_NEEDS_MODEL

GROUPS = [
    {"account": "claude", "agent": "claude", "models": [
        {"id": "opus", "name": "Opus 5.5"}, {"id": "sonnet", "name": "Sonnet 5.5"},
        {"id": "haiku", "name": "Haiku 5.5"}]},
    {"account": "chatgpt", "agent": "codex", "models": [
        {"id": "gpt-6.2", "name": "GPT-6.2"}, {"id": "gpt-6.2-codex", "name": "GPT-6.2-Codex"}]},
]  # fmt: skip


def names(found):
    return [((s["model"] or {}).get("name"), s["kind"], s["task"]) for s in found]


def test_a_message_for_several_models_becomes_steps():
    found = steps.parse(
        "Plan with Opus 5.5, then verify the plan with GPT-6.2, then implement it with Sonnet.",
        GROUPS,
    )
    assert names(found) == [
        ("Opus 5.5", "plan", "Plan"),
        ("GPT-6.2", "review", "Verify the plan"),
        ("Sonnet 5.5", "change", "Implement it"),
    ]
    at = steps.parse("@opus plan the parser rewrite then @gpt-6.2 review it", GROUPS)
    assert names(at) == [("Opus 5.5", "plan", "Plan the parser rewrite"),
                         ("GPT-6.2", "review", "Review it")]  # fmt: skip


def test_parts_without_a_model_join_the_step_before():
    found = steps.parse(
        "Look at the parser. Then have Opus plan a fix, then ask GPT-6.2 to check the plan "
        "and finally Sonnet implements it, then run the tests",
        GROUPS,
    )
    assert names(found) == [
        ("Opus 5.5", "plan", "Look at the parser: plan a fix"),
        ("GPT-6.2", "review", "Check the plan"),
        ("Sonnet 5.5", "change", "Implements it, then run the tests"),
    ]


def test_one_model_or_none_is_a_plain_message():
    assert steps.parse("Plan with Opus, then implement it", GROUPS) is None
    assert steps.parse("Fix the bug with care, then write tests", GROUPS) is None
    assert steps.parse("@opus fix it", GROUPS) is None


def test_a_model_nobody_has_or_one_of_several_asks():
    found = steps.parse("Plan with Opus, then review it with Astra 6.2", GROUPS)
    assert found[1]["model"] is None and found[1]["asked"] == "Astra 6.2"
    unclear = steps.parse("@opus plan it then @gpt review it", GROUPS)
    assert unclear[1]["model"] is None and len(unclear[1]["choices"]) == 2


def test_the_handoff_has_the_goal_the_answers_and_the_changes():
    plan = [
        {"model": {"name": "Opus 5.5"}, "kind": "plan", "task": "Plan", "answer": "A" * 5000},
        {"model": {"name": "GPT-6.2"}, "kind": "review", "task": "Check it", "answer": "B" * 7000},
        {"model": {"name": "Sonnet 5.5"}, "kind": "change", "task": "Do it"},
    ]
    first = steps.handoff("Make it fast", plan, 0)
    assert "step 1 of 3" in first and "Make it fast" in first and "change no files" in first
    assert "folder" in first and "git" not in first  # nothing to say about changes yet
    last = steps.handoff("Make it fast", plan, 2, changes="calc.py (+3 -1)")
    assert "A" * steps.OLDER_CHARS + "…" in last and "A" * (steps.OLDER_CHARS + 1) not in last
    assert "B" * steps.ANSWER_CHARS + "…" in last  # the step just before: much more of it
    assert "calc.py (+3 -1)" in last and "Make the changes" in last
    assert steps.handoff("Goal", plan, 1).count("Nothing in the folder has changed yet") == 1


def test_a_finished_step_in_one_line():
    tools = [{"kind": "tool", "kind_of": "read", "title": "a.py"},
             {"kind": "tool", "kind_of": "edit", "title": "a.py"},
             {"kind": "tool", "kind_of": "write", "title": "b.py"}]  # fmt: skip
    step = {"model": {"name": "Sonnet 5.5"}, "kind": "change"}
    assert steps.folded(step, tools) == "Sonnet 5.5 made the changes: 3 steps, 2 files"
    assert steps.folded({"model": {"name": "Opus"}, "kind": "plan"}, []) == "Opus planned"


# ----- running them -----


class FakeGit:
    def changes(self, folder):
        return [{"path": "calc.py", "added": 3, "removed": 1}]

    def diff(self, folder, path):
        return "--- a/calc.py\n+++ b/calc.py\n-a - b\n+a + b"

    def info(self, folder):
        return {"branch": "main", "changed": 1}


def steps_world(tmp_path, **kw):
    world = World(tmp_path, **kw)
    world.codoh.claude_models = [{"id": "opus", "name": "Opus 5.5"},
                                 {"id": "sonnet", "name": "Sonnet 5.5"}]  # fmt: skip
    world.codoh._git = FakeGit()
    return world


GOAL = "Plan the fix with Opus, then review it with GPT-6.2, then implement it with Sonnet"


def card(codoh, chat_id):
    return items(codoh, chat_id, "steps")[-1]["run"]


def finish(engine, text, ok=True):
    engine.on_event({"type": "text", "delta": text})
    engine.on_event({"type": "done", "ok": ok, "seconds": 3.0})


def test_the_plan_card_then_each_step_in_turn(tmp_path):
    world = steps_world(tmp_path)
    codoh, chat_id = world.codoh, world.chat()
    sent = codoh.send(chat_id, GOAL)
    assert sent["ok"] and sent["steps"] and not world.engines  # nothing runs before Run
    run = card(codoh, chat_id)
    assert run["state"] == "planned" and [s["model"]["name"] for s in run["steps"]] == [
        "Opus 5.5", "GPT-6.2", "Sonnet 5.5"]  # fmt: skip
    assert codoh.steps_action(chat_id, "run")["ok"]
    opus = world.engines[0]
    assert opus.agent == "claude" and opus.settings["model"] == "opus"
    assert opus.settings["mode"] == "plan"  # planning reads only
    assert "step 1 of 3" in opus.sent[0] and GOAL in opus.sent[0]
    opus.on_event({"type": "tool", "id": "t1", "name": "Read",
                   "input": {"file_path": str(world.folder / "calc.py")}})  # fmt: skip
    finish(opus, "Change a - b to a + b in calc.py.")
    codex = world.engines[1]
    assert codex.agent == "codex" and codex.settings["mode"] == "plan" and opus.closed
    handoff = codex.sent[0]
    assert "Change a - b to a + b" in handoff and "calc.py (+3 -1)" in handoff
    finish(codex, "The plan is right.")
    sonnet = world.engines[2]
    assert sonnet.agent == "claude" and sonnet.settings["model"] == "sonnet"
    assert sonnet.settings["mode"] == "ask"  # a change step: the chat's own mode
    finish(sonnet, "Done: calc.py adds now.")
    run = card(codoh, chat_id)
    assert run["state"] == "done" and all(s["state"] == "done" for s in run["steps"])
    headers = items(codoh, chat_id, "step")
    assert [h["state"] for h in headers] == ["done"] * 3
    assert headers[0]["summary"] == "Opus 5.5 planned: 1 step"
    under = [i for i in items(codoh, chat_id) if i.get("section") == headers[0]["id"]]
    assert [i["kind"] for i in under] == ["tool", "assistant"]
    assert items(codoh, chat_id, "done")[-1]["steps"] == 3
    assert codoh.chat(chat_id)["chat"]["mode"] == "ask"


def test_a_steps_model_task_and_kind_can_change_first(tmp_path):
    world = steps_world(tmp_path)
    codoh, chat_id = world.codoh, world.chat()
    codoh.send(chat_id, "Plan with Opus, then review it with Astra 6.2, then do it with Sonnet")
    assert codoh.steps_action(chat_id, "run")["error"] == STEP_NEEDS_MODEL.format(n=2)
    assert not codoh.steps_edit(chat_id, 1, {"model": "chatgpt:nope"})["ok"]
    assert codoh.steps_edit(chat_id, 1, {"model": "chatgpt:gpt-6.2", "task": "Check  it",
                                         "kind": "discuss"})["ok"]  # fmt: skip
    assert codoh.steps_edit(chat_id, 2, {"remove": True})["ok"]
    run = card(codoh, chat_id)
    assert [(s["model"]["name"], s["task"], s["kind"]) for s in run["steps"]] == [
        ("Opus 5.5", "Plan", "plan"), ("GPT-6.2", "Check it", "discuss")]  # fmt: skip
    assert not codoh.steps_edit(chat_id, 0, {"remove": True})["ok"]  # two at least
    assert codoh.steps_action(chat_id, "cancel")["ok"]
    assert card(codoh, chat_id)["state"] == "cancelled" and not world.engines


def test_by_voice_or_with_the_setting_steps_run_at_once(tmp_path):
    world = steps_world(tmp_path)
    codoh, chat_id = world.codoh, world.chat()
    codoh.send(chat_id, GOAL, by_voice=True)
    assert card(codoh, chat_id)["state"] == "running" and len(world.engines) == 1
    (tmp_path / "two").mkdir()
    world2 = steps_world(tmp_path / "two")
    world2.cfg.codoh_steps_at_once = True
    other = world2.chat()
    world2.codoh.send(other, GOAL)
    assert card(world2.codoh, other)["state"] == "running"


def test_a_failed_step_can_be_retried_with_another_model_or_skipped(tmp_path):
    world = steps_world(tmp_path)
    codoh, chat_id = world.codoh, world.chat()
    codoh.send(chat_id, GOAL)
    codoh.steps_action(chat_id, "run")
    finish(world.engines[0], "The plan.")
    world.engines[1].on_event({"type": "done", "ok": False, "error": "Codex crashed."})
    run = card(codoh, chat_id)
    assert run["state"] == "failed" and run["steps"][1]["error"] == "Codex crashed."
    assert items(codoh, chat_id, "step")[-1]["state"] == "failed"
    assert codoh.steps_edit(chat_id, 1, {"model": "claude:opus"})["ok"]
    assert codoh.steps_action(chat_id, "retry")["ok"]
    retried = world.engines[-1]
    assert retried.agent == "claude" and "The plan." in retried.sent[-1]
    retried.on_event({"type": "done", "ok": False, "error": "Still no."})
    assert codoh.steps_action(chat_id, "skip")["ok"]
    sonnet = world.engines[-1]
    assert "step 3 of 3" in sonnet.sent[-1] and "Step 2" not in sonnet.sent[-1]  # skipped
    finish(sonnet, "Done.")
    assert card(codoh, chat_id)["state"] == "done"
    assert [s["state"] for s in card(codoh, chat_id)["steps"]] == ["done", "skipped", "done"]


def test_stop_stops_the_whole_run_and_continue_goes_on(tmp_path):
    world = steps_world(tmp_path)
    codoh, chat_id = world.codoh, world.chat()
    codoh.send(chat_id, GOAL)
    codoh.steps_action(chat_id, "run")
    opus = world.engines[0]
    assert codoh.steps_action(chat_id, "stop")["ok"] and opus.interrupted
    opus.on_event({"type": "done", "ok": True, "stopped": True})
    run = card(codoh, chat_id)
    assert run["state"] == "stopped" and run["steps"][0]["state"] == "stopped"
    assert codoh.chat(chat_id)["chat"]["mode"] == "ask"
    assert codoh.steps_action(chat_id, "retry")["ok"]  # Continue: the step again
    assert card(codoh, chat_id)["state"] == "running" and "step 1 of 3" in opus.sent[-1]


def test_typed_during_a_step_goes_to_it(tmp_path):
    world = steps_world(tmp_path)
    codoh, chat_id = world.codoh, world.chat()
    codoh.send(chat_id, GOAL)
    codoh.steps_action(chat_id, "run")
    assert codoh.send(chat_id, "also look at the tests")["queued"]
    opus = world.engines[0]
    finish(opus, "Plan v1.")
    assert opus.sent[-1] == "also look at the tests" and len(world.engines) == 1
    assert card(codoh, chat_id)["steps"][0]["state"] == "running"
    finish(opus, "Plan v2, with the tests.")
    assert "Plan v2, with the tests." in world.engines[1].sent[0]


def test_a_read_only_steps_plan_is_its_answer(tmp_path):
    world = steps_world(tmp_path)
    codoh, chat_id = world.codoh, world.chat()
    codoh.send(chat_id, GOAL)
    codoh.steps_action(chat_id, "run")
    opus = world.engines[0]
    opus.on_event({"type": "approval", "id": "p1", "tool": "ExitPlanMode",
                   "input": {"plan": "1. Fix calc.py"}})  # fmt: skip
    assert opus.answers[-1][:2] == ("p1", False) and not items(codoh, chat_id, "approval")
    opus.on_event({"type": "done", "ok": True})
    assert "1. Fix calc.py" in world.engines[1].sent[0]
    assert EXIT_PLAN


def test_a_run_cut_by_a_restart_is_stopped(tmp_path):
    world = steps_world(tmp_path)
    codoh, chat_id = world.codoh, world.chat()
    codoh.send(chat_id, GOAL)
    codoh.steps_action(chat_id, "run")
    again = world.make()  # the app starts again: the chat is read from disk
    again.claude_models = world.codoh.claude_models
    run = card(again, chat_id)
    assert run["state"] == "stopped" and run["steps"][0]["state"] == "stopped"
    assert items(again, chat_id, "step")[-1]["state"] == "stopped"


def test_a_new_message_lets_a_waiting_plan_go(tmp_path):
    world = steps_world(tmp_path)
    codoh, chat_id = world.codoh, world.chat()
    codoh.send(chat_id, GOAL)
    assert codoh.send(chat_id, "Actually just fix the typo")["ok"]
    assert card(codoh, chat_id)["state"] == "cancelled"
    assert world.engines[0].sent == ["Actually just fix the typo"]


def test_a_limit_moves_the_step_to_the_next_account(tmp_path):
    world = steps_world(tmp_path)
    world.cfg.claude.fallback = True
    codoh, chat_id = world.codoh, world.chat()
    codoh.send(chat_id, GOAL)
    codoh.steps_action(chat_id, "run")
    world.engines[0].on_event({"type": "done", "ok": False, "limit": True, "error": "limit",
                               "resets_at": 0})  # fmt: skip
    moved = world.engines[-1]
    assert moved.agent == "codex" and "step 1 of 3" in moved.sent[-1]
    assert card(codoh, chat_id)["steps"][0]["model"]["account"] == "chatgpt"

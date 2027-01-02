"""Multi-agent steps tests for ``codoh.engine.steps`` and ``CodohManager``."""

from __future__ import annotations

import json

from codoh.engine import steps
from codoh.engine.manager import EXIT_PLAN, STEP_NEEDS_MODEL
from tests.codoh._helpers import codoh_world, items_of  # noqa: F401


def test_detects_multi_step_prompt_and_runs_sequential_plan(world):
    world.chatgpt = True
    cid = world.new_chat()
    res = world.codoh.send(
        cid,
        "First have Opus plan the cache design, then have GPT-6.2 Codex implement it.",
    )
    assert res["ok"]
    plan_cards = items_of(world.codoh, cid, "steps")
    assert len(plan_cards) == 1
    run = plan_cards[0]["run"]
    assert run["state"] == "planned"
    assert len(run["steps"]) == 2
    assert run["steps"][0]["model"]["account"] == "claude"
    assert run["steps"][1]["model"]["account"] == "chatgpt"

    started = world.codoh.steps_action(cid, "run")
    assert started["ok"]
    assert len(world.engines) == 1
    step1 = world.engines[-1]
    assert step1.agent == "claude"
    step1.on_event({"type": "text", "delta": "Plan: use a dict cache."})
    step1.on_event({"type": "done"})

    # Step 2 starts automatically with step 1's handoff!
    assert len(world.engines) == 2
    step2 = world.engines[-1]
    assert step2.agent == "codex"
    assert "Plan: use a dict cache." in step2.sent[-1]
    step2.on_event({"type": "text", "delta": "Implemented cache."})
    step2.on_event({"type": "done"})

    final_run = world.codoh._chat(cid).run
    assert final_run["state"] == "done"
    assert [s["state"] for s in final_run["steps"]] == ["done", "done"]


def test_steps_at_once_runs_without_waiting_for_plan_approval(world):
    world.chatgpt = True
    world.cfg.steps_at_once = True
    assert world.codoh.state()["steps_at_once"] is True

    cid = world.new_chat()
    res = world.codoh.send(
        cid,
        "First let Opus design the API, then let GPT-6.2 Codex build it.",
    )
    assert res["ok"]
    assert len(world.engines) == 1
    assert world.codoh._chat(cid).run["state"] == "running"


def test_parallel_fan_out_and_synthesis_with_ai_planner(world):
    world.chatgpt = True
    world.gemini = True

    plan_json = json.dumps(
        {
            "mode": "steps",
            "steps": [
                {
                    "stage": 1,
                    "models": ["opus"],
                    "role": "plan",
                    "mode": "plan",
                    "task": "Review architecture",
                },
                {
                    "stage": 1,
                    "models": ["gpt-6.2-codex"],
                    "role": "review",
                    "mode": "plan",
                    "task": "Review security",
                },
                {
                    "stage": 2,
                    "models": ["gemini-4-neon-high"],
                    "role": "review",
                    "mode": "plan",
                    "task": "Synthesize both reviews",
                },
            ],
        }
    )
    world.codoh.plan_with_ai = lambda prompt: plan_json
    world.cfg.steps_at_once = True

    cid = world.new_chat()
    res = world.codoh.send(
        cid,
        "Have Opus and Codex review in parallel, then Gemini summarize.",
    )
    assert res["ok"]
    assert len(world.engines) == 2
    agents_stage1 = {e.agent for e in world.engines}
    assert agents_stage1 == {"claude", "codex"}

    world.engines[0].on_event({"type": "text", "delta": "Arch looks solid."})
    world.engines[0].on_event({"type": "done"})
    # Stage 2 waits until BOTH parallel workers finish.
    assert len(world.engines) == 2

    world.engines[1].on_event({"type": "text", "delta": "Security looks solid."})
    world.engines[1].on_event({"type": "done"})
    assert len(world.engines) == 3
    assert world.engines[2].agent == "antigravity"
    assert "Arch looks solid." in world.engines[2].sent[-1]
    assert "Security looks solid." in world.engines[2].sent[-1]

    world.engines[2].on_event({"type": "text", "delta": "Combined summary."})
    world.engines[2].on_event({"type": "done"})
    assert world.codoh._chat(cid).run["state"] == "done"


def test_steps_edit_skip_and_cancel_validation(world):
    world.chatgpt = True
    cid = world.new_chat()
    world.codoh.send(cid, "First let Opus plan, then let GPT-6.2 Codex implement.")

    # Edit task on step 2, then clear its model -> starting fails cleanly with STEP_NEEDS_MODEL.
    edit = world.codoh.steps_edit(cid, 1, {"task": "Implement with tests"})
    assert edit["ok"]
    assert world.codoh._chat(cid).run["steps"][1]["task"] == "Implement with tests"
    world.codoh._chat(cid).run["steps"][1]["model"] = None
    bad = world.codoh.steps_action(cid, "run")
    assert not bad["ok"]
    assert STEP_NEEDS_MODEL.format(n=2) in bad["error"]

    cancel = world.codoh.steps_action(cid, "cancel")
    assert cancel["ok"]
    assert world.codoh._chat(cid).run["state"] == "cancelled"
    assert EXIT_PLAN


def test_parse_ai_plan_handles_single_and_invalid_json():
    assert steps.parse_planner_json('{"mode": "single"}', []) == ("single", None)
    assert steps.parse_planner_json("not json", []) == ("error", None)


CLAUDE = {"account": "claude", "agent": "claude", "model": "opus"}
CODEX = {"account": "chatgpt", "agent": "codex", "model": "gpt-6.2-codex"}


def planned(world, steps_: list[dict]) -> str:
    """A chat whose request was planned as these steps, running."""
    world.chatgpt = True
    world.cfg.steps_at_once = True
    world.codoh.plan_with_ai = lambda prompt: json.dumps({"mode": "steps", "steps": steps_})
    cid = world.new_chat()
    assert world.codoh.send(cid, "Have Opus and Codex review it, then Opus fix it.")["ok"]
    world.codoh.plan_with_ai = None
    return cid


def test_skip_on_steps_side_by_side_goes_on_with_the_next(world):
    cid = planned(world, [
        {**CLAUDE, "kind": "review", "task": "Review the design", "stage": 1},
        {**CODEX, "kind": "review", "task": "Review the tests", "stage": 1},
        {**CLAUDE, "kind": "build", "task": "Fix what they found", "stage": 2},
    ])  # fmt: skip
    first, second = world.engines
    first.on_event({"type": "text", "delta": "The design is fine."})
    first.on_event({"type": "done"})
    assert world.codoh.steps_action(cid, "skip")["ok"] and second.interrupted
    second.on_event({"type": "done", "stopped": True})

    run = world.codoh._chat(cid).run
    assert [s["state"] for s in run["steps"]] == ["done", "skipped", "running"]
    assert "Skipped step 2." in [i["text"] for i in items_of(world.codoh, cid, "note")]
    assert "The design is fine." in world.engines[2].sent[-1]
    # a Stop after it stops: the Skip before it doesn't count again
    assert world.codoh.steps_action(cid, "stop")["ok"]
    world.engines[2].on_event({"type": "done", "stopped": True})
    assert (run["state"], run["steps"][2]["state"]) == ("stopped", "stopped")


def test_steps_side_by_side_start_together_after_a_skipped_one(world):
    cid = planned(world, [
        {**CLAUDE, "kind": "plan", "task": "Plan the work", "stage": 1},
        {**CLAUDE, "kind": "review", "task": "Review the design", "stage": 2},
        {**CODEX, "kind": "review", "task": "Review the tests", "stage": 2},
    ])  # fmt: skip
    assert world.codoh.steps_action(cid, "skip")["ok"]
    world.engines[0].on_event({"type": "done", "stopped": True})
    run = world.codoh._chat(cid).run
    assert [s["state"] for s in run["steps"]] == ["skipped", "running", "running"]
    assert {e.agent for e in world.engines[1:]} == {"claude", "codex"}


# ----- each step's own effort -----


def ends(engine, text: str = "Fine.") -> None:
    engine.on_event({"type": "text", "delta": text})
    engine.on_event({"type": "done", "ok": True})


def card(world, steps_: list[dict], effort: str = "high") -> str:
    """The plan card of these steps, in a chat with this effort; nothing runs yet."""
    world.chatgpt = True
    world.codoh.plan_with_ai = lambda prompt: json.dumps({"mode": "steps", "steps": steps_})
    cid = world.new_chat()
    world.codoh.configure(cid, {"effort": effort})
    assert world.codoh.send(cid, "Have Opus and Codex review it, then Opus fix it.")["ok"]
    world.codoh.plan_with_ai = None
    return cid


def efforts(engine) -> list:
    """What it was started with, and each change after that."""
    return [engine.settings["effort"], *(v for what, v in engine.changes if what == "effort")]


ONE_BY_ONE = [
    {**CLAUDE, "kind": "review", "task": "Review the design", "stage": 1},
    {**CODEX, "kind": "review", "task": "Review the tests", "stage": 2},
    {**CODEX, "kind": "build", "task": "Fix what they found", "stage": 3},
]


def test_each_step_thinks_as_hard_as_picked_and_the_chat_as_before(world):
    cid = card(world, ONE_BY_ONE)
    assert world.codoh.steps_edit(cid, 0, {"effort": "max"})["ok"]
    assert world.codoh.steps_edit(cid, 1, {"effort": "low"})["ok"]
    world.codoh.steps_edit(cid, 2, {"effort": "enormous"})  # no such thing: as the chat
    assert world.codoh.steps_action(cid, "run")["ok"]
    data = world.codoh._chat(cid).data
    ends(world.engines[0])
    ends(world.engines[1])
    assert efforts(world.engines[0]) == ["max"]
    assert efforts(world.engines[1]) == ["low", "high"]  # another AI; then the third step's
    ends(world.engines[1])
    assert world.codoh._chat(cid).run["state"] == "done"
    assert [i["effort"] for i in items_of(world.codoh, cid, "step")] == ["max", "low", "high"]
    assert data["effort"] == "high" and "effort_before" not in world.codoh._chat(cid).run


def test_auto_for_a_step_is_the_models_own(world):
    cid = card(world, ONE_BY_ONE)
    world.codoh.steps_edit(cid, 0, {"effort": ""})
    world.codoh.steps_action(cid, "run")
    assert efforts(world.engines[0]) == [""]


def test_steps_side_by_side_have_their_own_effort(world):
    cid = card(world, [
        {**CLAUDE, "kind": "plan", "task": "Plan it", "stage": 1},
        {**CLAUDE, "kind": "review", "task": "Review the design", "stage": 2},
        {**CODEX, "kind": "review", "task": "Review the tests", "stage": 2},
    ])  # fmt: skip
    world.codoh.steps_edit(cid, 0, {"effort": "low"})
    world.codoh.steps_edit(cid, 2, {"effort": "medium"})
    world.codoh.steps_action(cid, "run")
    ends(world.engines[0])
    assert [e.settings["effort"] for e in world.engines[1:]] == ["high", "medium"]  # not "low"


def test_a_stopped_or_cut_run_gives_the_chat_its_effort_back(world):
    cid = card(world, ONE_BY_ONE)
    world.codoh.steps_edit(cid, 0, {"effort": "max"})
    world.codoh.steps_action(cid, "run")
    assert world.codoh._chat(cid).data["effort"] == "max"
    world.codoh._save(world.codoh._chat(cid))
    assert world.make_manager()._chat(cid).data["effort"] == "high"  # Codoh was closed meanwhile

    world.engines[0].on_event({"type": "done", "stopped": True})
    chat = world.codoh._chat(cid)
    assert chat.run["state"] == "stopped" and chat.data["effort"] == "high"
    assert world.codoh.steps_action(cid, "retry")["ok"] and chat.data["effort"] == "max"


def test_the_chats_effort_changed_meanwhile_stays(world):
    cid = card(world, ONE_BY_ONE)
    world.codoh.steps_edit(cid, 0, {"effort": "max"})
    world.codoh.steps_action(cid, "run")
    world.codoh.configure(cid, {"effort": "medium"})
    assert efforts(world.engines[0]) == ["max", "medium"]
    ends(world.engines[0])
    assert efforts(world.engines[1]) == ["medium"]
    world.engines[1].on_event({"type": "done", "stopped": True})
    assert world.codoh._chat(cid).data["effort"] == "medium"


def test_each_model_of_a_discussion_has_its_own(world):
    cid = card(world, [
        {"models": ["claude:opus", "chatgpt:gpt-6.2-codex"], "kind": "discuss",
         "task": "Discuss the cache", "stage": 1},
        {**CLAUDE, "kind": "build", "task": "Build it", "stage": 2},
    ])  # fmt: skip
    step = world.codoh._chat(cid).run["steps"][0]
    assert len(step["with"]) == 2
    assert world.codoh.steps_edit(cid, 0, {"effort": "max", "member": 0})["ok"]
    assert world.codoh.steps_edit(cid, 0, {"effort": "low", "member": 1})["ok"]
    assert world.codoh.steps_edit(cid, 0, {"model": "chatgpt:gpt-6.2-mini", "member": 1})["ok"]
    world.codoh.steps_action(cid, "run")
    ends(world.engines[0], "Cache it for ten minutes.")
    assert efforts(world.engines[0]) == ["max"]
    assert world.engines[1].settings["effort"] == "low"  # kept with the other model
    assert items_of(world.codoh, cid, "step")[0]["effort"] == "low"
